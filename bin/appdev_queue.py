#!/usr/bin/env python3
"""Repeat one unattended run until a time; survive a reboot without guessing.

It never changes publication mode, scope or limits, and stops for a person on
anything unexpected."""
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time

QUEUE, STOP, LOCK = "queue.json", "queue.stop", "queue.lock"
MAX_AHEAD = 7 * 24 * 3600


def load(path):
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save(state, queue):
    temporary = state / f"{QUEUE}.{os.getpid()}"
    with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as handle:
        json.dump(queue, handle)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, state / QUEUE)


def boot_id():
    return Path(os.environ.get("APPDEV_BOOT_ID_FILE", "/proc/sys/kernel/random/boot_id")).read_text().strip()


def parse_until(text, now=None):
    now = dt.datetime.now() if now is None else now
    try:
        if len(text) <= 5:
            clock = dt.datetime.strptime(text, "%H:%M")
            when = now.replace(hour=clock.hour, minute=clock.minute, second=0, microsecond=0)
            if when <= now:
                when += dt.timedelta(days=1)
        else:
            when = dt.datetime.strptime(text.replace("T", " "), "%Y-%m-%d %H:%M")
    except ValueError:
        raise ValueError("--until takes HH:MM or 'YYYY-MM-DD HH:MM'") from None
    ahead = (when - now).total_seconds()
    if not 3600 <= ahead <= MAX_AHEAD:
        raise ValueError("--until must be at least one hour and at most seven days ahead")
    return when.timestamp()


def locked(path):
    with open(path, "a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return True
    return False


def add(state, until, recover, words):
    if (state / QUEUE).exists() and locked(state / LOCK):
        raise ValueError("a queue is running; stop it first")
    save(state, {"id": secrets.token_hex(8), "words": words, "until": parse_until(until), "recover_after_reboot": recover,
                 "state": "idle", "recovered": False, "runs": 0, "note": ""})
    (state / STOP).unlink(missing_ok=True)
    print("Queued: " + " ".join(words) + f", repeating until {until}. Start it with: appdev queue run")


def current_run(state):
    try:
        return (state / "current").read_text().strip()
    except OSError:
        return ""


def processes_inside(root):
    """Other processes of this user working in any worktree of the repository."""
    listing = subprocess.run(["git", "-C", str(root), "worktree", "list", "--porcelain", "-z"],
                             capture_output=True, timeout=60, check=True).stdout
    trees = [Path(os.fsdecode(x[9:])).resolve() for x in listing.split(b"\0") if x.startswith(b"worktree ")]
    mine, pid = set(), os.getpid()
    while pid > 1 and pid not in mine:
        mine.add(pid)
        try:
            pid = int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
    found = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit() or int(entry.name) in mine:
            continue
        try:
            cwd = Path(os.readlink(entry / "cwd"))
        except OSError:
            continue
        if any(cwd == tree or tree in cwd.parents for tree in trees):
            found.append(int(entry.name))
    return found


def finish(state, queue, note, code=0):
    queue.update(state="stopped", note=note)
    save(state, queue)
    print("Queue stopped: " + note)
    return code


def minimum_seconds():
    return int(os.environ.get("APPDEV_QUEUE_MIN_SECONDS", "600"))


def verdict(run, outcome, elapsed, code=0):
    """(note, exit status) when a recorded run ends the queue, else None."""
    if code or outcome.get("outcome") != "CHECKPOINT_RECORDED":
        return f"{run} was not verified (exit {code}); inspect appdev status", 1
    if outcome.get("checkpoint_reason") == "blocked":
        return f"{run} reported it is blocked", 0
    if elapsed < minimum_seconds():
        return f"{run} ended after {int(elapsed)} s; not repeating such a short run", 0
    return None


def resume(state, root, queue):
    """After the runner itself was interrupted: (recover, stop verdict)."""
    run = current_run(state)
    if run == queue.get("run_before"):
        return False, None  # no run had been created
    try:
        owner = (state / run / "queue-id").read_text().strip()
    except OSError:
        owner = ""
    if owner != queue.get("id"):
        return False, (f"{run} was not started by this queue; inspect it, then add the queue again", 1)
    outcome = load(state / run / "outcome.json")
    if outcome:
        return False, verdict(run, outcome, outcome.get("time", 0) - queue.get("started", 0))
    why = None
    if not queue.get("recover_after_reboot"):
        why = "automatic recovery was not enabled"
    elif queue.get("recovered"):
        why = "this queue already recovered once"
    elif queue.get("boot_id") == boot_id():
        why = "the machine did not reboot, so old processes may survive"
    elif locked(state / "run.lock") or locked(state / "test.lock"):
        why = "a run or test lock is held"
    elif processes_inside(root):
        why = "processes are working in the repository's worktrees"
    if why:
        return False, (f"a run was interrupted and {why}; inspect appdev recover, then add the queue again", 1)
    return True, None


def run_queue(state, root, launcher):
    with open(state / LOCK, "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ValueError("the queue is already running") from None
        queue = load(state / QUEUE)
        if not queue:
            print("No queue. Create one with: appdev queue add --until HH:MM [start options]")
            return 0
        if queue.get("state") == "stopped":
            print("Queue stopped earlier: " + str(queue.get("note")))
            return 0
        recover = False
        if queue.get("state") == "running":
            recover, ended = resume(state, root, queue)
            if ended:
                return finish(state, queue, *ended)
            if recover:
                queue["recovered"] = True
                print("Recovering once after a reboot.")
        while True:
            if (state / STOP).exists():
                return finish(state, queue, "operator stop")
            hours = min(24, int((queue["until"] - time.time()) // 3600))
            if hours < 1:
                return finish(state, queue, "end time reached (less than one hour left)")
            before = current_run(state)
            queue.update(state="running", boot_id=boot_id(), run_before=before, started=time.time())
            save(state, queue)  # before launching, so a power cut is noticed
            words = queue["words"]
            command = [str(launcher), *words, *([] if "--unattended" in words else ["--unattended"]), f"--hours={hours}"]
            if recover:
                command.append("--recover")
                recover = False
            started = time.monotonic()
            code = subprocess.run(command, cwd=root, env=dict(os.environ, APPDEV_QUEUED=queue["id"])).returncode
            elapsed = time.monotonic() - started
            run = current_run(state)
            if (state / STOP).exists():
                return finish(state, queue, "operator stop")
            if run == before:
                return finish(state, queue, f"the run could not start (exit {code})", 1)
            queue["runs"] += 1
            ended = verdict(run, load(state / run / "outcome.json"), elapsed, code)
            if ended:
                return finish(state, queue, *ended)
            queue["state"] = "idle"
            save(state, queue)


def unit(root, launcher):
    def quoted(value):
        return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%") + '"'
    name = "appdev-queue-" + "".join(c if c.isalnum() else "-" for c in Path(root).name)
    print(f"""# Save as ~/.config/systemd/user/{name}.service, then:
#   systemctl --user daemon-reload && systemctl --user enable {name}
#   loginctl enable-linger   (so it starts after boot without a login)
[Unit]
Description=AppDev run queue

[Service]
Type=simple
WorkingDirectory={str(root).replace('%', '%%')}
Environment={quoted('PATH=' + os.environ.get('PATH', ''))}
ExecStartPre=/bin/sleep 60
ExecStart={quoted(launcher).replace('$', '$$')} queue run

[Install]
WantedBy=default.target""")


def main(argv):
    action, state, root, launcher, *rest = argv
    state = Path(state)
    if action == "add":
        add(state, rest[0], rest[1] == "1", rest[2:])
    elif action == "run":
        return run_queue(state, root, launcher)
    elif action == "status":
        queue = load(state / QUEUE)
        if not queue:
            print("No queue.")
            return 0
        running = locked(state / LOCK)
        print("Queue: " + ("running" if running else "interrupted" if queue["state"] == "running" else queue["state"]))
        print("Command: " + " ".join(queue["words"]))
        print("Until: " + time.strftime("%Y-%m-%d %H:%M", time.localtime(queue["until"])))
        print(f"Runs completed or ended: {queue['runs']}; recover after reboot: "
              + ("yes" if queue["recover_after_reboot"] else "no"))
        if queue.get("note"):
            print("Note: " + queue["note"])
    elif action == "cancel":
        if locked(state / LOCK):
            raise ValueError("the queue is running; use appdev stop first")
        (state / QUEUE).unlink(missing_ok=True)
        (state / STOP).unlink(missing_ok=True)
        print("Queue removed.")
    elif action == "unit":
        unit(root, launcher)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        sys.exit(f"appdev queue: {error}")
