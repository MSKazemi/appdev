#!/usr/bin/env python3
"""Advisory record of test commands per commit. It never skips or replaces a test."""
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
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


def snapshot(root):
    """HEAD, and whether the files git can vouch for match it exactly."""
    clean = (not git(root, "status", "--porcelain", "--untracked-files=all").strip()
             and not any(x[:1] == "S" or x[:1].islower() for x in git(root, "ls-files", "-v").split("\n")))
    return {"head": git(root, "rev-parse", "HEAD").strip(), "clean": clean}


def fingerprint(root, cwd, argv):
    """What can differ although the commit does not: host, tool, lockfiles."""
    where = Path(root) / cwd
    found = shutil.which(argv[0]) if os.sep not in argv[0] else str(where / argv[0])
    tool = argv[0]
    if found:
        path = Path(found).resolve()
        if Path(root).resolve() not in path.parents:  # inside the tree, HEAD covers it
            try:
                info = path.stat()
                tool = f"{path}:{info.st_size}:{info.st_mtime_ns}"
            except OSError:
                tool = f"{path}:missing"
    parts = [platform.platform(), platform.python_version(), tool, os.environ.get("VIRTUAL_ENV", "")]
    for directory in sorted({Path(root), where}):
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
    print(f"Test evidence for {current['head'][:12]} (advisory; required gates still run fresh)")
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
