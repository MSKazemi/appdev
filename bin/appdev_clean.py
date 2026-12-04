#!/usr/bin/env python3
"""Delete branches whose content the default branch already holds.

Without --yes nothing changes. A branch goes only on positive evidence that its
changes reached the default branch; when in doubt it stays. Every deleted tip is
kept under refs/appdev/deleted/ and recorded, so it can be restored with
git branch NAME COMMIT
"""
import fnmatch
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time

from appdev_guard import lock_state

ALWAYS_KEEP = ("main", "master", "develop", "gh-pages", "release/*")
LOG = "deleted-branches.log"


class CleanError(Exception):
    pass


def run(root, *argv, env=None):
    return subprocess.run(argv, cwd=root, capture_output=True, text=True, errors="replace",
                          env=env, timeout=120)


def git(root, *args):
    done = run(root, "git", *args)
    if done.returncode:
        raise CleanError(f"git {args[0]} failed: {done.stderr.strip()[:300]}")
    return done.stdout


def default_branch(root):
    done = run(root, "git", "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
    name = done.stdout.strip().removeprefix("origin/") if done.returncode == 0 else "main"
    git(root, "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{name}^{{commit}}")
    return name


def refs(root, prefix):
    out = git(root, "for-each-ref", "--format=%(refname)%00%(objectname)%00%(symref)", prefix)
    for line in out.split("\n"):
        if line:
            name, sha, symref = line.split("\0")
            if not symref:
                yield name[len(prefix):], sha


def merged_reason(root, sha, base, merged_pulls):
    """Positive evidence that the tip's changes reached the base, or None."""
    if run(root, "git", "merge-base", "--is-ancestor", sha, base).returncode == 0:
        return "merged"
    done = run(root, "git", "merge-tree", "--write-tree", base, sha)
    unchanged = done.returncode == 0 and done.stdout.split("\n")[0] == git(root, "rev-parse", f"{base}^{{tree}}").strip()
    if sha in merged_pulls and (unchanged or done.returncode == 1):
        return "its pull request was merged"  # not when merging cleanly would still add something
    # Squash or rebase merge: the combined change must appear as one commit in
    # the base, or every commit individually, and merging must change nothing
    # (so a change the base later reverted is kept).
    if not unchanged:
        return None
    fork = run(root, "git", "merge-base", base, sha).stdout.strip()
    if not fork or git(root, "rev-parse", f"{fork}^{{tree}}") == git(root, "rev-parse", f"{sha}^{{tree}}"):
        return None  # unrelated history, or commits that cancel out and never landed
    def equivalent(head):
        marks = [line[:1] for line in git(root, "cherry", base, head).split("\n") if line]
        return bool(marks) and all(mark == "-" for mark in marks)
    identity = dict(os.environ, GIT_AUTHOR_NAME="appdev", GIT_AUTHOR_EMAIL="appdev@invalid",
                    GIT_COMMITTER_NAME="appdev", GIT_COMMITTER_EMAIL="appdev@invalid")
    combined = run(root, "git", "commit-tree", f"{sha}^{{tree}}", "-p", fork, "-m", "combined", env=identity)
    if equivalent(sha) or (combined.returncode == 0 and equivalent(combined.stdout.strip())):
        return "squash or rebase merged"
    return None


def common_dir(root):
    return Path(git(root, "rev-parse", "--path-format=absolute", "--git-common-dir").strip())


OPERATIONS = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "BISECT_LOG",
              "sequencer", "rebase-merge", "rebase-apply")


def mid_operation_branches(root):
    """Branches a rebase or bisect holds, which worktree listings do not show."""
    common = common_dir(root)
    held = set()
    for directory in [common, *(common / "worktrees").glob("*")]:
        for name in ("rebase-merge/head-name", "rebase-apply/head-name", "rebase-merge/update-refs", "BISECT_START"):
            try:
                text = (directory / name).read_text(errors="replace")
            except OSError:
                continue
            held.update(line.strip().removeprefix("refs/heads/") for line in text.split("\n") if line.strip())
    return held


def worktree_busy(path):
    """Why a worktree with clean porcelain status must still stay, or None."""
    directory = Path(git(path, "rev-parse", "--absolute-git-dir").strip())
    if any((directory / name).exists() for name in OPERATIONS):
        return "a Git operation is in progress in its worktree"
    if run(path, "git", "status", "--porcelain", "--untracked-files=all").stdout.strip():
        return "its worktree has uncommitted files"
    # Lower case or S marks files whose edits status does not report.
    if any(line[:1] == "S" or line[:1].islower() for line in git(path, "ls-files", "-v").split("\n")):
        return "its worktree hides files from status (skip-worktree or assume-unchanged)"
    return None


def never_used(root, name):
    """A new or merely synced branch looks merged; only a recorded commit shows work."""
    done = run(root, "git", "reflog", "show", "--format=%gs", f"refs/heads/{name}", "--")
    return not any(x.startswith(("commit", "cherry-pick")) for x in done.stdout.split("\n"))


def worktrees(root):
    found, entry = [], {}
    for field in git(root, "worktree", "list", "--porcelain", "-z").split("\0"):
        if not field:
            if entry:
                found.append(entry)
            entry = {}
            continue
        key, _, value = field.partition(" ")
        entry[key] = value
    return found


def kept_patterns(root):
    done = run(root, "git", "config", "--get-all", "appdev.keep")
    return ALWAYS_KEEP + tuple(x for x in done.stdout.split("\n") if x)


def origin_name(root):
    url = git(root, "remote", "get-url", "origin").strip().removesuffix("/").removesuffix(".git")
    match = re.fullmatch(r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)([A-Za-z0-9-]+/[A-Za-z0-9_.-]+)", url)
    if not match:
        raise CleanError("origin is not a standard GitHub URL, so pull requests are unknown")
    return match.group(1)


def github(root, *args):
    """Rows from a read-only gh query pinned to origin; raises when unknown."""
    env = dict(os.environ, GH_PROMPT_DISABLED="1", GH_REPO=f"github.com/{origin_name(root)}")
    try:
        done = run(root, "gh", *args, env=env)
        return json.loads(done.stdout) if done.returncode == 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def open_pull_branches(root):
    """Heads and bases of open pull requests; raises when that cannot be known."""
    name = origin_name(root)
    # "gh repo view" ignores GH_REPO and may pick an upstream remote: name origin.
    info = github(root, "repo", "view", f"github.com/{name}", "--json", "isFork,nameWithOwner")
    if (not isinstance(info, dict) or info.get("isFork") is not False
            or str(info.get("nameWithOwner", "")).lower() != name.lower()):
        raise CleanError("origin is a fork or cannot be inspected; its branches may serve pull requests elsewhere")
    rows = github(root, "pr", "list", "--state", "open", "--limit", "1000", "--json", "headRefName,baseRefName")
    if rows is None or len(rows) >= 1000:
        raise CleanError("cannot list all open pull requests")
    return {row[key] for row in rows for key in ("headRefName", "baseRefName")}


def merged_pull_heads(root, base_name):
    try:
        rows = github(root, "pr", "list", "--state", "merged", "--base", base_name,
                      "--limit", "500", "--json", "headRefOid")
    except CleanError:
        rows = None
    return {row["headRefOid"] for row in rows or []}


def plan(root, remote, any_worktree, agent_worktrees, only=()):
    base_name = default_branch(root)
    base = f"refs/remotes/origin/{base_name}"
    keep = kept_patterns(root) + (base_name,)
    pulls = None
    notes = []
    try:
        pulls = open_pull_branches(root)
    except CleanError as error:
        if remote:
            notes.append(f"remote branches left alone: {error}")
    listed = worktrees(root)
    primary = listed[0]["worktree"]
    agent_dir = Path(primary) / ".claude/worktrees"
    by_branch = {w["branch"].removeprefix("refs/heads/"): w for w in listed if "branch" in w}
    delete, held = [], []
    busy = mid_operation_branches(root)
    merged_pulls = merged_pull_heads(root, base_name)
    for scope, prefix in (("local", "refs/heads/"), ("remote", "refs/remotes/origin/")):
        if scope == "remote" and (not remote or pulls is None):
            continue
        for name, sha in refs(root, prefix):
            if any(fnmatch.fnmatchcase(name, pattern) for pattern in keep) or (only and name not in only):
                continue
            reason = merged_reason(root, sha, base, merged_pulls)
            if reason is None:
                continue
            tree = by_branch.get(name) if scope == "local" else None
            why = None
            if pulls and name in pulls:
                why = "an open pull request uses it"
            elif name in busy:
                why = "a rebase or bisect is using it"
            elif tree:
                path = Path(tree["worktree"])
                removable = any_worktree or (agent_worktrees and agent_dir in path.parents)
                if tree["worktree"] == primary or path == Path(root):
                    why = "checked out here"
                elif never_used(root, name):
                    why = "its worktree has no commits yet"
                elif "locked" in tree:
                    state = lock_state(tree["locked"])
                    why = "its worktree is locked" + (f"; {state}" if state else "")
                    if state and "not running" in state:
                        why += f" (if nothing else uses it: git worktree unlock {shlex.quote(tree['worktree'])})"
                elif not path.is_dir():
                    why = "its worktree is missing; see git worktree prune"
                elif busy_reason := worktree_busy(path):
                    why = busy_reason
                elif not removable:
                    why = f"checked out in {path} (add --worktrees to remove it)"
            if why:
                held.append((scope, name, why))
            else:
                delete.append({"scope": scope, "name": name, "sha": sha, "reason": reason,
                               "worktree": tree["worktree"] if tree else None})
    return base_name, delete, held, notes


def record(root, item):
    """Keep the tip reachable, so garbage collection cannot lose it, and log it."""
    git(root, "update-ref", f"refs/appdev/deleted/{time.time_ns()}/{item['scope']}/{item['name']}", item["sha"])
    common = common_dir(root)
    (common / "appdev").mkdir(exist_ok=True)
    with (common / "appdev" / LOG).open("a", encoding="utf-8") as log:
        log.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} {item['scope']} {item['sha']} {item['name']}\n")


def remove(root, item):
    record(root, item)  # before deleting, so the tip is never lost
    if item["worktree"]:
        git(root, "worktree", "remove", item["worktree"])  # refuses new changes
    if item["scope"] == "local":
        git(root, "update-ref", "-d", f"refs/heads/{item['name']}", item["sha"])  # only if unmoved
        run(root, "git", "config", "--remove-section", f"branch.{item['name']}")
    else:
        ref = f"refs/heads/{item['name']}"
        git(root, "push", "--quiet", f"--force-with-lease={ref}:{item['sha']}", "origin", f":{ref}")


def main(argv):
    root, *flags = argv
    only = set()
    for flag in [x for x in flags if x.startswith("--only=")]:
        only.update(flag.removeprefix("--only=").split(","))
        flags.remove(flag)
    allowed = {"--yes", "--remote", "--worktrees", "--agent-worktrees"}
    if set(flags) - allowed:
        raise CleanError("clean accepts --yes, --remote and --worktrees")
    yes, remote = "--yes" in flags, "--remote" in flags
    git(root, "fetch", "--quiet", "--prune", "origin")
    base, delete, held, notes = plan(root, remote, "--worktrees" in flags, "--agent-worktrees" in flags, only)
    for note in notes:
        print(f"Note: {note}")
    for scope, name, why in held:
        print(f"Kept    {scope:6} {name}: {why}")
    failed = 0
    for item in delete:
        extra = f" and its worktree {item['worktree']}" if item["worktree"] else ""
        if not yes:
            print(f"Would delete {item['scope']:6} {item['name']} {item['sha'][:8]} ({item['reason']}){extra}")
            continue
        try:
            remove(root, item)
            print(f"Deleted {item['scope']:6} {item['name']} {item['sha'][:8]} ({item['reason']}){extra}")
        except CleanError as error:
            failed += 1
            print(f"Failed  {item['scope']:6} {item['name']}: {error}")
    if not delete:
        print(f"Nothing to delete: no removable branch is already in origin/{base}.")
    elif not yes:
        print("Nothing was changed. Add --yes to delete.")
    else:
        print(f"Deleted tips are recorded in .git/appdev/{LOG}.")
    return 1 if failed or (remote and notes) else 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (CleanError, subprocess.SubprocessError, OSError) as error:
        sys.exit(f"appdev clean: {error}")
