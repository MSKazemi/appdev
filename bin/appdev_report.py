#!/usr/bin/env python3
"""Read-only reports: prepared branches and friction observed in past runs."""

import collections
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
import appdev_guard as guard  # noqa: E402

BASE = "origin/main"


def clean(value, limit=200):
    text = "".join(c if c.isprintable() else " " for c in str(value))
    return text if len(text) <= limit else text[:limit] + "..."


def load(path):
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def git(root, *args, env=None):
    return subprocess.run(["git", "--no-optional-locks", "-C", str(root), *args], capture_output=True,
                          text=True, errors="replace", timeout=60, env=env)


def output(root, *args):
    done = git(root, *args)
    return done.stdout.strip() if done.returncode == 0 else None


def runs(state):
    """Run directories, oldest first."""
    found = [p for p in state.glob("run.*") if p.is_dir()]
    return sorted(found, key=lambda p: p.stat().st_mtime)


def merge_state(root, common, branch):
    """Trial-merge into the base, writing any new objects to a throwaway directory."""
    with tempfile.TemporaryDirectory(prefix="appdev-merge-") as scratch:
        env = dict(os.environ, GIT_OBJECT_DIRECTORY=scratch,
                   GIT_ALTERNATE_OBJECT_DIRECTORIES=str(common / "objects"))
        done = git(root, "merge-tree", "--write-tree", BASE, branch, env=env)
    if done.returncode == 1:
        return "conflicts with " + BASE
    if done.returncode != 0:
        return "unknown"
    if done.stdout.split("\n", 1)[0] == output(root, "rev-parse", BASE + "^{tree}"):
        return "adds nothing to " + BASE
    return "merges cleanly"


def pull_requests(repo):
    command = ["gh", "pr", "list", "--repo", "github.com/" + repo, "--state", "all", "--limit", "200",
               "--json", "number,state,headRefName,headRefOid"]
    try:
        done = subprocess.run(command, capture_output=True, timeout=60, check=True,
                              env=dict(os.environ, GH_PROMPT_DISABLED="1", GH_PAGER="cat"))
        rows = {}
        for row in sorted(json.loads(done.stdout), key=lambda r: r["number"]):
            rows[row["headRefName"]] = row
        return rows
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        return None


def claims(state, branch, head):
    """What the newest checkpoint mentioning this branch or head said about it."""
    for run in reversed(runs(state)):
        note = load(run / "checkpoint.json").get("note")
        if not isinstance(note, str):
            continue
        named = re.compile(r"(?<![\w./-])(?:" + re.escape(branch) + "|" + re.escape(head[:8]) + r")(?![\w/-])")
        parts = [p.strip() for p in re.split(r";\s|\.\s", note) if named.search(p)]
        if parts:
            return run.name, clean("; ".join(parts), 300)
    return None


def branches(root, common, state, repo):
    if output(root, "rev-parse", "--verify", "-q", BASE) is None:
        print(f"{BASE} is not available locally; nothing can be compared. This command never fetches.")
        return 1
    trees = {}
    for record in (output(root, "worktree", "list", "--porcelain") or "").split("\n\n"):
        fields = dict(line.split(" ", 1) for line in record.splitlines() if " " in line)
        if "branch" in fields:
            trees[fields["branch"].removeprefix("refs/heads/")] = fields["worktree"]
    listing = output(root, "for-each-ref", "--sort=-committerdate", "--format=%(refname:short)%09%(objectname)", "refs/heads")
    if listing is None:
        print("Local branches could not be listed.")
        return 1
    prs = pull_requests(repo) if repo else None
    shown = 0
    print(f"Local branches not contained in {BASE} (as last fetched)")
    for line in listing.splitlines():
        name, head = line.split("\t")
        if git(root, "merge-base", "--is-ancestor", head, BASE).returncode == 0:
            continue
        shown += 1
        counts = (output(root, "rev-list", "--left-right", "--count", f"{BASE}...{head}") or "? ?").split()
        print(f"\n{clean(name)}  {head[:8]}  ahead {counts[1]}, behind {counts[0]}")
        print("  merge: " + merge_state(root, common, head))
        if name in trees:
            status = git(trees[name], "status", "--porcelain")
            dirty = "unknown" if status.returncode else f"{len(status.stdout.splitlines())} changed path(s)"
            print(f"  worktree: {clean(trees[name])} ({dirty})")
        if repo:
            if prs is None:
                print("  pull request: unknown (GitHub query failed)")
            elif name in prs:
                row = prs[name]
                moved = "" if row.get("headRefOid") == head else "; its head differs from this branch"
                print(f"  pull request: #{row['number']} {clean(row.get('state'), 20)}{moved}")
            else:
                print("  pull request: none among the latest 200")
        claim = claims(state, name, head)
        if claim:
            print(f"  checkpoint claim ({claim[0]}, not verification): {claim[1]}")
    print(f"\n{shown} branch(es).")
    return 0


def events(path):
    try:
        with path.open(errors="replace") as handle:
            for line in handle:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if isinstance(event, dict):
                    yield event
    except OSError:
        return


def replay(run, scratch, command):
    """Whether today's guard admits a command it once refused."""
    (scratch / "config.json").write_text(json.dumps(load(run / "config.json")))
    answer = guard.pretool({"tool_name": "Bash", "tool_input": {"command": command}}, scratch, run / "runtime/bin/appdev")
    return not answer


def friction(run, scratch):
    uses, returned, found, result = {}, set(), collections.Counter(), {}
    denials = collections.Counter()
    for event in events(run / "events.jsonl"):
        if event.get("type") == "result":
            result = event
        message = event.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use":
                uses[str(block.get("id"))] = block
            elif block.get("type") == "tool_result":
                key = str(block.get("tool_use_id"))
                returned.add(key)
                if block.get("is_error") is not True:
                    continue
                text = block.get("content")
                if isinstance(text, list):
                    text = " ".join(str(x.get("text", "")) for x in text if isinstance(x, dict))
                text = str(text)
                found["tool errors"] += 1
                use = uses.get(key, {})
                args = use.get("input") if isinstance(use.get("input"), dict) else {}
                refused = re.match(r"PreToolUse:\w+ hook error: (.*)", text)
                if refused:
                    reason = clean(re.sub(r"/\S+/appdev\b", "appdev", refused.group(1)), 90)
                    state = ""
                    if use.get("name") == "Bash" and isinstance(args.get("command"), str):
                        state = " [now admitted]" if replay(run, scratch, args["command"]) else " [still refused]"
                    denials[reason + state] += 1
                elif re.match(r"Permission to use \w+ has been denied", text):
                    found["permission denials: " + clean(use.get("name", "unknown"), 40)] += 1
                elif "Command timed out" in text:
                    found["command timeouts"] += 1
                if "still holds the lock" in text:
                    found["test lock waits that gave up"] += 1
    found["agent calls without a result"] = sum(1 for k, u in uses.items()
                                                if u.get("name") in ("Agent", "Task") and k not in returned)
    return found, denials, result


def retro(state, limit):
    selected = runs(state)[-limit:]
    if not selected:
        print("No recorded runs.")
        return 0
    totals = collections.Counter()
    print("Observations from private run logs; not verification of any work. Keep this output private.")
    with tempfile.TemporaryDirectory(prefix="appdev-replay-") as temp:
        for run in selected:
            outcome = load(run / "outcome.json")
            found, denials, result = friction(run, Path(temp))
            print(f"\n{run.name}: {clean(outcome.get('outcome') or 'no outcome recorded', 40)}")
            reasons = outcome.get("reasons")
            for reason in reasons if isinstance(reasons, list) else []:
                print("  reason: " + clean(reason))
            duration = result.get("duration_ms")
            if isinstance(duration, (int, float)):
                print(f"  duration: {int(duration // 60000)} min")
            usage = result.get("modelUsage")
            for model, row in sorted(usage.items()) if isinstance(usage, dict) else []:
                cost = row.get("costUSD") if isinstance(row, dict) else None
                if isinstance(cost, (int, float)):
                    print(f"  {clean(model, 60)}: {cost:.2f} USD (API-equivalent estimate)")
            for key, count in sorted(found.items()):
                if count:
                    print(f"  {key}: {count}")
                    totals[key] += count
            for key, count in denials.most_common():
                print(f"  guard refusal x{count}: {key}")
                totals["guard refusals"] += count
    print(f"\nTotals over {len(selected)} run(s)")
    for key, count in sorted(totals.items()):
        print(f"  {key}: {count}")
    return 0


def main(argv):
    if len(argv) == 5 and argv[0] == "branches":
        return branches(Path(argv[1]), Path(argv[2]), Path(argv[3]), argv[4])
    if len(argv) == 3 and argv[0] == "retro":
        return retro(Path(argv[1]), int(argv[2]))
    print("usage: appdev_report.py branches ROOT COMMON STATE REPO | retro STATE LIMIT", file=sys.stderr)
    return 2


if __name__ == "__main__":
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)  # piping into head is normal
    sys.exit(main(sys.argv[1:]))
