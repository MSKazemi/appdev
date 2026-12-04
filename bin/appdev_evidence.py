#!/usr/bin/env python3
"""Advisory record of test commands per commit. It never skips or replaces a test."""
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import sys
import time

MAX_AGE = 24 * 3600
KEEP = 500
FILE = "evidence.jsonl"
LOCKFILES = ("package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lockb", "poetry.lock", "uv.lock", "Pipfile.lock",
             "requirements.txt", "Cargo.lock", "go.sum", "Gemfile.lock", "composer.lock", "gradle.lockfile")


def git(root, *args):
    done = subprocess.run(["git", "--no-optional-locks", "-C", str(root), *args], capture_output=True,
                          text=True, errors="replace", timeout=60, check=True)
    return done.stdout


def is_device(path):
    try:
        return stat.S_ISCHR(os.lstat(path).st_mode)
    except OSError:
        return False


def snapshot(root):
    """HEAD, and whether the files git can vouch for match it exactly."""
    status = "git status --porcelain --untracked-files=all --ignore-submodules=none"
    def everywhere(command):  # in every nested submodule, whatever its parent ignores
        return git(root, "submodule", "foreach", "--quiet", "--recursive", command)
    marks = git(root, "ls-files", "-v") + everywhere("git ls-files -v")
    # Inside Claude Code's native sandbox, absent protected dotfiles show up as
    # untracked character devices (/dev/null mounts). Git cannot track a device.
    entries = [x for x in git(root, *status.split()[1:], "-z").split("\0") if x]
    own = [x for x in entries if not (x.startswith("?? ") and is_device(Path(root) / x[3:]))]
    clean = (not own and not everywhere(status).strip()
             and not any(x[:1] == "S" or x[:1].islower() for x in marks.split("\n")))
    return {"head": git(root, "rev-parse", "HEAD").strip(), "clean": clean}


# Variables that differ between sessions or commands without changing a test.
# Whole names or a prefix ending in "_": TERMINATE_EARLY is not a terminal.
VOLATILE = re.compile(r"(?:APPDEV|CLAUDE|OTEL|XDG_SESSION)_\w+|CLAUDECODE|"
                      r"SSH_(?:AUTH_SOCK|AGENT_PID|CLIENT|CONNECTION|TTY|ASKPASS)|GIT_SSH(?:_COMMAND|_VARIANT)?|"
                      r"TERM|TERM_PROGRAM(?:_VERSION)?|TERM_SESSION_ID|BASH_(?:DEFAULT|MAX)_TIMEOUT_MS|"
                      r"PWD|OLDPWD|SHLVL|_|COLUMNS|LINES|AI_AGENT|TRACEPARENT|GH_TOKEN|GITHUB_TOKEN|"
                      r"DISPLAY|WAYLAND_DISPLAY|WINDOWID|DBUS_SESSION_BUS_ADDRESS|INVOCATION_ID|JOURNAL_STREAM")
PUSH_BLOCK = "url.appdev-local-no-push://"


def comparable_environment(environ):
    """Without volatile names and the Git config entries a local run injects."""
    kept = {k: v for k, v in environ.items() if not VOLATILE.fullmatch(k) and not k.startswith("GIT_CONFIG_")}
    kept.update({k: v for k, v in environ.items() if k.startswith("GIT_CONFIG_")
                 and not re.fullmatch(r"GIT_CONFIG_(?:COUNT|KEY_\d+|VALUE_\d+)", k)})
    try:
        count = int(environ.get("GIT_CONFIG_COUNT", "0"))
    except ValueError:
        count = 0
    pairs = [(environ.get(f"GIT_CONFIG_KEY_{n}", ""), environ.get(f"GIT_CONFIG_VALUE_{n}", "")) for n in range(min(count, 1000))]
    kept["git config from environment"] = json.dumps([p for p in pairs if not p[0].startswith(PUSH_BLOCK)])
    return kept


def environment():
    return hashlib.sha256(json.dumps(sorted(comparable_environment(os.environ).items())).encode()).hexdigest()


def fingerprint(root, cwd, argv):
    """What can differ although the commit does not: place, host, tool, environment, lockfiles."""
    top = Path(root).resolve()
    where = top / cwd
    found = shutil.which(argv[0]) if os.sep not in argv[0] else str(where / argv[0])
    tool = argv[0]
    if found:
        path = Path(found).resolve()
        try:
            if top in path.parents:  # it may be ignored, so compare its content
                tool = f"{path}:{hashlib.sha256(path.read_bytes()).hexdigest()}"
            else:
                info = path.stat()
                tool = f"{path}:{info.st_size}:{info.st_mtime_ns}"
        except OSError:
            tool = f"{path}:unreadable"
    # The worktree itself counts: ignored files differ from one to another.
    parts = [str(top), platform.platform(), platform.python_version(), tool, environment()]
    for directory in sorted({top, where}):
        for name in LOCKFILES:
            try:
                parts.append(name + ":" + hashlib.sha256((directory / name).read_bytes()).hexdigest())
            except OSError:
                pass
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def records(state):
    try:
        lines = (Path(state) / FILE).read_text(errors="replace").splitlines()
    except OSError:
        return []
    rows = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def record(state, root, before, rc, seconds, argv):
    before = json.loads(before)
    after = snapshot(root)
    cwd = os.path.relpath(os.getcwd(), root)
    row = {"time": time.time(), "argv": argv, "cwd": cwd, "head": before["head"],
           "clean": before["clean"] and after["clean"] and before["head"] == after["head"],
           "exit": rc, "seconds": seconds, "fingerprint": fingerprint(root, cwd, argv)}
    rows = records(state)[-(KEEP - 1):] + [row]
    target = Path(state) / FILE
    temporary = target.with_name(f"{FILE}.{os.getpid()}")
    with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as handle:
        handle.write("".join(json.dumps(r) + "\n" for r in rows))
    os.replace(temporary, target)


def matching(state, root, now=None):
    """The latest record of each command at this clean HEAD, if it still applies."""
    current = snapshot(root)
    if not current["clean"]:
        return current, []
    latest = {}
    for row in records(state):
        if row.get("head") == current["head"] and isinstance(row.get("argv"), list) and row["argv"]:
            latest[(row.get("cwd"), tuple(row["argv"]))] = row
    now = time.time() if now is None else now
    return current, [row for row in latest.values()
                     if row.get("clean") is True and 0 <= now - row.get("time", 0) <= MAX_AGE
                     and row.get("fingerprint") == fingerprint(root, row.get("cwd", "."), row["argv"])]


def show(state, root):
    current, rows = matching(state, root)
    print(f"Test evidence for {current['head'][:12]} (advisory; ignored files and outside services are not compared; required gates still run fresh)")
    if not current["clean"]:
        print("The worktree is not clean: no earlier evidence applies.")
    elif not rows:
        print("No matching record from the last 24 hours.")
    for row in rows:
        command = "".join(c if c.isprintable() else " " for c in " ".join(row["argv"]))[:300]
        age = int((time.time() - row["time"]) // 60)
        print(f"  exit {row['exit']} after {row['seconds']} s, {age} min ago, in {row['cwd']}: {command}")


def main(argv):
    if argv[:1] == ["snapshot"] and len(argv) == 2:
        print(json.dumps(snapshot(argv[1])))
    elif argv[:1] == ["record"] and len(argv) > 6:
        record(argv[1], argv[2], argv[3], int(argv[4]), int(argv[5]), argv[6:])
    elif argv[:1] == ["list"] and len(argv) == 3:
        show(argv[1], argv[2])
    else:
        sys.exit("usage: appdev_evidence.py snapshot ROOT | record STATE ROOT BEFORE EXIT SECONDS ARGV... | list STATE ROOT")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        sys.exit(f"appdev evidence: {error}")
