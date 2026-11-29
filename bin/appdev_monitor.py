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

from appdev_agents import AgentRegistry


INTERRUPTED = {"stopped", "killed", "cancelled", "canceled"}
TERMINAL = INTERRUPTED | {"completed", "failed"}
# Snapshot writes are throttled; evidence-bearing events flush immediately.
SNAPSHOT_INTERVAL = 1.0
URGENT_SUBTYPES = {"task_started", "task_updated", "task_notification", "init"}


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
    return f"\x1b[90m{stamp}\x1b[0m  \x1b[{hue}m{level:<5} {role:<13}\x1b[0m {message}"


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


class Observer:
    def __init__(self):
        self.data = {"events": 0, "tool_calls": 0, "agent_requests": 0,
                     "tool_errors": 0, "unparsed": 0, "interrupted": False, "brain_model": "unknown",
                     "child_models": [], "tasks": {}, "last_activity": None,
                     "last_action": "Waiting for first event", "result": "not reported"}

        self.registry = AgentRegistry()
        self.data["agent_registry"] = self.registry.data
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
            for block in blocks(obj(event.get("message")).get("content")):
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
            # Keep raw events and snapshot updates, suppress only identical active progress display.
            if subtype == "task_progress" and task["status"] not in TERMINAL and current == previous:
                return lines
            elapsed = f'; observed elapsed={max(0, int(task["updated"] - task["started"]))}s' if "started" in task and task["status"] in TERMINAL else ""
            lines.append(("TASK", f'{task["status"]}: task={task["display_id"]} {task["description"]} ({task["kind"]})' + (f'; last tool: {task["last_tool"]}' if task["last_tool"] else "") + elapsed))
        elif kind == "result":
            d["result"] = clean(subtype, 80) or "reported"
            if event.get("is_error") is True:
                d["result"] += " (error reported)"
            lines.append(("RESULT", d["result"] + "; not merge verification"))
            message = clean(event.get("result"), 1200)
            if message:
                lines.append(("RESULT", message))
        return lines


def stream(run):
    observer = Observer()
    colored = color_enabled()
    # The launcher supplies a private per-run directory (umask 077).
    failed = False
    output = True
    raw = human = None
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
        human = (run / "activity.log").open("a", encoding="utf-8", buffering=1)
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
                lines = observer.consume(event)
            if lines:
                role, message = lines[-1]
                observer.data["last_action"] = f"{role}: {message}"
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
    print("Per-agent observations: appdev agents | appdev agents --watch")
    if d.get("interrupted"):
        print("Interrupted task events observed (not successful test evidence)")
    if d["unparsed"]:
        print(f'Unparsed stream lines: {d["unparsed"]}')
    return 0


if __name__ == "__main__":
    if sys.argv[1:] == ["format"]:
        sys.exit(format_logs())
    if len(sys.argv) != 3 or sys.argv[1] not in ("stream", "summary"):
        sys.exit("usage: appdev_monitor.py stream|summary RUN_DIRECTORY | format")
    sys.exit((stream if sys.argv[1] == "stream" else summary)(Path(sys.argv[2])))
