#!/usr/bin/env python3
"""Session-local admission and conservative shutdown evidence; not a sandbox."""
from contextlib import contextmanager
import fcntl
import fnmatch
import hashlib
import json
import os
import re
from pathlib import Path
import shlex
import stat
import subprocess
import sys
import tempfile
import time

from appdev_routing import POLICY, admission_error

INTERRUPTED = {"killed", "stopped", "cancelled", "canceled"}
TERMINAL = INTERRUPTED | {"completed", "failed"}
SPAWN = {"Agent", "Task"}
REVIEW_SPECIALISTS = {"code-reviewer", "silent-failure-hunter", "pr-test-analyzer",
                      "type-design-analyzer", "comment-analyzer"}
TOOLKIT_PREFIX = "pr-review-toolkit:"
NATIVE_METRICS_ENV = {
    "CLAUDE_CODE_ENABLE_TELEMETRY": "1",
    "OTEL_METRICS_EXPORTER": "otlp",
    "OTEL_LOGS_EXPORTER": "none",
    "OTEL_TRACES_EXPORTER": "none",
    "CLAUDE_CODE_ENHANCED_TELEMETRY_BETA": "0",
    "ENABLE_ENHANCED_TELEMETRY_BETA": "0",
    "OTEL_EXPORTER_OTLP_ENDPOINT": "http://127.0.0.1:4318",
    "OTEL_EXPORTER_OTLP_PROTOCOL": "http/protobuf",
    "OTEL_EXPORTER_OTLP_METRICS_ENDPOINT": "http://127.0.0.1:4318/v1/metrics",
    "OTEL_EXPORTER_OTLP_METRICS_PROTOCOL": "http/protobuf",
    "OTEL_EXPORTER_OTLP_HEADERS": "",
    "OTEL_EXPORTER_OTLP_METRICS_HEADERS": "",
    "OTEL_METRIC_EXPORT_INTERVAL": "10000",
    "OTEL_METRICS_INCLUDE_ACCOUNT_UUID": "false",
    "OTEL_METRICS_INCLUDE_REPOSITORY": "false",
    "OTEL_RESOURCE_INCLUDE_HOST": "0",
    "OTEL_RESOURCE_ATTRIBUTES": "",
    "OTEL_METRICS_INCLUDE_RESOURCE_ATTRIBUTES": "false",
    "OTEL_LOG_USER_PROMPTS": "0",
    "OTEL_LOG_ASSISTANT_RESPONSES": "0",
    "OTEL_LOG_TOOL_DETAILS": "0",
    "OTEL_LOG_TOOL_CONTENT": "0",
    "OTEL_LOG_MANAGED_SETTINGS": "0",
    "OTEL_LOG_RAW_API_BODIES": "0",
}
UNSUPPORTED = {"Workflow", "Monitor", "TeamCreate", "CronCreate", "ScheduleWakeup", "PowerShell"}
RUNTIME_PROTOCOL = 1
RUNTIME_FILES = (
    "bin/appdev", "bin/appdev_guard.py", "bin/appdev_monitor.py",
    "bin/appdev_agents.py", "bin/appdev_routing.py", "bin/appdev_clean.py", "bin/appdev_evidence.py",
    "AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md",
)


def load(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(path, data):
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=True) + "\n", encoding="utf-8")
    tmp.replace(path)



def digest(data):
    return hashlib.sha256(data).hexdigest()


def runtime_identity(files):
    return digest(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("ascii"))


def source_head(source):
    # A copied installation need not have Git metadata. The exact working
    # bytes, rather than HEAD alone, identify the snapshot (dirty installs
    # are supported for development and offline testing).
    if not (source / ".git").exists():
        return None
    return subprocess.check_output(["git", "-C", str(source), "rev-parse", "--verify", "HEAD"],
                                   stderr=subprocess.DEVNULL, timeout=5).decode("ascii").strip()


def snapshot_runtime(run, source):
    source = source.resolve()
    head = source_head(source)
    contents = {name: (source / name).read_bytes() for name in RUNTIME_FILES}
    if not all(contents.values()):
        raise ValueError("runtime source contains an empty required file")
    # Refuse a detected installation update during startup; this is not a
    # filesystem transaction. Do not update the installation during startup.
    if any((source / name).read_bytes() != data for name, data in contents.items()) or source_head(source) != head:
        raise ValueError("installation changed during runtime capture; retry after updating")
    snapshot = run / "runtime"
    snapshot.mkdir(mode=0o700)
    for name, data in contents.items():
        dest = snapshot / name
        dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        dest.write_bytes(data)
        dest.chmod(0o500 if name == "bin/appdev" else 0o400)
    files = {name: digest(data) for name, data in contents.items()}
    save(run / "runtime.json", {"protocol": RUNTIME_PROTOCOL, "identity": runtime_identity(files),
                                "source_head": head, "files": files})
    return verify_runtime(run)


def runtime_manifest(run):
    config = load(run / "config.json")
    path = run / "runtime.json"
    if not path.exists() and not (run / "runtime").exists() and "runtime_protocol" not in config:
        return None  # pre-snapshot legacy run
    meta = load(path)
    if (type(meta.get("protocol")) is not int or meta["protocol"] != RUNTIME_PROTOCOL
            or config.get("runtime_protocol", RUNTIME_PROTOCOL) != RUNTIME_PROTOCOL):
        raise ValueError("missing or unsupported runtime protocol")
    files = meta.get("files")
    if (not isinstance(files, dict) or set(files) != set(RUNTIME_FILES)
            or any(not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value)
                   for value in files.values()) or meta.get("identity") != runtime_identity(files)):
        raise ValueError("invalid runtime manifest")
    return meta


def verify_runtime(run):
    meta = runtime_manifest(run)
    if meta is not None:
        for name, expected in meta["files"].items():
            path = run / "runtime" / name
            if path.is_symlink() or digest(path.read_bytes()) != expected:
                raise ValueError("runtime snapshot content mismatch")
    return meta


def git(root, *args):
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
    return subprocess.check_output(["git", "-C", str(root), *args], env=env,
                                   stderr=subprocess.DEVNULL, timeout=30)


def is_device(path):
    try:
        return stat.S_ISCHR(os.lstat(path).st_mode)
    except OSError:
        return False


def sandbox_placeholder(worktree, entry):
    """An untracked entry that is only the native sandbox's /dev/null mount.

    Inside Claude Code's Linux sandbox, protected dotfiles that do not exist
    (.bashrc, .gitconfig, .mcp.json, .claude/settings.json, ...) appear as
    character devices. Git can never track a device, and outside the sandbox
    the paths are absent, so a checkpoint taken from sandboxed Bash would
    otherwise never match the launcher's own inventory.
    """
    if not entry.startswith("?? "):
        return False
    path = os.path.join(worktree, entry[3:])
    if not entry.endswith("/"):
        return is_device(path)
    try:  # A wholly untracked directory: placeholders only, nothing real.
        inner = git(worktree, "--literal-pathspecs", "status", "--porcelain=v1", "-z", "--untracked-files=all",
                    "--", entry[3:]).split(b"\0")
    except (OSError, subprocess.SubprocessError):
        return False
    names = [os.fsdecode(x)[3:] for x in inner if x.startswith(b"?? ")]
    return bool(names) and len(names) == len([x for x in inner if x]) and all(is_device(os.path.join(worktree, n)) for n in names)


def inventory(root):
    """Record refs and dirty paths, not file contents; never modify a checkout."""
    result = []
    for record in git(root, "worktree", "list", "--porcelain", "-z").split(b"\0\0"):
        fields = {}
        for field in record.split(b"\0"):
            if field:
                key, _, value = field.partition(b" ")
                fields[os.fsdecode(key)] = os.fsdecode(value)
        if "worktree" not in fields:
            continue
        row = {"path": fields["worktree"], "head": fields.get("HEAD", "unknown"),
               "branch": fields.get("branch", "detached"), "locked": "locked" in fields,
               "prunable": "prunable" in fields}
        try:
            row["changes"] = [x for x in (os.fsdecode(x) for x in git(row["path"], "status", "--porcelain=v1", "-z", "--untracked-files=normal").split(b"\0") if x)
                              if not sandbox_placeholder(row["path"], x)]
        except (OSError, subprocess.SubprocessError):
            row["error"] = "worktree status unavailable"
        result.append(row)
    if not result:
        raise ValueError("empty worktree inventory")
    return result


HANDOFF_LIMIT = 40000


def lock_state(reason):
    """Whether the process named in a worktree lock reason still runs, else None."""
    found = re.search(r"\(pid (\d+)(?: start (\d+))?\)", reason)
    if not found:
        return None
    pid, start = found.groups()
    try:
        # Field 22, the start time; the command name before ")" may hold spaces.
        actual = Path(f"/proc/{pid}/stat").read_text(errors="replace").rsplit(")", 1)[1].split()[19]
    except FileNotFoundError:
        return f"locking process {pid} is not running"
    except (OSError, IndexError):
        return f"locking process {pid} could not be checked"
    if start is None:
        return f"a process with id {pid} is running; it may be unrelated"
    return f"locking process {pid} " + ("is still running" if actual == start else "is not running (its id was reused)")


def worktree_locks(root):
    """(path, reason) for each locked worktree."""
    for record in git(root, "worktree", "list", "--porcelain", "-z").split(b"\0\0"):
        fields = dict(os.fsdecode(x).partition(" ")[::2] for x in record.split(b"\0") if x)
        if "locked" in fields:
            yield fields.get("worktree", "?"), fields["locked"]


def printable_text(value, limit):
    """The tail of a model- or tool-written value, without control characters."""
    text = value if isinstance(value, str) else ""
    text = "".join(c if c == "\n" or c.isprintable() else " " for c in text).strip()
    return text if len(text) <= limit else "..." + text[-limit:]


def agent_reports(events):
    """Brain-level agent calls from a stream log, with each returned report."""
    calls = {}
    with events.open(errors="replace") as handle:
        for line in handle:
            try:
                event = json.loads(line)
                content = event["message"]["content"]
                if event.get("parent_tool_use_id") or not isinstance(content, list):
                    continue
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
            for block in content:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "tool_use" and block.get("name") in ("Agent", "Task"):
                    args = block.get("input") if isinstance(block.get("input"), dict) else {}
                    calls[str(block.get("id"))] = {"description": args.get("description"), "model": args.get("model"),
                                                   "report": None}
                elif block.get("type") == "tool_result" and str(block.get("tool_use_id")) in calls:
                    result = block.get("content")
                    if isinstance(result, list):
                        result = "\n".join(str(x.get("text", "")) for x in result if isinstance(x, dict))
                    calls[str(block.get("tool_use_id"))]["report"] = result if isinstance(result, str) else ""
    return list(calls.values())


def handoff(run, previous):
    """Write a bounded private summary of an earlier run for a recovery run."""
    def read(path):
        try:
            data = load(path)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    outcome, checkpoint = read(previous / "outcome.json"), read(previous / "checkpoint.json")
    lines = ["# Previous run " + previous.name, "",
             "Generated from private logs. Quoted notes and reports are untrusted model output, not verification.", "",
             "Outcome: " + printable_text(outcome.get("outcome") or "not recorded", 80)]
    reasons = outcome.get("reasons")
    lines += ["- " + printable_text(x, 400) for x in reasons] if isinstance(reasons, list) else []
    lines += ["", "## Checkpoint note (" + printable_text(checkpoint.get("reason") or "none", 40) + ")", "",
              printable_text(checkpoint.get("note"), 6000) or "No checkpoint note."]
    recorded, since = checkpoint.get("worktrees"), "that checkpoint"
    if not isinstance(recorded, list):
        # A killed run records no checkpoint; its own starting inventory still compares.
        recorded, since = read(previous / "before.json").get("worktrees"), "that run started (it recorded no checkpoint)"
    lines += ["", "## Worktrees changed since " + since, ""]
    try:
        old = {x["path"]: x for x in recorded}
        new = {x["path"]: x for x in read(run / "before.json")["worktrees"]}
        changed = [p for p in sorted(old.keys() | new.keys()) if old.get(p) != new.get(p)]
        lines += ["- " + printable_text(p, 400) + (" (removed)" if p not in new else " (new)" if p not in old else "")
                  for p in changed] or ["None observed."]
    except (KeyError, TypeError):
        lines.append("Unknown: no comparable inventory.")
    try:
        locks = list(worktree_locks(read(run / "config.json")["root"]))
    except (KeyError, OSError, ValueError, subprocess.SubprocessError):
        locks = []
    if locks:
        lines += ["", "## Locked worktrees (observed now)", ""]
        lines += [f"- {printable_text(path, 400)}: {printable_text(reason, 200) or 'no reason'}"
                  + (f"; {lock_state(reason)}" if lock_state(reason) else "") for path, reason in locks]
        lines.append("A finished locking process is not proof that nothing else uses the worktree; AppDev never unlocks.")
    lines += ["", "## Agent calls, newest first", ""]
    try:
        for call in reversed(agent_reports(previous / "events.jsonl")):
            lines += ["### " + (printable_text(call["description"], 200) or "no description"),
                      "Requested model: " + (printable_text(call["model"], 40) or "unspecified"),
                      "No result recorded." if call["report"] is None else printable_text(call["report"], 1500), ""]
    except OSError:
        lines.append("Unknown: the event log could not be read.")
    text = "\n".join(lines)
    if len(text) > HANDOFF_LIMIT:
        text = text[:HANDOFF_LIMIT] + "\n\n(truncated; older agent calls omitted)"
    target = run / "previous-summary.md"
    with os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", errors="replace") as handle:
        handle.write(text + "\n")


# Agent registry states (appdev_agents) that no longer count as working.
AGENT_ENDED = {"COMPLETED", "FAILED", "INTERRUPTED", "RETURNED", "RETURN_ERROR"}


def one_line(value, limit=110):
    text = " ".join("".join(c if c.isprintable() else " " for c in str(value or "")[:limit * 4]).split())
    return text if len(text) <= limit else text[:limit - 3] + "..."


def span(seconds):
    minutes = int(max(0, seconds) // 60)
    return f"{minutes // 60} h {minutes % 60} min" if minutes >= 60 else f"{minutes} min" if minutes else "under a minute"


@contextmanager
def throwaway_objects(root):
    """Let merge checks write Git objects without adding any to the repository."""
    real = os.fsdecode(git(root, "rev-parse", "--path-format=absolute", "--git-path", "objects").rstrip(b"\n"))
    names = ("GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES")
    before = {name: os.environ.get(name) for name in names}
    with tempfile.TemporaryDirectory(prefix="appdev-objects.") as scratch:
        os.environ.update({names[0]: scratch, names[1]: real})
        try:
            yield
        finally:
            for name, value in before.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value


# Branches examined for "already in main"; the rest are listed without that check.
CHECK_LIMIT = 60


def local_work(root, github=False):
    """Overview lines for work that exists on this computer and is not yet in main.

    Covers every local branch, with or without a worktree. A branch whose
    changes already reached main (also by squash or rebase) is only counted.
    """
    import appdev_clean as clean  # imported late: it imports this module
    try:
        rows = inventory(root)
        tips = dict(clean.refs(root, "refs/heads/"))
        remote = dict(clean.refs(root, "refs/remotes/origin/"))
        keep = clean.kept_patterns(root)
    except (OSError, ValueError, subprocess.SubprocessError, clean.CleanError):
        return ["Work:    could not read the worktrees and branches"]
    pulls, note = None, []
    if github:
        try:
            pulls = clean.github(root, "pr", "list", "--state", "all", "--limit", "300",
                                 "--json", "number,state,headRefName,headRefOid,baseRefName")
        except (OSError, subprocess.SubprocessError, clean.CleanError):
            pulls = None
        if pulls is None:
            note = ["  Pull requests could not be read from GitHub."]
    merged_heads = {p["headRefOid"] for p in pulls or [] if p["state"] == "MERGED" and p["baseRefName"] == "main"}
    base = "refs/remotes/origin/main"
    entries = [(row["branch"].removeprefix("refs/heads/"), row["head"], len(row.get("changes") or []), row) for row in rows]
    checked_out = {name for name, *_ in entries}
    entries += [(name, sha, 0, None) for name, sha in sorted(tips.items()) if name not in checked_out]
    dirty, unfinished, landed, examined = [], [], 0, 0
    with throwaway_objects(root):
        for name, sha, changed, row in entries:
            kept = any(fnmatch.fnmatchcase(name, pattern) for pattern in keep)
            try:
                ahead = int(git(root, "rev-list", "--count", f"{base}..{sha}", "--").strip())
            except (OSError, ValueError, subprocess.SubprocessError):
                ahead = 0
            reason = None
            if ahead and examined < CHECK_LIMIT:
                examined += 1
                try:
                    reason = clean.merged_reason(root, sha, base, merged_heads)
                except (OSError, subprocess.SubprocessError, clean.CleanError):
                    reason = None
            removable = name in tips and not kept and (row is None or row["path"] != rows[0]["path"])
            if not changed and (not ahead or reason):
                landed += bool(removable and (reason or not clean.never_used(root, name)))
                continue
            parts = []
            if ahead and reason:
                parts.append("its commits are already in main")
            elif ahead:
                parts.append(f"{ahead} commit(s) not on origin/main")
                if name != "main":
                    parts.append("not pushed" if name not in remote else
                                 "pushed" if remote[name] == sha else "differs from its branch on origin")
            if changed:
                parts.append(f"{changed} uncommitted file(s)")
            matches = [p for p in pulls or [] if p["headRefName"] == name and name != "main"]
            found = sorted(matches, key=lambda p: (p["state"] != "OPEN", -p["number"]))
            if found:
                parts.append(f'PR #{found[0]["number"]} {found[0]["state"].lower()}')
            elif pulls is not None and ahead and not reason and name != "main":
                parts.append("no pull request found")
            if row is None:
                parts.append("branch without a folder")
            label = name if name != "detached" else "detached " + row["path"]
            (dirty if changed else unfinished).append(f"  - {one_line(label, 60)}: " + ", ".join(parts))
    shown = dirty + unfinished
    lines = []
    if shown:
        lines.append("Work on this computer (not yet in main, as of the last fetch):")
        lines += shown[:12] + ([f"  - and {len(shown) - 12} more (appdev branches)"] if len(shown) > 12 else [])
        lines += note if github else ["  appdev status --github also shows each branch's pull request."]
    if landed:
        lines.append(f"Merged:  {landed} other local branch(es) are already in main; appdev clean previews their removal.")
    return lines


def overview(run, root, life, now=None, github=False):
    """What a person needs first: the state, why, who is working, what is saved and what to do."""
    def read(name):
        try:
            data = load(run / name)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    now = time.time() if now is None else now
    config, progress, outcome, checkpoint = map(read, ("config.json", "progress.json", "outcome.json", "checkpoint.json"))
    live = life in {"RUNNING", "DRAIN_REQUESTED", "STARTING", "FINALIZING"}
    result = outcome.get("outcome")
    reasons = [str(x) for x in outcome.get("reasons") or []]
    drained = checkpoint.get("reason") == "drained"
    publish = config.get("publication") == "publish"
    try:
        slots = str(int((run / "slots").read_text().strip()))
    except (OSError, ValueError):
        slots = "1"
    again = "appdev start " + slots + (" --publish" if publish else "")
    issues = [n for n in config.get("issues") or [] if type(n) is int]
    if issues:
        again += " --issues=" + ",".join(map(str, issues))
    recover = ["appdev recover          (see what was left behind)",
               again + " --recover   (continue, once nothing old is still running)"]
    why, steps = "", []
    if life == "STARTING":
        state, steps = "STARTING: preparing; Claude has not started yet", ["appdev status           (check again)"]
    elif live:
        state = {"DRAIN_REQUESTED": "STOPPING: finishing work already started; nothing new begins",
                 "FINALIZING": "FINISHING: checking the results"}.get(life, "RUNNING")
        steps = ["appdev agents --watch   (live view of every agent)",
                 "appdev logs --follow    (live activity)"]
        if life == "RUNNING":
            steps.append("appdev stop             (finish safely and stop)")
    elif result == "CHECKPOINT_RECORDED":
        reason = outcome.get("checkpoint_reason")
        state = {"finished": "DONE: the run finished and saved a checkpoint",
                 "drained": "STOPPED on request: work was saved at a checkpoint",
                 "blocked": "BLOCKED: the run could not continue"}.get(reason, "ENDED with a checkpoint")
        why = "The final report says what is blocking it." if reason == "blocked" else ""
        steps = ["read the final report (below)", again + "   (when you want the next run)"]
    elif result or not live:
        state = "NEEDS YOU: the run did not end cleanly"
        if outcome.get("end_reason") == "usage limit":
            why = ("Claude's usage limit was reached, so the run stopped mid-work. This is not a problem with your code. "
                   "Recover after the limit resets; the final report has the reset time.")
        elif outcome.get("end_reason") == "transient API error":
            why = "The connection to Claude failed. This is usually temporary and not a problem with your code."
        elif outcome.get("end_reason") == "API error":
            why = "Claude stopped with an API error; the final report has the message."
        elif not result:
            why = "No result was recorded: the run was killed, the machine stopped, or Claude never started."
        elif drained or (run / "drain.request").exists():
            why = "A stop was requested but the run did not confirm that it saved its work."
        elif reasons:
            why = "AppDev could not verify the ending: " + one_line("; ".join(reasons), 160)
        steps = recover
    lines = ["=== What is going on ===", "State:   " + state]
    if why:
        lines.append("Why:     " + why)
    try:
        started = (run / "before.json").stat().st_mtime
        ended = outcome.get("time") if not live else now
        if isinstance(ended, (int, float)):
            lines.append("Time:    " + (f"running for {span(ended - started)}" if live else
                                        f"ran {span(ended - started)}, ended {span(now - ended)} ago"))
    except OSError:
        pass
    lines.append("Mode:    " + ("publish (may push, open and merge pull requests)" if publish else "local only (nothing is pushed)")
                 + ("; issues " + ", ".join(f"#{n}" for n in issues) if issues else "; whole eligible backlog"))
    registry = progress.get("agent_registry")
    calls = [r for r in (registry.get("calls") or {}).values() if isinstance(r, dict)] if isinstance(registry, dict) else []
    working = [r for r in calls if r.get("state") not in AGENT_ENDED] if live else []
    if calls:
        lines.append(f"Agents:  {len(working)} working, {len(calls) - len(working)} ended")
    for r in working[:6]:
        step = one_line(r.get("description"), 60)
        task = one_line(r.get("task") or r.get("description") or r.get("role"), 70)
        lines.append("  - " + task + (f"  [now: {step}]" if step and step != task else ""))
    lines += local_work(Path(root), github)
    report = run / "final-report.md"
    if not live and report.is_file():
        lines.append("Report:  " + str(report))
    if steps:
        lines.append("Next:")
        lines += ["  " + s for s in steps]
    return "\n".join(lines)


def describe(rows):
    for row in rows:
        print(f'{row["path"]} | {row["head"][:12]} | {row["branch"]} | '
              f'{row.get("error") or str(len(row.get("changes", []))) + " status entries"}'
              + (" | locked" if row["locked"] else ""))
        for line in row.get("changes", [])[:20]:
            print("  " + repr(line))


def explain_inventory(rows):
    """What the recovery listing means and what to do with it. Reads only."""
    lines = ["", "=== How to read this (nothing was changed) ===",
             "Each line above is one folder: path | commit | branch | changed or untracked files."]
    attention = []
    for row in rows:
        facts = []
        if row.get("error"):
            facts.append("its status could not be read")
        if row.get("changes"):
            facts.append(f'{len(row["changes"])} uncommitted file(s); see: git -C {shlex.quote(row["path"])} status')
        if row.get("reason") is not None:
            state = lock_state(row["reason"])
            facts.append("locked" + (f" ({state})" if state else ""))
        if row.get("prunable"):
            facts.append("the folder is missing")
        if facts:
            attention.append(f'  - {row["path"]}: ' + "; ".join(facts))
    if attention:
        lines.append("Look at these before a new run:")
        lines += attention
    else:
        lines.append("No uncommitted files, locks or missing folders.")
    lines += ["Next:",
              "  appdev status            (how the last run ended, work not yet in main, the exact restart command)",
              "  appdev start N --recover (only when no earlier Claude or test process still uses these folders)",
              "  appdev clean             (preview which merged branches can be removed)"]
    return "\n".join(lines)


def target_sets_attribution(root):
    """Whether the target's own Claude settings say what attribution to add."""
    for name in ("settings.json", "settings.local.json"):
        try:
            data = load(Path(root) / ".claude" / name)
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and ("attribution" in data or "includeCoAuthoredBy" in data):
            return True
    return False


def target_wants_attribution(root):
    """Whether the target's own Claude settings ask for attribution text."""
    for name in ("settings.json", "settings.local.json"):
        try:
            data = load(Path(root) / ".claude" / name)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        text = data.get("attribution")
        if data.get("includeCoAuthoredBy") is True or (isinstance(text, dict) and any(text.values())):
            return True
    return False


# Attribution lines naming an AI assistant. The start may also be a quote, "=" or
# a literal \n, so that the line is found inside a shell command. A person who is
# called Claude does not match: the model name or Anthropic's address is required.
AI_ATTRIBUTION = re.compile(
    r"""(?:^|["'=\n]|\\n)[ \t]*(?:"""
    r"""co-authored-by:[^\n"']*?(?:noreply@anthropic\.com|\bclaude[ \t]+(?:code|opus|sonnet|haiku|fable)\b"""
    r"""|\bgithub[ \t]+copilot\b|\bchatgpt\b|\bopenai[ \t]+codex\b)"""
    r"""|(?:\U0001F916[ \t]*)?generated[ \t]+(?:with|by)[ \t]+\[?claude[ \t]+code\b)""",
    re.IGNORECASE | re.MULTILINE)
ATTRIBUTION_REFUSED = ("an AI co-author or \"generated with\" line is not allowed: this target's Claude "
                       "settings do not ask for attribution. ")
GIT_VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env",
                     "--attr-source", "--super-prefix"}
PUSH_VALUE_OPTIONS = {"-o", "--push-option", "--repo", "--receive-pack", "--exec"}


def writes_message(tokens):
    """A command that records a commit message or pull request text."""
    n = names(tokens)
    for i, name in enumerate(n):
        words = list(operands(tokens[i + 1:], GIT_VALUE_OPTIONS | {"-R", "--repo"}))
        if name == "git" and words[:1] and words[0] in ("commit", "commit-tree", "merge", "tag", "interpret-trailers"):
            return True
        if name == "gh" and words[:1] == ["pr"] and words[1:2] and words[1] in ("create", "edit", "merge", "comment"):
            return True
    return False


def pushed_attribution(parts, cwd):
    """Short ids of unpublished commits a push would send that carry AI
    attribution, such as work prepared by an earlier run. Best effort: a push
    whose directory or source cannot be read from the command is not checked."""
    found, directory = [], Path(cwd or ".")
    for part in parts:
        if part[:1] == ["cd"] and len(part) == 2:
            directory = directory / part[1]
            continue
        if not git_push(part):
            continue
        rest = part[names(part).index("git") + 1:]
        where = directory
        for i, option in enumerate(rest[:-1]):
            if option == "-C":
                where = where / rest[i + 1]
        if "push" not in rest:
            continue
        args = rest[rest.index("push") + 1:]
        if "--delete" in args or "-d" in args:
            continue
        # A trailing file descriptor belongs to a redirection such as 2>&1.
        words = [w for w in operands(args, PUSH_VALUE_OPTIONS) if not w.isdigit()]
        if {"--all", "--mirror", "--branches"} & set(args):
            sources = ["--branches"]
        else:
            sources = [w.lstrip("+").split(":")[0] for w in words[1:]] or ["HEAD"]
        for source in sources:
            if not source or (source.startswith("-") and source != "--branches"):
                continue
            try:
                log = git(where, "log", "-n", "200", "--format=%h%x01%B%x00", source, "--not", "--remotes", "--")
            except (OSError, subprocess.SubprocessError):
                continue
            for record in log.decode("utf-8", "replace").split("\0"):
                short, _, message = record.strip().partition("\x01")
                if short and AI_ATTRIBUTION.search(message):
                    found.append(short)
    return found


def configure(run, launcher, root, publication, review_specialist="", native_sandbox=False, native_metrics=False,
              allow_opus=False, issues="",
              unattended=False, hours="", scratch=""):
    if scratch and not re.fullmatch(r"/[A-Za-z0-9_./-]+", scratch):
        raise ValueError("invalid scratch directory")
    if issues and not re.fullmatch(r"[1-9][0-9]*(,[1-9][0-9]*)*", issues):
        raise ValueError("invalid issue scope")
    if hours and not re.fullmatch(r"[1-9]|1[0-9]|2[0-4]", hours):
        raise ValueError("invalid time limit")
    if review_specialist and review_specialist not in REVIEW_SPECIALISTS:
        raise ValueError("unsupported PR Review Toolkit specialist")
    if publication != "local" and (review_specialist or native_sandbox or native_metrics):
        raise ValueError("native capability pilots require local publication mode")
    before = inventory(root)
    if any("error" in row for row in before):
        raise ValueError("worktree inventory incomplete; inspect appdev recover")
    save(run / "before.json", {"worktrees": before})
    config = {"root": str(root), "publication": publication,
              "routing_policy": POLICY, "invocation_evidence": 1,
              "refuse_ai_attribution": not target_wants_attribution(root),
              "allow_opus": allow_opus, "issues": [int(n) for n in issues.split(",") if n],
              "unattended": unattended, "deadline": time.time() + int(hours) * 3600 if hours else None,
              "native_pilots": {"review_specialist": review_specialist,
                                "sandbox": native_sandbox, "metrics": native_metrics}}
    runtime = verify_runtime(run)
    if runtime is not None:
        if (launcher.resolve() != (run / "runtime/bin/appdev").resolve()
                or Path(__file__).resolve() != (run / "runtime/bin/appdev_guard.py").resolve()):
            raise ValueError("run configuration must use its pinned runtime")
        config["runtime_protocol"] = RUNTIME_PROTOCOL
        config["checkpoint_protocol"] = 2
    save(run / "config.json", config)
    command = shlex.join([sys.executable, "-B", str(Path(__file__).resolve()), "hook", str(run), str(launcher)])
    hooks = {event: [{"hooks": [{"type": "command", "command": command, "timeout": 15}]}]
             for event in ("SessionStart", "PreToolUse", "Stop")}
    settings = {"hooks": hooks, "disableWorkflows": True, "env": {
        "CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1",
        "CLAUDE_CODE_DISABLE_WORKFLOWS": "1",
        "CLAUDE_CODE_DISABLE_AGENT_VIEW": "1",
        # Full suites and a wait for the shared test lock outlast Claude Code's
        # default and 10-minute maximum for one foreground shell call.
        "BASH_DEFAULT_TIMEOUT_MS": "600000",
        "BASH_MAX_TIMEOUT_MS": "3600000",
        "CLAUDE_CODE_SUBAGENT_MODEL": "haiku",
        "CLAUDE_CODE_SUBAGENT_MODEL_FORCE": "0",
    }}
    if not target_sets_attribution(root):
        # Runs do not load user settings, so without this Claude Code adds its
        # own co-author trailer and footer to the target's commits and PRs.
        settings["attribution"] = {"commit": "", "pr": ""}
    if scratch:
        # "//path" is an absolute filesystem path in permission rules.
        settings["permissions"] = {"allow": [f"{tool}(/{scratch}/**)" for tool in ("Read", "Write", "Edit")]}
    if native_sandbox:
        # Request the upstream Bash sandbox without auto-approving commands.
        # The only write path added is this run's own scratch directory, which
        # lies outside the checkout. Managed policy still takes priority.
        settings["sandbox"] = {
            "enabled": True, "failIfUnavailable": True,
            "allowUnsandboxedCommands": False, "autoAllowBashIfSandboxed": False,
            "network": {"allowedDomains": ["github.com", "api.github.com"]},
        }
        if scratch:
            settings["sandbox"]["filesystem"] = {"allowWrite": [scratch]}
    if native_metrics:
        # Native exporter, not a custom collector or a billing/quota API.
        settings["env"].update(NATIVE_METRICS_ENV)
    save(run / "settings.json", settings)


def deny(reason):
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason}}


SHELLS = {"sh", "bash", "dash", "zsh", "ksh"}
SHELL_PREFIXES = {"env", "timeout", "command", "exec", "nice", "time", "stdbuf"}
PUNCTUATION = ";&|<>()`\n"
MAX_SHELL_DEPTH = 4


# Wrapper options whose argument is a separate token.
PREFIX_OPTION_ARGS = {"-u", "--unset", "-C", "--chdir", "-s", "--signal", "-k", "--kill-after",
                      "-a", "-n", "--adjustment", "-i", "-o", "-e"}


def shell_payload(tokens):
    """Return the -c script of a (possibly prefixed) shell invocation, else None."""
    shell = next((i for i, token in enumerate(tokens) if Path(token).name in SHELLS), None)
    if shell is None:
        return None
    # Only simple wrappers and their options/assignments/durations may precede.
    previous = ""
    for token in tokens[:shell]:
        if not (previous in PREFIX_OPTION_ARGS or Path(token).name in SHELL_PREFIXES or token.startswith("-")
                or re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*|[0-9.]+[smhd]?", token)):
            return None
        previous = token
    script, rest = False, iter(tokens[shell + 1:])
    for token in rest:
        if token == "--":
            token = next(rest, None)
        elif token in ("--rcfile", "--init-file"):
            next(rest, None)
            continue
        elif token.startswith("--"):
            continue
        elif len(token) > 1 and token[0] in "-+":
            script = script or (token[0] == "-" and "c" in token[1:])
            if token[-1] in "oO":
                next(rest, None)  # -o NAME, -eo NAME, +O NAME
            continue
        if script:
            return token or ""
        return None
    # "-c" without a script cannot be classified.
    return "" if script else None


HEREDOC = re.compile(r"""<<(-?)[ \t]*(?:'([^'\n]+)'|"([^"\\$`\n]+)"|\\([^\s;&|<>()'"\\`]+)|((?:[^\s;&|<>()'"\\`$]|\$(?![{(\[]))+))(?=[\s;&|<>()`]|$)""")
# Inside "...", a ' in the word of ${name:-word} and its relatives is literal.
DEFAULT_WORD = re.compile(r"\$\{!?[A-Za-z0-9_@*]+(?:\[[^]\n]*\])?:?[-=+?]")
# A body is only data when its reader cannot run it: shells, eval/source and
# remote shells execute it, and a pipe may feed it to one of those.
HEREDOC_EXECUTORS = re.compile(r"(?:^|[\s;&|(<>])(?:\S*/)?(?:sh|bash|dash|zsh|ksh|eval|source|\.|ssh|xargs|exec)(?=[\s;&|()<>]|$)|\|")


def _bodies(command, start, heredocs):
    """Return the offset after the last heredoc body, or None when unterminated."""
    for delimiter, dash, _ in heredocs:
        while True:
            if start >= len(command):
                return None
            end = command.find("\n", start)
            end = len(command) if end < 0 else end
            line, start = command[start:end], end + 1
            if (line.lstrip("\t") if dash else line) == delimiter:
                break
    return min(start, len(command))


def shell_text(command):
    """The command as the shell reads it: line continuations joined, comments
    removed, and the bodies of quoted heredocs (<<'EOF') dropped, which are
    literal text for programs like python3, cat or git commit -F -. Bodies that
    cannot be proven to be such data are copied as written and classified as
    shell. Quoting is tracked across lines and into $(...) and backticks."""
    out, stack, pending = [], [None], []  # stack: None, ', ", $', (, a (arithmetic), {, d ({ in "), `
    i, n, line_start, word_start = 0, len(command), 0, True
    while i < n:
        c, context = command[i], stack[-1]
        if context == "'":
            if c == "'":
                stack.pop()
            out.append(c)
            i += 1
            continue
        if c == "\\":
            if command.startswith("\n", i + 1):
                i += 2
                continue
            out.append(command[i:i + 2])
            i, word_start = i + 2, False
            continue
        if context == "$'":
            if c == "'":
                stack.pop()
            out.append(c)
            i += 1
            continue
        if command.startswith("$((", i) or (context != '"' and command.startswith("((", i)):
            size = 3 if c == "$" else 2
            stack.extend("aa")
            out.append(command[i:i + size])
            i, word_start = i + size, False
            continue
        if command.startswith("$(", i):
            stack.append("(")
            out.append("$(")
            i, word_start = i + 2, False
            continue
        if command.startswith("${", i):
            literal = context in ('"', "d") and DEFAULT_WORD.match(command, i)
            stack.append("d" if literal else "{")
            out.append("${")
            i, word_start = i + 2, False
            continue
        if c == "`":
            if "`" in stack:  # a backtick closes whatever was left open inside it
                while stack.pop() != "`":
                    pass
            else:
                stack.append("`")
            out.append(c)
            i, word_start = i + 1, False
            continue
        if context == '"':
            if c == '"':
                stack.pop()
            out.append(c)
            i, word_start = i + 1, False
            continue
        # Only after blanks or ; is # surely a comment: after ) < > ( | & it can
        # be literal, and keeping a real comment merely fails closed.
        if (c == "#" and word_start and context in (None, "(", "`") and "=~" not in "".join(out[line_start:])
                and not re.search(r"\w\[[^]\n]*$", "".join(out[line_start:]))  # array subscript
                and not (re.search(r"\w\[", command[:i]) and re.search(r"\]\+?=", command[i:].split("\n", 1)[0]))):
            while i < n and command[i] != "\n" and not ("`" in stack and command[i] == "`"):
                i += 1
            continue
        if command.startswith("$'", i) and context != "d":
            stack.append("$'")
            out.append("$'")
            i, word_start = i + 2, False
            continue
        if c == '"' or (c == "'" and context != "d"):
            stack.append(c)
        elif c == "(" and context not in ("{", "d"):
            stack.append("a" if context == "a" else "(")
        elif (c == ")" and context in ("(", "a")) or (c == "}" and context in ("{", "d")):
            stack.pop()
        elif command.startswith("<<<", i):
            out.append("<<<")
            i, word_start = i + 3, False
            continue
        elif command.startswith("<<", i) and context in (None, "(", "`"):
            match = HEREDOC.match(command, i)
            if not match:
                raise ValueError("unclassifiable heredoc delimiter")
            delimiter = match.group(2) or match.group(3) or match.group(4)
            pending.append((delimiter or match.group(5), match.group(1) == "-",
                            (len(out), delimiter is not None)))
            out.append(match.group(0))
            i, word_start = match.end(), False
            continue
        out.append(c)
        i, word_start = i + 1, c in " \t\n;"
        if c == "\n":
            if pending:
                end = _bodies(command, i, pending)
                if end is None:
                    out.append(command[i:])  # unterminated: keep it so it fails closed
                    break
                data = (all(quoted for _, _, (_, quoted) in pending)
                        and not HEREDOC_EXECUTORS.search("".join(out[line_start:])))
                if data:
                    # Replace the operator too, so a second pass finds no body to drop.
                    for _, _, (index, _) in pending:
                        out[index] = "< heredoc"
                else:
                    out.append(command[i:end])
                i, pending = end, []
            line_start = len(out)
    return "".join(out)


def shell_segments(command, depth=0):
    """Split a command into argv segments, including nested shell -c scripts
    and command substitutions. Raises ValueError when it cannot classify."""
    if depth > MAX_SHELL_DEPTH:
        raise ValueError("nested shell depth exceeded")
    command = shell_text(command)
    parts = []
    for part in _segments(command):
        parts.extend(expand_argv(part, depth))
    for inner in substitutions(command):
        parts.extend(shell_segments(inner, depth + 1))
    return parts


def expand_argv(argv, depth=0):
    """One argv segment followed by the segments of its shell -c script, if any."""
    payload = shell_payload(argv)
    if payload is None:
        return [argv]
    if not payload.strip():
        raise ValueError("unclassifiable shell -c invocation")
    return [argv, *shell_segments(payload, depth + 1)]


def substitutions(command):
    """Executable $(...) and backtick bodies, including inside double quotes
    but not single quotes (where the shell treats them as literal text)."""
    found, i, n, quote = [], 0, len(command), None
    while i < n:
        c = command[i]
        if quote == "'":
            quote = None if c == "'" else quote
            i += 1
        elif c == "\\":
            i += 2
        elif c == "'" and quote is None:
            quote, i = "'", i + 1
        elif c == '"':
            quote, i = (None if quote == '"' else '"'), i + 1
        elif c == "`":
            j = i + 1
            while j < n and command[j] != "`":
                j += 2 if command[j] == "\\" else 1
            found.append(command[i + 1:j])
            i = j + 1
        elif command.startswith("$(", i):
            depth, j = 1, i + 2
            while j < n and depth:
                if command[j] == "\\":
                    j += 2
                    continue
                depth += {"(": 1, ")": -1}.get(command[j], 0)
                j += 1
            found.append(command[i + 2:j - 1] if depth == 0 else command[i + 2:])
            i = j
        else:
            i += 1
    return found


def _segments(command):
    lexer = shlex.shlex(command, posix=True, punctuation_chars=PUNCTUATION)
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    lexer.commenters = ""
    parts, part = [], []
    for token in lexer:
        if token and all(c in PUNCTUATION for c in token):
            if part:
                parts.append(part)
                part = []
            # shlex groups adjacent punctuation, including "&\n" and ")&".
            # Preserve ordinary conjunctions, pipes and file-descriptor redirections.
            if "&" in re.sub(r"&&|\|&|&>>?|[<>]&", "", token):
                raise ValueError("shell background jobs are disabled")
        else:
            part.append(token)
    if part:
        parts.append(part)
    return parts


def names(tokens):
    return [Path(x).name for x in tokens]


def lookup_only(tokens):
    return len(tokens) > 1 and tokens[0] == "command" and tokens[1] in ("-v", "-V")


def package_command(tokens):
    """Installing or inspecting a package that happens to be named like a runner."""
    n = names(tokens)
    if n[:2] in (["uv", "add"], ["uv", "remove"]):
        return True
    pip = next((i for i, x in enumerate(n) if x in ("pip", "pip3")), None)
    if pip is None or not (pip == 0 or (n[0] == "uv" and pip == 1)
                           or (n[0].startswith("python") and n[pip - 1] == "-m")):
        return False
    verb = next((x for x in n[pip + 1:] if not x.startswith("-")), "")
    return verb in ("install", "uninstall", "show", "download")


def recognized_test(tokens):
    n = names(tokens)
    if not n or lookup_only(tokens) or package_command(tokens):
        return False
    if n[0] in {"grep", "rg", "cat", "sed", "head", "tail", "echo", "printf", "git", "pgrep",
                "ls", "wc", "stat", "du", "file", "which", "type"}:
        return False
    if any(x in {"pytest", "py.test", "unittest", "tox", "nox", "ctest", "jest", "vitest", "rspec"} for x in n):
        return True
    return any(x in {"npm", "pnpm", "yarn", "bun", "make", "go", "cargo", "dotnet", "mvn", "gradle", "gradlew", "bazel", "playwright"} for x in n) and any(x == "test" or x.startswith("test:") for x in n)


def operands(tokens, value_options):
    """Non-option arguments, skipping the values of the given options."""
    rest = iter(tokens)
    for token in rest:
        if token in value_options:
            next(rest, None)
        elif not token.startswith("-"):
            yield token


def git_push(tokens):
    for i, name in enumerate(names(tokens)):
        if name != "git":
            continue
        words = list(operands(tokens[i + 1:], {"-C", "-c", "--git-dir", "--work-tree", "--namespace",
                                               "--config-env", "--attr-source", "--super-prefix"}))
        if words and ("$" in words[0] or "`" in words[0]) and "push" in words:
            return True  # an expansion may vanish, leaving a later word as the subcommand
        if words and (words[0] in ("push", "send-pack") or (words[0] in ("subtree", "lfs", "annex", "subrepo", "flow") and "push" in words[1:])):
            return True
    return False


def remote_write(tokens):
    if lookup_only(tokens):
        return False
    n = names(tokens)
    if git_push(tokens):
        return True
    if "gh" in n:
        words = list(operands(tokens[n.index("gh") + 1:], {"-R", "--repo", "-H", "--header", "-q", "--jq", "-t", "--template"}))
        nouns = {"issue", "pr", "run", "repo", "release", "workflow", "label", "project", "gist", "cache",
                 "ruleset", "secret", "variable"}
        if words[:1] in (["search"], ["status"]) or (words[:1] and words[0] in nouns
                                                      and words[1:2] in (["list"], ["view"], ["status"], ["checks"], ["diff"])):
            return False
        if words[:2] in (["secret", "set"], ["variable", "set"], ["label", "clone"]):
            return True
        # Flags such as -X POST may come before api; "--label api" is not that command.
        if "api" in n and not (words[:1] and words[0] in nouns):
            # Permit ordinary GET requests; GraphQL and requests with bodies are
            # intentionally excluded in local mode, even if they might be reads.
            return "graphql" in n or any(x in {"-f", "-F", "--field", "--raw-field", "--input", "-X", "--method"} or x.startswith(("--field=", "--raw-field=", "--input=", "--method=", "-X", "-f", "-F")) for x in tokens)
        return any(x in {"create", "edit", "merge", "close", "reopen", "ready", "review", "comment", "delete", "archive", "add", "remove", "item-add", "item-edit", "item-delete", "item-archive", "field-create", "field-delete", "dispatch", "rerun", "cancel", "enable", "disable", "upload", "sync", "update"} for x in n[1:])
    return False


def ci_watch(tokens):
    n = names(tokens)
    return "gh" in n and (("run" in n and "watch" in n) or ("checks" in n and "--watch" in tokens))


# Exact argv only: other tmux commands and options (including -F formats) can
# run programs. A quoted or escaped ; separates tmux commands but reaches us as
# a segment boundary, so its presence voids the exemption.
SESSION_LISTINGS = {"tmux": (["ls"], ["list-sessions"]), "screen": (["-ls"], ["-list"])}
LITERAL_SEMICOLON = re.compile(r"""\\;|(['"]);\1""")


def session_listing(tokens):
    """`tmux ls` or `screen -ls`, optionally followed by a stderr redirection."""
    rest = tokens[1:-1] if tokens[-1:] == ["2"] else tokens[1:]
    return bool(tokens) and rest in SESSION_LISTINGS.get(Path(tokens[0]).name, ())


def detached_command(tokens):
    if lookup_only(tokens):
        return False
    n = names(tokens)
    # Recognize the direct command and common prefixes; not a shell sandbox.
    if n and n[0] in {"env", "timeout", "command", "exec"}:
        return any(x in {"claude", "nohup", "setsid", "tmux", "screen"} for x in n[1:])
    return bool(n and n[0] in {"claude", "nohup", "setsid", "tmux", "screen"})


# `cd DIR && LAUNCHER test -- ...`: DIR must be one plain path token (no quotes,
# expansions or shell syntax), so the prefix can only change the directory.
CD_PREFIX = re.compile(r"[ \t]*cd[ \t]+[A-Za-z0-9_./~+:@%,=-]+[ \t]*&&[ \t]*")


DRAIN_CONTROLS = {"ack", "checkpoint", "stop", "drain"}
LAUNCHER_VARIABLES = {"$APPDEV_LAUNCHER", "${APPDEV_LAUNCHER}", '"$APPDEV_LAUNCHER"', '"${APPDEV_LAUNCHER}"'}


def drain_control(tokens, launcher):
    """Any launcher word followed by a drain control, wherever it appears."""
    n = names(tokens)
    return any((is_launcher(tokens[i], launcher) or n[i] == "appdev" or tokens[i] in LAUNCHER_VARIABLES)
               and tokens[i + 1] in DRAIN_CONTROLS for i in range(len(tokens) - 1))


def is_launcher(word, launcher):
    """The run's launcher, by its path or an absolute path the kernel resolves to the same file."""
    if word == str(launcher):
        return True
    # Seen live: a worker reached it as <worktree>/../../../../.git/appdev/...;
    # realpath resolves symlinks before "..", as executing the path would.
    return word.startswith("/") and os.path.realpath(word) == os.path.realpath(str(launcher))


def wrapper_payload(tokens, launcher):
    """The command of `LAUNCHER test [--tail N] -- COMMAND...`, else None."""
    if len(tokens) < 2 or tokens[1] != "test" or not is_launcher(tokens[0], launcher):
        return None
    rest = tokens[2:]
    if rest[:1] == ["--tail"] and len(rest) > 1 and re.fullmatch(r"[1-9][0-9]{0,2}", rest[1]):
        rest = rest[2:]
    return rest[1:] if rest[:1] == ["--"] and len(rest) > 1 else None


def pretool(data, run, launcher):
    tool = data.get("tool_name")
    args = data.get("tool_input")
    if not isinstance(tool, str) or not isinstance(args, dict):
        return deny("Malformed tool event; no admission")
    drain = (run / "drain.request").exists()
    config = load(run / "config.json")
    local = config.get("publication") != "publish"
    if tool in UNSUPPORTED or args.get("run_in_background"):
        return deny("Use foreground tools only; background task paths are disabled for safe draining")
    if drain and tool in SPAWN:
        return deny("Drain requested: no new worker dispatch; checkpoint work and pending CI")
    if tool in SPAWN and config.get("routing_policy") == POLICY:
        # Only newly configured runs opt in; updating the launcher while an
        # older Brain is working must not change its dispatch contract.
        reason = admission_error(args, config.get("allow_opus") is True)
        if reason:
            return deny(reason)
        # No allow decision or rewritten input: normal permissions still apply.
    pilots = config.get("native_pilots", {})
    if tool in SPAWN:
        role = args.get("subagent_type")
        if isinstance(role, str) and role.startswith(TOOLKIT_PREFIX):
            selected = pilots.get("review_specialist") if isinstance(pilots, dict) else None
            if (not local or not selected or role != TOOLKIT_PREFIX + selected
                    or not str(args.get("description", "")).startswith("review:")
                    or args.get("model") != "sonnet"):
                return deny("PR Review Toolkit: only the explicitly selected local pilot specialist is admitted, with review: and model=sonnet")
    if tool == "Bash" and pilots.get("sandbox") and args.get("dangerouslyDisableSandbox"):
        return deny("Native sandbox pilot: no unsandboxed retry")
    if local and tool.startswith("mcp__"):
        return deny("Local-only run: use native read-only Git/GitHub CLI operations, not MCP tools")
    if tool != "Bash":
        return {}
    command = args.get("command")
    if not isinstance(command, str):
        return deny("Missing Bash command")
    try:
        parts = shell_segments(command)
    except ValueError:
        return deny("Use a simple, parseable foreground command, without shell background jobs")
    # The supported wrapper invocation is deliberately a single argv command,
    # optionally preceded by `cd PLAIN_PATH &&` to enter the intended worktree.
    # Comments, continuations and data heredocs are resolved as the shell would.
    # Claude Code names the subagent in its hook events; the Brain has none.
    # Seen live: a worker acknowledged a drain before the Brain had seen it.
    # Checked before the test-wrapper exemption, in every nested segment.
    if data.get("agent_id") and any(drain_control(part, launcher) for part in parts):
        return deny("Only the Brain acknowledges a drain or records checkpoints; finish your task and report to the Brain")
    if config.get("refuse_ai_attribution"):
        # Turning off Claude Code's own trailer does not stop a model from
        # typing one. Seen live: a worker added it to its git commit -m, and a
        # later ship published that commit.
        # The whole command is searched, so heredoc bodies are covered.
        if any(writes_message(p) for p in parts) and AI_ATTRIBUTION.search(command):
            return deny("Remove the attribution line and run the command again: " + ATTRIBUTION_REFUSED)
        commits = pushed_attribution(parts, data.get("cwd"))
        if commits:
            return deny(f"Unpublished commit(s) {', '.join(commits[:10])} carry it: " + ATTRIBUTION_REFUSED
                        + "Reword those unpublished commits without the line, rerun the required checks and review "
                          "on the new head, then push.")
    plain = shell_text(command)
    entry = CD_PREFIX.match(plain)
    wrapper = plain[entry.end():] if entry else plain
    top = _segments(wrapper)
    inner = wrapper_payload(top[0], launcher) if len(top) == 1 else None
    wrapped = (inner is not None
               and not any(c in wrapper for c in ";&|<>\n`$") )
    if wrapped:
        # The local test lock is not a way to bypass foreground/drain controls.
        # Nested shell scripts in the payload get the same classification.
        try:
            payload = expand_argv(inner)
        except ValueError:
            return deny("Use a simple, parseable test command")
        if any(remote_write(p) for p in payload):
            return deny("The test wrapper cannot perform GitHub writes")
        if any(ci_watch(p) for p in payload):
            return deny("The test wrapper is for local tests, not CI watches; use an allowed CI snapshot")
        if any(detached_command(p) for p in payload):
            return deny("Do not launch separate sessions or detached jobs through the test wrapper")
        return {}
    for part in parts:
        n = names(part)
        if ci_watch(part) and (drain or len(part) < 3 or n[0] != "timeout" or part[1] not in {"30s", "60s", "30", "60"} or n[2] != "gh"):
            return deny("Use a CI status snapshot; before drain, a foreground timeout 60s gh ... watch is permitted. During drain record pending CI instead of waiting.")
        if detached_command(part) and not (session_listing(part) and not LITERAL_SEMICOLON.search(command)):
            return deny("Do not launch separate sessions or detached jobs")
        if len(part) > 1 and part[1] == "test" and is_launcher(part[0], launcher):
            return deny("The test wrapper must be the whole command, optionally after one `cd PLAIN_PATH &&`: "
                        "no pipes, redirections, variables, other commands or file edits around it. "
                        "Use test --tail N -- COMMAND to shorten output. "
                        "Run those as separate calls.")
        if recognized_test(part):
            return deny(f"Run tests via {shlex.quote(str(launcher))} test -- <command> in the intended worktree")
        if local and remote_write(part):
            if "graphql" in n:
                return deny("Local-only run: GraphQL is blocked even for reads. Use gh issue view, gh pr view or a plain gh api GET.")
            return deny("Local-only run: retain changes locally; do not publish or mutate GitHub")
    return {}



@contextmanager
def transition_lock(run, timeout=5):
    """Bound hook/control admission without holding a lock across Git inspection."""
    deadline = time.monotonic() + timeout
    with (run.parent / "control.lock").open("a") as lock:
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise TimeoutError("appdev control transition busy; retry after inspecting status") from None
                time.sleep(0.05)
        yield


def require_active_run(run):
    if (run.parent / "current").read_text().strip() != run.name:
        raise ValueError("checkpoint belongs to a superseded run")
    if (run / "exit-code").exists() or (run / "startup.pending").exists():
        raise ValueError("checkpoint admission is closed")
    with (run.parent / "run.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        raise ValueError("no active launcher")


def drain_generation(run):
    try:
        return (run / "drain.request").stat().st_mtime_ns
    except FileNotFoundError:
        return None


def checkpoint_transaction(run, reason, note):
    """Inspect worktrees outside the control lock, then validate admission."""
    if reason not in {"finished", "blocked", "drained"} or not note.strip() or len(note) > 12000:
        raise ValueError("checkpoint requires finished|blocked|drained and a concise note")
    config = load(run / "config.json")
    if config.get("checkpoint_protocol") != 2 or verify_runtime(run) is None:
        raise ValueError("checkpoint protocol 2 requires its pinned runtime")
    if os.environ.get("APPDEV_DRAIN_FILE") != str(run / "drain.request"):
        raise ValueError("checkpoint requires the active Brain session")
    pending = run / "checkpoint.pending"
    token = os.urandom(16).hex()
    with transition_lock(run):
        require_active_run(run)
        drain = drain_generation(run)
        if (drain is not None) != (reason == "drained"):
            raise ValueError("checkpoint reason must reflect current drain state")
        if drain is not None and not load(run / "drain.ack"):
            raise ValueError("acknowledge drain before checkpoint")
        (run / "stop.json").unlink(missing_ok=True)
        (run / "checkpoint.stale").touch()
        save(pending, {"token": token})
    # Any intervening PreToolUse invalidates the pending token. Stop can
    # register drain while Git is slow. Failure leaves stale evidence intact.
    rows = inventory(Path(config["root"]))
    if any("error" in row for row in rows):
        raise ValueError("Cannot checkpoint incomplete worktree inventory")
    with transition_lock(run):
        require_active_run(run)
        if load(pending).get("token") != token or drain_generation(run) != drain:
            raise ValueError("checkpoint invalidated by intervening activity or drain; retry")
        verify_runtime(run)
        save(run / "checkpoint.json", {"time": time.time(), "reason": reason, "note": note, "worktrees": rows})
        pending.unlink()
        (run / "checkpoint.stale").unlink(missing_ok=True)


def hook(run, launcher, data):
    event = data.get("hook_event_name")
    # Match the launcher's stop/start serialization. Admission before the
    # marker is considered already admitted work, even if actual launch is later.
    with transition_lock(run):
        deadline = load(run / "config.json").get("deadline")
        if (isinstance(deadline, (int, float)) and time.time() >= deadline
                and not (run / "drain.request").exists() and not (run / "exit-code").exists()):
            # Same marker as an operator stop: finish admitted work, start nothing new.
            (run / "drain.request").touch()
        drain = (run / "drain.request").exists()
        if drain and not (run / "drain.observed").exists():
            save(run / "drain.observed", {"time": time.time(), "event": event})
        if event == "SessionStart":
            save(run / "guard.ready", {"time": time.time()})
            return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": f"Appdev guard active. Use {shlex.quote(str(launcher))} test -- COMMAND for all local tests; use appdev ack on drain and appdev checkpoint REASON NOTE before stopping. Never bypass these controls."}}
        if event == "PreToolUse":
            if (run / "exit-code").exists():
                return deny("Controller has exited; tool admission is closed")
            (run / "checkpoint.pending").unlink(missing_ok=True)
            (run / "stop.json").unlink(missing_ok=True)
            if (run / "checkpoint.json").exists():
                (run / "checkpoint.stale").touch()
            result = pretool(data, run, launcher)
            if drain and not result and not (run / "drain.ack").exists():
                result = {"hookSpecificOutput": {"hookEventName": event, "additionalContext": "Drain requested. Freeze claims, run appdev ack, finish/checkpoint already admitted work; no new agents."}}
            return result
        if event == "Stop":
            background = data.get("background_tasks")
            crons = data.get("session_crons")
            checkpoint = load(run / "checkpoint.json")
            ack = load(run / "drain.ack")
            if not isinstance(background, list) or background or (crons is not None and crons != []):
                reason = "Background task registry is unavailable or not empty. Collect existing results and checkpoint; do not start more work."
            elif drain and (not ack or checkpoint.get("reason") != "drained" or checkpoint.get("time", 0) < (run / "drain.request").stat().st_mtime):
                reason = "Drain requires appdev ack and appdev checkpoint drained NOTE after finishing or recording all pending work."
            elif ((run / "checkpoint.stale").exists() or (run / "checkpoint.pending").exists()
                  or checkpoint.get("reason") not in {"finished", "blocked", "drained"}):
                reason = "Before stopping, finish the eligible backlog or record blockers and run appdev checkpoint finished|blocked NOTE."
            else:
                save(run / "stop.json", {"time": time.time(), "no_background": True})
                return {}
            save(run / "stop.json", {"time": time.time(), "no_background": False, "reason": reason})
            return {"decision": "block", "reason": reason}
        return {}


def finalize(run, root, rc, monitor_rc):
    reasons = []
    try:
        verify_runtime(run)
    except (OSError, ValueError):
        reasons.append("runtime snapshot missing, incompatible, or changed")
    try:
        with (run.parent / "test.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        reasons.append("local test admission lock still held or unavailable")
    try:
        after = inventory(root)
        save(run / "after.json", {"worktrees": after})
        if any("error" in x for x in after):
            reasons.append("worktree inventory incomplete")
    except (OSError, ValueError, subprocess.SubprocessError):
        after = None
        reasons.append("worktree inventory failed")
    cp = load(run / "checkpoint.json")
    stop = load(run / "stop.json")
    progress = load(run / "progress.json")
    if rc or monitor_rc:
        reasons.append("CLI or monitor failed")
    if not (run / "guard.ready").is_file():
        reasons.append("session guard startup not observed")
    if (not cp or not cp.get("note") or cp.get("worktrees") != after
            or (run / "checkpoint.stale").exists() or (run / "checkpoint.pending").exists()):
        reasons.append("missing or stale worktree checkpoint")
    if stop.get("no_background") is not True or stop.get("time", 0) < cp.get("time", 0):
        reasons.append("no final empty-task Stop evidence")
    tasks = progress.get("tasks")
    if not isinstance(tasks, dict) or any(t.get("status") not in TERMINAL for t in tasks.values()) or progress.get("unparsed", 0):
        reasons.append("task telemetry missing, incomplete, or non-terminal")
    # Only new runs require this protocol; older sessions lack the evidence.
    # Do not use the advisory AgentRegistry state as a finalization authority.
    if load(run / "config.json").get("invocation_evidence") == 1:
        evidence = progress.get("invocation_evidence")
        if not isinstance(evidence, dict) or evidence.get("version") != 1:
            reasons.append("foreground invocation evidence missing or unsupported")
        else:
            observed, returned, unresolved = (evidence.get(k) for k in ("observed", "returned", "unresolved"))
            if (any(type(n) is not int or n < 0 for n in (observed, returned, unresolved))
                    or observed != returned + unresolved or evidence.get("ambiguous") is not False):
                reasons.append("foreground invocation evidence incomplete or ambiguous")
            elif unresolved:
                reasons.append(f"{unresolved} foreground invocation(s) missing a matched tool result")
    if progress.get("interrupted"):
        reasons.append("interrupted task events observed; reconcile tests/workers")
    if progress.get("result") != "success":
        reasons.append("missing or non-successful CLI result event")
    end_reason = None
    if progress.get("usage_limit"):
        end_reason = "usage limit"
        reasons.append("session stopped at the Claude usage limit, not a task failure: "
                       + printable_text(progress.get("api_error_text"), 160).replace("\n", " "))
    elif progress.get("api_error"):
        end_reason = "transient API error" if progress.get("api_transient") else "API error"
        reasons.append("session ended on an API error (" + ("transient network or provider failure, not a task failure"
                       if progress.get("api_transient") else "not recognised as transient; read final-report.md") + ")")
    if progress.get("api_error"):
        if cp.get("reason"):
            reasons.append(f"the last checkpoint recorded '{cp['reason']}', but the session went on to fail: "
                           "treat that checkpoint as stale")
        reasons.append("next: inspect appdev recover, confirm old writers are gone, then use start --recover")
    if (run / "drain.request").exists():
        if not (run / "drain.ack").is_file() or cp.get("reason") != "drained" or cp.get("time", 0) < (run / "drain.request").stat().st_mtime:
            reasons.append("drain not acknowledged/checkpointed")
    elif cp.get("reason") not in {"finished", "blocked"}:
        reasons.append("missing terminal reason")
    outcome = "RECOVERY_REQUIRED" if reasons else "CHECKPOINT_RECORDED"
    save(run / "outcome.json", {"outcome": outcome, "reasons": reasons, "checkpoint_reason": cp.get("reason"),
                                 "end_reason": end_reason, "time": time.time()})
    print(outcome + (": " + "; ".join(reasons) if reasons else " (local evidence only; not verified merges)"))
    return 3 if reasons else 0


def main():
    if len(sys.argv) < 3:
        sys.exit("usage: appdev_guard.py ACTION PATH [ARGS]")
    action, *argv = sys.argv[1:]
    os.umask(0o077)
    if action == "inventory":
        rows = inventory(Path(argv[0]))
        describe(rows)
        reasons = dict(worktree_locks(Path(argv[0])))
        for row in rows:
            row["reason"] = reasons.get(row["path"])
        print(explain_inventory(rows))
        return 0
    run = Path(argv[0])
    if action == "overview":
        print(overview(run, argv[1], argv[2], github=argv[3:] == ["--github"]))
    elif action in {"snapshot", "runtime-verify"}:
        try:
            if action == "snapshot":
                snapshot_runtime(run, Path(argv[1]))
            elif verify_runtime(run) is None:
                raise ValueError("run has no pinned runtime")
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            print("appdev runtime: " + str(exc), file=sys.stderr)
            return 2
    elif action == "handoff":
        handoff(run, Path(argv[1]))
    elif action == "configure":
        if len(argv) == 4:
            configure(run, Path(argv[1]), Path(argv[2]), argv[3])
        elif len(argv) in (11, 12) and all(argv[i] in {"0", "1"} for i in (5, 6, 7, 9)):
            configure(run, Path(argv[1]), Path(argv[2]), argv[3], argv[4], argv[5] == "1", argv[6] == "1",
                      argv[7] == "1", argv[8], argv[9] == "1", *argv[10:])
        else:
            sys.exit("invalid run configuration")
    elif action == "hook":
        try:
            data = json.load(sys.stdin)
            if not isinstance(data, dict):
                raise ValueError("invalid hook input")
            print(json.dumps(hook(run, Path(argv[1]), data)))
        except (ValueError, OSError) as exc:
            print("appdev guard failed; do not proceed: " + str(exc), file=sys.stderr)
            return 2
    elif action == "ack":
        if not (run / "drain.request").is_file():
            sys.exit("No drain request to acknowledge")
        save(run / "drain.ack", {"time": time.time()})
        print("DRAIN_ACKNOWLEDGED (Brain recorded acknowledgement)")
    elif action == "checkpoint-v2":
        try:
            checkpoint_transaction(run, *argv[1:])
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            print("appdev checkpoint: " + str(exc), file=sys.stderr)
            return 2
        print("Checkpoint recorded; no files committed or reset")
    elif action == "checkpoint":
        # Old launchers hold the transition lock during this action. Never
        # silently switch their invocation to the two-phase protocol.
        if load(run / "config.json").get("checkpoint_protocol", 1) != 1:
            sys.exit("Use the pinned launcher for this run's checkpoint protocol")
        reason, note = argv[1:]
        if reason not in {"finished", "blocked", "drained"} or not note.strip() or len(note) > 12000:
            sys.exit("checkpoint requires finished|blocked|drained and a concise note")
        rows = inventory(Path(load(run / "config.json")["root"]))
        if any("error" in row for row in rows):
            sys.exit("Cannot checkpoint incomplete worktree inventory")
        save(run / "checkpoint.json", {"time": time.time(), "reason": reason, "note": note, "worktrees": rows})
        (run / "checkpoint.stale").unlink(missing_ok=True)
        print("Checkpoint recorded; no files committed or reset")
    elif action == "finalize":
        return finalize(run, Path(argv[1]), int(argv[2]), int(argv[3]))
    elif action == "status":
        config = load(run / "config.json")
        try:
            runtime = verify_runtime(run)
            if runtime is None:
                print("Runtime snapshot: legacy (shared installation)")
            else:
                print(f"Runtime snapshot: protocol {runtime['protocol']}; verified identity {runtime['identity'][:16]}")
                if runtime.get("source_head"):
                    print("Installation HEAD at capture (working bytes may differ): " + runtime["source_head"][:12])
        except (OSError, ValueError):
            print("Runtime snapshot: missing, incompatible, or changed; inspect recovery")
        if config:
            print("Publication: " + config["publication"])
            pilots = config.get("native_pilots", {})
            if any(pilots.values()):
                print("Native pilot requests (not verified): review=" + (pilots.get("review_specialist") or "off")
                      + "; sandbox=" + ("on" if pilots.get("sandbox") else "off")
                      + "; metrics=" + ("on" if pilots.get("metrics") else "off"))
            print("Guard: " + ("startup observed" if (run / "guard.ready").exists() else "not observed"))
            print("Model routing policy: " + ("explicit-v1 (Haiku routine; Sonnet review/complex/escalation)"
                  if config.get("routing_policy") == POLICY else "legacy or unknown")
                  + ("; Opus critical enabled" if config.get("allow_opus") else ""))
            if config.get("issues"):
                print("Issue scope: " + ", ".join(f"#{n}" for n in config["issues"]))
            if config.get("unattended"):
                print("Unattended: no operator answers until the run ends")
            if isinstance(config.get("deadline"), (int, float)):
                print("Time limit: drains after " + time.strftime("%Y-%m-%d %H:%M", time.localtime(config["deadline"])))
        if (run / "drain.request").exists():
            print("Drain: " + ("ACKNOWLEDGED" if (run / "drain.ack").exists() else "OBSERVED_BY_HOOK" if (run / "drain.observed").exists() else "REQUESTED; not acknowledged"))
        result = load(run / "outcome.json")
        if result:
            print("Outcome: " + result["outcome"])
            for reason in result["reasons"]:
                print("  " + reason)
        elif (run / "exit-code").exists() or (run / "startup.error").exists():
            print("Outcome: UNVERIFIED (legacy or incomplete startup/finalization)")
        if (run / "startup.error").exists():
            print("Startup: " + (run / "startup.error").read_text().strip())
        elif (run / "startup.pending").exists():
            print("Startup: preparing worktree inventory; Claude not admitted")
        if (run / "checkpoint.json").exists():
            print("Checkpoint: " + str(run / "checkpoint.json"))
    else:
        sys.exit("unknown guard command")
    return 0


if __name__ == "__main__":
    sys.exit(main())
