#!/usr/bin/env python3
"""Best-effort local observation of Claude Code stream-json; never a quality gate."""
import datetime as dt
import hashlib
import json
import os
import re
from pathlib import Path
import sys
import threading
import time

from appdev_agents import AgentRegistry, lifecycle, sgr


INTERRUPTED = {"stopped", "killed", "cancelled", "canceled"}
TERMINAL = INTERRUPTED | {"completed", "failed"}
# Snapshot writes are throttled; evidence-bearing events flush immediately.
SNAPSHOT_INTERVAL = 1.0
URGENT_SUBTYPES = {"task_started", "task_updated", "task_notification", "init"}


# Network and provider failures that say nothing about the task itself.
TRANSIENT_API_ERROR = re.compile(r"EAI_AGAIN|ECONN(?:RESET|REFUSED|ABORTED)|ETIMEDOUT|ENETUNREACH|EHOSTUNREACH|ENOTFOUND|"
                                 r"(?:Connection|Request) (?:error|timed out)|fetch failed|socket hang up|[Oo]verloaded|"
                                 r"[Cc]an't reach|[Cc]ouldn't connect|Unable to connect|ERR_PROXY_TUNNEL|API Error: (?:5\d\d)\b")
# Seen live: "You've hit your weekly limit · resets 5am (Europe/Rome)", status 429.
USAGE_LIMIT = re.compile(r"\bhit your (?:[\w-]+ )?limit\b|\busage limit\b", re.I)


def clean(value, limit=240):
    if not isinstance(value, str):
        return ""
    return " ".join("".join(c if c.isprintable() else " " for c in value[:limit * 4]).split())[:limit]


def obj(value):
    return value if isinstance(value, dict) else {}


def blocks(value):
    return value if isinstance(value, list) else []


def timestamp():
    return dt.datetime.now().astimezone().strftime("%H:%M:%S")


def short_id(value):
    # Hash identifiers rather than displaying arbitrary provider-supplied text.
    if not isinstance(value, str) or not value:
        return "unknown"
    return hashlib.sha256(value.encode("utf-8", errors="replace")).hexdigest()[:8]


def color_enabled():
    mode = os.environ.get("APPDEV_COLOR", "auto") or "auto"
    if mode not in {"auto", "always", "never"}:
        raise ValueError("APPDEV_COLOR must be auto, always or never")
    if mode == "never" or "NO_COLOR" in os.environ or os.environ.get("TERM") == "dumb":
        return False
    return mode == "always" or sys.stdout.isatty()


def present(line, colored):
    # Also sanitize older stored activity lines before writing to a terminal.
    line = "".join(c if c.isprintable() else " " for c in line.rstrip("\r\n"))
    match = re.fullmatch(r"\[(\d{2}:\d{2}:\d{2})\] \[([A-Z ]+)\] (.*)", line)
    if not colored or not match:
        return line
    stamp, role, message = match.groups()
    level, hue = "INFO", "36"
    if role == "WORKER":
        hue = "35"
    elif role == "AGENT REQUEST":
        hue = "34"
    elif role == "TOOL ERROR" or (role == "TASK" and message.startswith("failed:")) or (role == "RESULT" and "error reported" in message):
        level, hue = "ERROR", "31"
    elif role in {"STREAM", "ROUTING WARN"} or (role == "TASK" and message.split(":", 1)[0] in INTERRUPTED):
        level, hue = "WARN", "33"
    elif role == "TASK" and message.startswith("completed:"):
        level, hue = "OK", "32"
    elif role in {"TASK", "RESULT"}:
        hue = "90"
    return f"\x1b[{sgr(90)}m{stamp}\x1b[0m  \x1b[{sgr(hue)}m{level:<5} {role:<13}\x1b[0m {message}"


def format_logs():
    colored = color_enabled()
    try:
        for line in sys.stdin.buffer:
            print(present(line.decode("utf-8", errors="replace"), colored), flush=True)
    except BrokenPipeError:
        sys.stdout = open("/dev/null", "w")
    except KeyboardInterrupt:
        return 130
    return 0


REPORT_FILE = "final-report.md"
EARLIER_HEADING = "## Earlier, longer report from this run"
ERROR_NOTICE = ("**This session ended on an error after the report below was written. "
                "Treat the run as incomplete and check `appdev status`.**")
ERROR_HEADING = "## How the session ended"
# A followed run ends when it is finalized, superseded, or its launcher is gone.
FOLLOW_END = {"FINALIZED", "HISTORICAL", "NOT_RUNNING"}
FOLLOW_POLL = 0.5


def last_lines(handle, count):
    """Return the byte offset where the last `count` lines of an open file start."""
    end = handle.seek(0, os.SEEK_END)
    if count <= 0:
        return end
    pos, newlines = end, 0
    handle.seek(max(0, end - 1))
    trailing = handle.read(1) == b"\n"
    while pos > 0:
        size = min(65536, pos)
        pos -= size
        handle.seek(pos)
        block = handle.read(size)
        for i in range(len(block) - 1, -1, -1):
            if block[i] == 10 and not (trailing and pos + i == end - 1):
                newlines += 1
                if newlines == count:
                    return pos + i + 1
    return 0


def follow_logs(run, logfile, count, raw):
    """Follow one run's log and stop once that run has ended."""
    colored = False if raw else color_enabled()
    out = sys.stdout.buffer
    pending = b""

    def emit(data):
        nonlocal pending
        if raw:
            out.write(data)
            out.flush()
            return
        pending += data
        *complete, pending = pending.split(b"\n")
        for line in complete:
            out.write((present(line.decode("utf-8", errors="replace"), colored) + "\n").encode("utf-8"))
        out.flush()

    try:
        with open(logfile, "rb") as handle:
            handle.seek(last_lines(handle, count))
            while True:
                emit(handle.read())
                life = lifecycle(run)
                if life in FOLLOW_END:
                    emit(handle.read())
                    if pending and not raw:
                        emit(b"\n")
                    outcome = clean(obj(load_json(run / "outcome.json")).get("outcome"), 80)
                    note = f"outcome {outcome} (not merge verification)" if outcome else "no outcome recorded; inspect appdev recover"
                    print(f"appdev: run {run.name} is {life}; {note}. Stopped following.", file=sys.stderr, flush=True)
                    return 0
                time.sleep(FOLLOW_POLL)
    except BrokenPipeError:
        sys.stdout = open(os.devnull, "w")
        return 0
    except KeyboardInterrupt:
        return 130


def save_report(path, text):
    """Keep the exact final report privately (0600), replacing any earlier one."""
    try:
        tmp = path.with_name(path.name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8", errors="replace") as handle:
            handle.write(text if text.endswith("\n") else text + "\n")
        os.replace(tmp, path)
    except OSError:
        print("appdev: could not save the final report", file=sys.stderr, flush=True)


def load_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


class Observer:
    def __init__(self):
        self.data = {"events": 0, "tool_calls": 0, "agent_requests": 0,
                     "tool_errors": 0, "unparsed": 0, "interrupted": False, "brain_model": "unknown",
                     "child_models": [], "tasks": {}, "last_activity": None,
                     "last_action": "Waiting for first event", "result": "not reported"}

        self.registry = AgentRegistry()
        self.data["agent_registry"] = self.registry.data
        # The full final report goes to a private file; the log keeps one short line.
        self.last_brain_text = ""
        self.last_brain_raw = ""
        self.final_report = None
        # The longest report seen before a completion check or a later result.
        self.earlier_report = ""
        # Keep terminal evidence separate from the best-effort display registry.
        # Tool results can arrive before their request in replayed streams.
        self.invocation_ids = set()
        self.pending_invocations = set()
        self.returned_tool_ids = set()
        self.data["invocation_evidence"] = {
            "version": 1, "observed": 0, "returned": 0, "unresolved": 0, "ambiguous": False,
        }

    def observe_invocation(self, key):
        evidence = self.data["invocation_evidence"]
        if not isinstance(key, str) or not key:
            evidence["ambiguous"] = True
            return
        if key not in self.invocation_ids:
            self.invocation_ids.add(key)
            if key not in self.returned_tool_ids:
                self.pending_invocations.add(key)

    def invocation_event(self, event):
        # Exact Agent/Task tool IDs and child assistant parent IDs establish
        # that a foreground invocation was requested/observed, not that it ran.
        # A matched tool result (including denial/error) resolves that request,
        # not its acceptance. Task interruption evidence remains independent.
        kind = event.get("type")
        message = obj(event.get("message"))
        if kind == "assistant":
            parent = event.get("parent_tool_use_id")
            if parent:
                self.observe_invocation(parent)
            for block in blocks(message.get("content")):
                block = obj(block)
                if block.get("type") == "tool_use" and block.get("name") in ("Agent", "Task"):
                    self.observe_invocation(block.get("id"))
        elif kind == "user":
            for block in blocks(message.get("content")):
                block = obj(block)
                key = block.get("tool_use_id")
                if block.get("type") == "tool_result" and isinstance(key, str) and key:
                    self.returned_tool_ids.add(key)
                    self.pending_invocations.discard(key)
        evidence = self.data["invocation_evidence"]
        evidence["observed"] = len(self.invocation_ids)
        evidence["unresolved"] = len(self.pending_invocations)
        evidence["returned"] = evidence["observed"] - evidence["unresolved"]

    def keep_earlier(self, text):
        if len(text) > len(self.earlier_report):
            self.earlier_report = text

    def report_to_save(self, text, failed=False):
        """The newest report, followed by a longer earlier one so a short follow-up cannot erase it.
        After a failed session the earlier report stays first, under a warning."""
        earlier = self.earlier_report
        self.keep_earlier(text)
        if len(earlier) <= len(text) or earlier.strip() in text:
            return text, False
        if failed:
            return f"{ERROR_NOTICE}\n\n{earlier.rstrip()}\n\n---\n\n{ERROR_HEADING}\n\n{text}", True
        return f"{text.rstrip()}\n\n---\n\n{EARLIER_HEADING}\n\n{earlier}", True

    def consume(self, event):
        self.invocation_event(event)
        lines = self._consume(event)
        # Additional display telemetry must never abort the original monitor or
        # alter its task/termination evidence.
        try:
            lines.extend(self.registry.consume(event))
        except Exception:
            errors = self.registry.data.get("errors", 0) + 1
            self.registry.data["errors"] = errors
            if errors == 1:
                lines.append(("STREAM", "Agent registry update failed; agent observations may be incomplete"))
        return lines

    def _consume(self, event):
        d = self.data
        d["events"] += 1
        d["last_activity"] = time.time()
        lines = []
        kind = event.get("type")
        subtype = event.get("subtype")
        if kind == "system" and subtype == "init":
            model = clean(event.get("model"), 80)
            if model:
                d["brain_model"] = model
            lines.append(("BRAIN", "Session initialized; model: " + d["brain_model"]))
        elif kind == "assistant":
            msg = obj(event.get("message"))
            child = bool(event.get("parent_tool_use_id"))
            role = "WORKER" if child else "BRAIN"
            model = clean(msg.get("model"), 80)
            if model.startswith("<"):
                model = ""  # Claude Code's own error messages say "<synthetic>".
            context = f'call={short_id(event.get("parent_tool_use_id"))} observed={model or "not reported"} | ' if child else ""
            if model and child and model not in d["child_models"]:
                d["child_models"].append(model)
            elif model and not child:
                d["brain_model"] = model
            for block in blocks(msg.get("content")):
                block = obj(block)
                if block.get("type") == "text":
                    message = clean(block.get("text"), 600)
                    if message:
                        lines.append((role, context + message))
                        if not child:
                            self.last_brain_text = message
                            self.last_brain_raw = block.get("text")
                elif block.get("type") == "tool_use":
                    d["tool_calls"] += 1
                    name = clean(block.get("name"), 80) or "unknown tool"
                    args = obj(block.get("input"))
                    desc = clean(args.get("description"), 180)
                    if name in ("Agent", "Task"):
                        d["agent_requests"] += 1
                        requested = clean(args.get("model"), 80) or "default/unspecified"
                        call = short_id(block.get("id"))
                        lines.append(("AGENT REQUEST", f"{desc or name}; requested model: {requested}; call={call}"))
                    else:
                        lines.append((role, context + (f"{name}: {desc}" if desc else name)))
        elif kind == "user":
            content = obj(event.get("message")).get("content")
            if event.get("isSynthetic") is True and not event.get("parent_tool_use_id"):
                text = content if isinstance(content, str) else "".join(
                    str(obj(block).get("text") or "") for block in blocks(content))
                if text.startswith("Stop hook feedback:"):
                    # The Brain's answer to this may be only a short remark.
                    self.keep_earlier(self.last_brain_raw)
            for block in blocks(content):
                if obj(block).get("type") == "tool_result" and obj(block).get("is_error") is True:
                    d["tool_errors"] += 1
                    parent = event.get("parent_tool_use_id")
                    context = f"call={short_id(parent)} | " if parent else ""
                    lines.append(("TOOL ERROR", context + "Tool returned an error; see private raw log if needed"))
        elif kind == "system" and subtype in ("task_started", "task_progress", "task_updated", "task_notification"):
            task_id = event.get("task_id")
            if not isinstance(task_id, str) or not task_id or event.get("ambient") is True:
                return lines
            old = d["tasks"].get(task_id, {})
            run_id = clean(event.get("run_id"), 120)
            prior = old.get("run_id", "")
            # Documented contract: one task's run IDs, compared as plain strings, sort in run start order.
            if prior and run_id and run_id < prior:
                return lines  # late event from a superseded run
            task = dict(old) if not run_id or run_id == prior or not prior else {}
            task["run_id"] = run_id or prior
            previous = tuple(task.get(key) for key in ("status", "description", "kind", "last_tool"))
            task["display_id"] = short_id(task_id)
            patch = obj(event.get("patch"))
            task["kind"] = clean(event.get("task_type"), 80) or task.get("kind", "unknown")
            if event.get("subagent_type") and task["kind"] == "unknown":
                task["kind"] = "local_agent"
            task["description"] = clean(event.get("description") or patch.get("description"), 160) or task.get("description", "task")
            state = clean(event.get("status") or patch.get("status"), 40)
            if subtype == "task_started":
                state = "running"
            elif subtype == "task_progress" and task.get("status") not in TERMINAL:
                state = "running"
            task["status"] = state or task.get("status", "unknown")
            if task["status"] in INTERRUPTED:
                d["interrupted"] = True
            task["last_tool"] = clean(event.get("last_tool_name"), 80) or task.get("last_tool", "")
            task["updated"] = time.time()
            if subtype == "task_started" and "started" not in task:
                task["started"] = task["updated"]
            d["tasks"][task_id] = task
            # Bound retained terminal history, never discard active reported tasks.
            ended = sorted((k for k, v in d["tasks"].items() if v["status"] in TERMINAL), key=lambda k: d["tasks"][k]["updated"])
            for key in ended[:-20]:
                del d["tasks"][key]
            current = tuple(task.get(key) for key in ("status", "description", "kind", "last_tool"))
            # Keep raw events and snapshot updates; suppress only identical repeats in
            # the display: active progress, or a second report of the same terminal state.
            if current == previous and (task["status"] in TERMINAL or subtype == "task_progress"):
                return lines
            elapsed = f'; observed elapsed={max(0, int(task["updated"] - task["started"]))}s' if "started" in task and task["status"] in TERMINAL else ""
            lines.append(("TASK", f'{task["status"]}: task={task["display_id"]} {task["description"]} ({task["kind"]})' + (f'; last tool: {task["last_tool"]}' if task["last_tool"] else "") + elapsed))
        elif kind == "result":
            d["result"] = clean(subtype, 80) or "reported"
            if event.get("is_error") is True:
                d["result"] += " (error reported)"
            lines.append(("RESULT", d["result"] + "; not merge verification"))
            report = event.get("result")
            failed = event.get("is_error") is True
            text = report if isinstance(report, str) else ""
            # Claude Code marks API endings with terminal_reason and the HTTP status;
            # the text does not always start with "API Error".
            d["api_error"] = failed and (event.get("terminal_reason") == "api_error"
                                         or type(event.get("api_error_status")) is int
                                         or text.lstrip().startswith("API Error"))
            d["usage_limit"] = d["api_error"] and bool(USAGE_LIMIT.search(text))
            d["api_transient"] = d["api_error"] and not d["usage_limit"] and bool(TRANSIENT_API_ERROR.search(text))
            d["api_error_text"] = clean(text, 160) if d["api_error"] else ""
            message = clean(report, 1200)
            kept_earlier = False
            if not message and self.last_brain_raw:
                # Some sessions end with an empty result; keep the Brain's last message.
                self.final_report, kept_earlier = self.report_to_save(self.last_brain_raw, failed)
                lines.append(("RESULT", f"No report text in the result event; saved the Brain's last message to {REPORT_FILE}"))
            if message:
                self.final_report, kept_earlier = self.report_to_save(report, failed)
                shown = self.last_brain_text
                if shown and message[:200] == shown[:200]:
                    lines.append(("RESULT", f"Final report is the Brain message above; full text: {REPORT_FILE}"))
                else:
                    longer = len(clean(report, 1_000_000)) > len(message)
                    lines.append(("RESULT", message + (f" ... (truncated; full text: {REPORT_FILE})" if longer else "")))
            if kept_earlier:
                where = "first, under a warning, in" if failed else "at the end of"
                lines.append(("RESULT", f"A longer earlier report is kept {where} {REPORT_FILE}"))
        return lines


def stream(run):
    observer = Observer()
    colored = color_enabled()
    # The launcher supplies a private per-run directory (umask 077).
    failed = False
    output = True
    raw = human = None
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    dirty, last_write = False, float("-inf")
    # Serializes observer mutation and snapshot serialization with the
    # periodic flusher, which publishes state during quiet tool executions.
    lock, stop = threading.Lock(), threading.Event()

    def snapshot():
        nonlocal failed, dirty, last_write
        try:
            tmp = run / "progress.tmp"
            tmp.write_text(json.dumps(observer.data), encoding="utf-8")
            tmp.replace(run / "progress.json")
        except OSError:
            failed = True
        dirty, last_write = False, time.monotonic()

    def flusher():
        while not stop.wait(SNAPSHOT_INTERVAL):
            with lock:
                if dirty:
                    snapshot()

    thread = threading.Thread(target=flusher, name="appdev-snapshot", daemon=True)
    thread.start()
    try:
        raw = (run / "events.jsonl").open("ab", buffering=0)
        human = (run / "activity.log").open("a", encoding="utf-8", errors="replace", buffering=1)
    except OSError:
        failed = True
        print("appdev: cannot open monitor logs; continuing to consume events", file=sys.stderr, flush=True)
    for line in sys.stdin.buffer:
        if raw is not None:
            try:
                raw.write(line)
            except OSError:
                failed = True
                raw.close()
                raw = None
        try:
            event = json.loads(line)
            if not isinstance(event, dict):
                raise ValueError("not an object")
        except (ValueError, UnicodeError):
            event = None
        with lock:
            if event is None:
                observer.data["unparsed"] += 1
                lines = [("STREAM", "Non-JSON line received; see private raw log")]
            else:
                try:
                    lines = observer.consume(event)
                except Exception:  # one odd event must not stop draining Claude
                    failed = True
                    lines = [("STREAM", "Event could not be processed; see private raw log")]
            if lines:
                role, message = lines[-1]
                observer.data["last_action"] = f"{role}: {message}"
            if observer.final_report is not None:
                save_report(run / REPORT_FILE, observer.final_report)
                observer.final_report = None
            dirty = True
            urgent = event is not None and (event.get("type") == "result" or event.get("subtype") in URGENT_SUBTYPES)
            if urgent or time.monotonic() - last_write >= SNAPSHOT_INTERVAL:
                snapshot()
        for role, message in lines:
            rendered = f"[{timestamp()}] [{role}] {message}"
            if human is not None:
                try:
                    human.write(rendered + "\n")
                except OSError:
                    failed = True
                    human.close()
                    human = None
            if output:
                try:
                    print(present(rendered, colored), flush=True)
                except (BrokenPipeError, OSError):
                    output = False  # keep draining Claude even if display disconnects
    stop.set()
    thread.join()
    if dirty:
        snapshot()  # finalization depends on the complete last state
    for handle in (raw, human):
        if handle is not None:
            handle.close()
    if not output:
        # Avoid a second broken-pipe exception during interpreter shutdown.
        sys.stdout = open("/dev/null", "w")
    if failed:
        print("appdev: monitor could not retain all telemetry", file=sys.stderr)
    return int(failed)


def summary(run):
    try:
        d = json.loads((run / "progress.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        print("Telemetry: unavailable (older launcher, no events yet, or monitor unavailable)")
        return 0
    print("Brain model (reported): " + d["brain_model"])
    print("Worker models observed: " + (", ".join(d["child_models"]) or "not reported"))
    print(f'Events: {d["events"]} | Tool calls: {d["tool_calls"]} | Agent requests: {d["agent_requests"]} | Tool errors: {d["tool_errors"]}')
    if d["last_activity"] is not None:
        print(f'Last event: {max(0, int(time.time() - d["last_activity"]))}s ago (silence is not proof of a stall)')
    print("Last activity: " + clean(d["last_action"], 280))
    active = [v for v in d["tasks"].values() if v["status"] not in TERMINAL]
    ended = [v for v in d["tasks"].values() if v["status"] in TERMINAL]
    print(f"Reported non-terminal tasks: {len(active)} | Recent terminal tasks retained: {len(ended)} (not a process count)")
    for task in sorted(active + sorted(ended, key=lambda x: x["updated"], reverse=True)[:3], key=lambda x: x["status"] in TERMINAL)[:12]:
        identity = f' task={task["display_id"]}' if task.get("display_id") else ""
        elapsed = ""
        if "started" in task:
            end = task["updated"] if task["status"] in TERMINAL else time.time()
            elapsed = f' | observed elapsed={max(0, int(end - task["started"]))}s'
        print(f'  {task["status"]:10} {task["kind"]}: {task["description"]}' + (f' [{task["last_tool"]}]' if task["last_tool"] else "") + identity + elapsed)
    print("Last result: " + d["result"])
    if (run / REPORT_FILE).is_file():
        print(f"Final report: {run / REPORT_FILE}")
    print("Per-agent observations: appdev agents | appdev agents --watch")
    if d.get("interrupted"):
        print("Interrupted task events observed (not successful test evidence)")
    if d["unparsed"]:
        print(f'Unparsed stream lines: {d["unparsed"]}')
    return 0


if __name__ == "__main__":
    if sys.argv[1:] == ["format"]:
        sys.exit(format_logs())
    if len(sys.argv) == 6 and sys.argv[1] == "follow" and sys.argv[5] in ("raw", "readable"):
        sys.exit(follow_logs(Path(sys.argv[2]), Path(sys.argv[3]), int(sys.argv[4]), sys.argv[5] == "raw"))
    if len(sys.argv) != 3 or sys.argv[1] not in ("stream", "summary"):
        sys.exit("usage: appdev_monitor.py stream|summary RUN_DIRECTORY | format | follow RUN LOG LINES raw|readable")
    sys.exit((stream if sys.argv[1] == "stream" else summary)(Path(sys.argv[2])))
