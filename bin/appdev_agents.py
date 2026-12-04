#!/usr/bin/env python3
"""Read-only agent observations; never a scheduling, admission or quality gate."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sys
import time

from appdev_routing import comparison, distribution, observed_families, remember_observation, remember_request

SPAWN = {"Agent", "Task"}
AGENT_KINDS = {"local_agent", "remote_agent"}
TERMINAL = {"COMPLETED", "FAILED", "INTERRUPTED", "RETURNED", "RETURN_ERROR"}
TASK_STATES = {"running": "ACTIVE", "pending": "STARTING", "queued": "STARTING",
               "waiting": "WAITING", "blocked": "WAITING", "idle": "IDLE",
               "completed": "COMPLETED", "failed": "FAILED", "stopped": "INTERRUPTED",
               "killed": "INTERRUPTED", "cancelled": "INTERRUPTED", "canceled": "INTERRUPTED"}
RETRY_REASONS = {"rate_limit": "rate limit", "overloaded": "provider overloaded",
                 "authentication_failed": "authentication", "server_error": "server error",
                 "cloud_credential_error": "cloud credential error"}
STALE_SECONDS = 120


# APPDEV_THEME=light swaps hues that are hard to read on light backgrounds.
# Labels always carry the meaning; color is never the only signal.
LIGHT = {"36": "38;5;24", "33": "38;5;130", "32": "38;5;28", "90": "38;5;240"}


def sgr(code):
    code = str(code)
    return LIGHT.get(code, code) if os.environ.get("APPDEV_THEME") == "light" else code


def obj(value):
    return value if isinstance(value, dict) else {}


def ident(value):
    return value if isinstance(value, str) and value else ""


def clean(value, limit=120):
    return " ".join("".join(c if c.isprintable() else " " for c in ident(value)[:limit * 4]).split())[:limit]


def short(value):
    return hashlib.sha256(value.encode("utf-8", errors="replace")).hexdigest()[:8]


def new_row(now):
    return {"state": "UNKNOWN", "phase": "No activity reported", "first": now, "last": now,
            "model": "", "requested_model": "", "description": "", "task": "", "role": "", "tool": ""}


def update(row, now, state, phase, tool="", terminal=False):
    # A late progress event must not resurrect a completed invocation. Explicit
    # task termination can refine a generic Agent tool return, not vice versa.
    old = row["state"]
    if old in TERMINAL and not (terminal and old in {"RETURNED", "RETURN_ERROR"}):
        return
    row.update(state=state, phase=phase, last=now)
    if tool:
        row["tool"] = tool


class AgentRegistry:
    def __init__(self):
        self.data = {"version": 1, "brain": new_row(time.time()), "calls": {}, "tasks": {}}
        self.data["brain"]["role"] = "Brain"
        self.owners = {}  # exact tool-use ID -> owning invocation (empty means Brain)
        self.pending = {}  # invocation -> outstanding tool-use IDs
        self.returned = {}
        self.latest_runs = {}
        self.routing_alerted = set()

    def routing_alert(self, key, row, alerts):
        if comparison(row) == "MISMATCH" and key not in self.routing_alerted:
            self.routing_alerted.add(key)
            alerts.append(("ROUTING WARN", f"call={short(key)} requested={row['requested_model']}; "
                           "observed families=" + ", ".join(sorted(observed_families(row)))))

    def keep_waiting_brain(self, key, now):
        """A Brain waiting on a foreground agent is silent; its child's reports show it is still waiting."""
        brain = self.data["brain"]
        if key in self.pending.get("", {}) and brain["state"] == "WAITING":
            brain["last"] = now

    def call(self, key, now):
        return self.data["calls"].setdefault(key, new_row(now))

    def actor(self, key, now):
        return self.call(key, now) if key else self.data["brain"]

    def task_event(self, event, now):
        task_id = ident(event.get("task_id"))
        if not task_id or event.get("ambient") is True:
            return
        run_id = ident(event.get("run_id"))
        prior = self.latest_runs.get(task_id, "")
        # Documented contract: one task's run IDs, compared as plain strings, sort in run start order.
        if prior and run_id and run_id < prior:
            return  # superseded task run
        run_id = run_id or prior
        key = json.dumps([task_id, run_id])
        tasks = self.data["tasks"]
        old = tasks.get(key, {})
        call_id = ident(event.get("tool_use_id")) or old.get("call", "")
        kind = ident(event.get("task_type")) or old.get("kind", "")
        # Never count ordinary Bash/Monitor/MCP tasks as agents. For older
        # events lacking type, only a known Agent invocation is a valid join.
        if kind and kind not in AGENT_KINDS:
            return
        if not (kind in AGENT_KINDS or ident(event.get("subagent_type")) or call_id in self.data["calls"] or old):
            return
        # A resumed task without an explicit new invocation ID stays unlinked.
        self.latest_runs[task_id] = run_id
        if old.get("call") and call_id != old["call"]:
            # Conflicting correlation: do not silently merge distinct calls.
            return
        entry = tasks.setdefault(key, {"row": new_row(now), "call": "", "kind": kind})
        entry.update(call=call_id, kind=kind)
        row = entry["row"]
        if call_id:
            target = self.call(call_id, now)
            if row["state"] in TERMINAL:
                update(target, row["last"], row["state"], row["phase"], row["tool"], terminal=True)
            row = target
        patch = obj(event.get("patch"))
        desc = clean(event.get("description") or patch.get("description"), 160)
        role = clean(event.get("subagent_type"), 50)
        if desc:
            row["description"] = desc
        if role:
            row["role"] = role
        subtype = event.get("subtype")
        status = ident(event.get("status") or patch.get("status"))
        if subtype == "task_started":
            status = "running"
        elif subtype == "task_progress" and not status:
            status = "running"
        if status:
            state = TASK_STATES.get(status, "UNKNOWN")
            # A generic progress event is not evidence that an outstanding
            # tool or provider retry has ended.
            if state == "ACTIVE" and row["state"] == "WAITING" and subtype in {"task_progress", "task_started"}:
                row["last"] = now
            else:
                update(row, now, state, "Task status: " + clean(status, 40),
                       clean(event.get("last_tool_name"), 60), terminal=state in TERMINAL)
        elif row["state"] not in TERMINAL:
            row["last"] = now
        tool = clean(event.get("last_tool_name"), 60)
        if tool and row["state"] not in TERMINAL:
            row["tool"] = tool
        # Keep the task-only metadata for fallback/correlation; linked rows
        # are displayed once, under their invocation ID.
        entry["row"] = dict(row)

    def consume(self, event, now=None):
        now = time.time() if now is None else now
        alerts = []
        self.keep_waiting_brain(ident(event.get("parent_tool_use_id")), now)
        kind, subtype = ident(event.get("type")), ident(event.get("subtype"))
        parent = ident(event.get("parent_tool_use_id"))
        if kind == "system" and subtype in {"task_started", "task_progress", "task_updated", "task_notification"}:
            self.task_event(event, now)
        elif kind == "system" and subtype == "init":
            row = self.data["brain"]
            row["model"] = clean(event.get("model"), 80)
            update(row, now, "ACTIVE", "Session initialized")
        elif kind == "system" and subtype == "session_state_changed":
            state = ident(event.get("state"))
            if state in {"running", "idle", "requires_action"}:
                brain = self.data["brain"]
                # Session idle and result may arrive in either order; unlike
                # an invocation, the Brain can report another session state.
                if brain["state"] in TERMINAL:
                    brain["state"] = "UNKNOWN"
                update(brain, now, {"running": "ACTIVE", "idle": "IDLE", "requires_action": "WAITING"}[state],
                       "Session state: " + state)
        elif kind == "assistant":
            message = obj(event.get("message"))
            row = self.actor(parent, now)
            if not parent and row["state"] in TERMINAL:
                row["state"] = "UNKNOWN"
            model = clean(message.get("model"), 80)
            if model and not model.startswith("<"):
                if parent:
                    remember_observation(row, model)
                    self.routing_alert(parent, row, alerts)
                else:
                    row["model"] = model
            update(row, now, "ACTIVE", "Assistant response observed")
            for block in message.get("content", []) if isinstance(message.get("content"), list) else []:
                block = obj(block)
                if block.get("type") != "tool_use":
                    continue
                tool_id = ident(block.get("id"))
                name = clean(block.get("name"), 60) or "unknown tool"
                if tool_id and tool_id not in self.returned and row["state"] not in TERMINAL:
                    self.owners.setdefault(tool_id, parent)
                    self.pending.setdefault(parent, {})[tool_id] = name
                    description = clean(obj(block.get("input")).get("description"), 120)
                    phase = "Awaiting tool result (may be executing)"
                    if description:
                        phase += ": " + description
                    update(row, now, "WAITING", phase, name)
                elif not tool_id:
                    update(row, now, "ACTIVE", "Tool requested; result ID unavailable", name)
                if name in SPAWN and tool_id:
                    child = self.call(tool_id, now)
                    args = obj(block.get("input"))
                    for field, value in (("description", args.get("description")), ("role", args.get("subagent_type"))):
                        if clean(value):
                            child[field] = clean(value, 160 if field == "description" else 80)
                    # Progress events later replace the description with the current
                    # step; keep the dispatch text, which names the issue.
                    if clean(args.get("description")) and not child.get("task"):
                        child["task"] = clean(args.get("description"), 160)
                    remember_request(child, clean(args.get("model"), 80))
                    self.routing_alert(tool_id, child, alerts)
                    if child["state"] == "UNKNOWN":
                        if tool_id in self.returned:
                            ended, failed = self.returned[tool_id]
                            update(child, ended, "RETURN_ERROR" if failed else "RETURNED",
                                   "Agent tool result observed before request", terminal=True)
                        else:
                            update(child, now, "STARTING", "Agent dispatch requested")
        elif kind == "tool_progress":
            tool_id = ident(event.get("tool_use_id"))
            name = clean(event.get("tool_name"), 60)
            if name in SPAWN:
                # SDK identifies per-subagent retry progress by parent ID;
                # tool_use_id alone can be shared by parallel subagents.
                key = parent or (tool_id if tool_id in self.data["calls"] else "")
                if key:
                    row = self.call(key, now)
                    retry = obj(event.get("subagent_retry"))
                    if retry:
                        reason = RETRY_REASONS.get(ident(retry.get("error_category")), "provider retry")
                        update(row, now, "WAITING", "API backoff: " + reason, name)
                    elif event.get("heartbeat") is True:
                        if row["state"] not in TERMINAL:
                            row["last"] = now  # heartbeat does not clear a retry
                    else:
                        update(row, now, "ACTIVE", "Agent tool progress reported", name)
            else:
                # No attribution to Brain merely because parent ID is absent.
                owner = self.owners.get(tool_id)
                if owner is None and parent:
                    # A shell heartbeat names the running tool itself as parent;
                    # attribute it to that tool's actor, never to a new invocation.
                    if parent not in self.data["calls"] and (parent in self.owners or parent in self.returned):
                        tool_id, owner = parent, self.owners.get(parent)
                    else:
                        owner = parent
                if owner is not None:
                    self.keep_waiting_brain(owner, now)
                if owner is not None and tool_id not in self.returned:
                    update(self.actor(owner, now), now, "ACTIVE", "Tool execution reported", name)
        elif kind == "user":
            message = obj(event.get("message"))
            for block in message.get("content", []) if isinstance(message.get("content"), list) else []:
                block = obj(block)
                tool_id = ident(block.get("tool_use_id"))
                if block.get("type") != "tool_result" or not tool_id or tool_id in self.returned:
                    continue
                self.returned[tool_id] = (now, block.get("is_error") is True)
                if tool_id in self.data["calls"]:
                    update(self.call(tool_id, now), now, "RETURN_ERROR" if block.get("is_error") is True else "RETURNED",
                           "Agent tool returned an error" if block.get("is_error") is True else "Agent tool returned (not acceptance)", terminal=True)
                owner = self.owners.pop(tool_id, None)
                if owner is not None:
                    pending = self.pending.get(owner, {})
                    name = pending.pop(tool_id, "")
                    update(self.actor(owner, now), now, "WAITING" if pending else "ACTIVE",
                           "Other tool results outstanding" if pending else "Tool result observed", name)
        elif kind == "result":
            brain = self.data["brain"]
            if brain["state"] == "IDLE" and event.get("is_error") is not True:
                update(brain, now, "IDLE", "Session idle; result reported")
            else:
                update(brain, now, "RETURN_ERROR" if event.get("is_error") is True else "RETURNED",
                       "Session result reported (not merge verification)", terminal=True)
        return alerts


def load(path):
    try:
        return obj(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}


def lifecycle(run):
    """Briefly sample existing locks under the transition lock; never hold across display."""
    state = run.parent
    try:
        with (state / "control.lock").open("rb") as control:
            fcntl.flock(control, fcntl.LOCK_SH | fcntl.LOCK_NB)
            if (state / "current").read_text().strip() != run.name:
                return "HISTORICAL"
            with (state / "run.lock").open("rb") as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
                except BlockingIOError:
                    if (run / "outcome.json").is_file() and (run / "exit-code").is_file():
                        return "FINALIZED"
                    if (run / "exit-code").is_file():
                        return "FINALIZING"
                    if (run / "drain.request").exists():
                        return "DRAIN_REQUESTED"
                    if (run / "startup.pending").exists():
                        return "STARTING"
                    return "RUNNING"
                return "NOT_RUNNING"
    except OSError:
        return "UNKNOWN"


def age(row, now):
    last = row.get("last")
    return max(0, int(now - last)) if isinstance(last, (int, float)) and 0 <= last <= now + 86400 else None


def view_state(row, life, now):
    state = row.get("state", "UNKNOWN")
    if state in TERMINAL:
        return state
    if life not in {"RUNNING", "DRAIN_REQUESTED"}:
        return "UNKNOWN"
    seen = age(row, now)
    return state if seen is not None and seen <= STALE_SECONDS and state in {"ACTIVE", "WAITING", "IDLE", "STARTING"} else "UNKNOWN"


def display(run, life, now=None, colored=False):
    now = time.time() if now is None else now
    progress = load(run / "progress.json")
    registry = obj(progress.get("agent_registry"))
    legacy = registry.get("version") != 1
    brain = obj(registry.get("brain"))
    calls = [("call-" + short(k), obj(v)) for k, v in obj(registry.get("calls")).items()]
    unlinked = [("task-" + short(k), obj(v.get("row"))) for k, v in obj(registry.get("tasks")).items()
                if isinstance(v, dict) and not v.get("call")]
    if legacy:
        for k, v in obj(progress.get("tasks")).items():
            if not isinstance(v, dict) or v.get("kind") not in AGENT_KINDS:
                continue
            unlinked.append(("task-" + short(k), {"state": TASK_STATES.get(ident(v.get("status")), "UNKNOWN"),
                             "description": clean(v.get("description")), "tool": clean(v.get("last_tool")),
                             "phase": "Legacy task observation", "last": v.get("updated"), "first": v.get("started")}))
    try:
        slots = int((run / "slots").read_text().strip())
        cap = slots + 2 if 1 <= slots <= 6 else None
    except (OSError, ValueError):
        slots = cap = None
    print(f"=== APPDEV AGENTS | {life} ===")
    target = os.environ.get("APPDEV_VIEW_ROOT")
    if target:
        # Keep the path unambiguous and escape terminal control characters.
        print("Target checkout: " + ascii(target))
    print(f"Run: {run.name} | Developer slots: {slots if cap else 'unknown'} | Configured subagent cap: {cap if cap else 'unknown'}")
    outcome = clean(load(run / "outcome.json").get("outcome"), 80)
    if outcome:
        print("Outcome: " + outcome + " (not merge verification)")
    if registry.get("errors"):
        print("WARNING: agent registry reported observation errors; counts may be incomplete.")
    if legacy:
        print("Legacy/missing agent registry; invocation counts and model joins unavailable. Task-only evidence below.")
    else:
        counts = {s: 0 for s in ("ACTIVE", "WAITING", "IDLE", "STARTING", "UNKNOWN", "TERMINAL")}
        for _, row in calls:
            s = view_state(row, life, now)
            counts[s if s in counts else "TERMINAL"] += 1
        print("Observed invocation states (not verified live process counts): " + " | ".join(f"{s.lower()}={n}" for s, n in counts.items()))
        requested_counts, observed_counts, comparisons = distribution(row for _, row in calls)
        print("Requested model families: " + " | ".join(f"{k}={v}" for k, v in requested_counts.items()))
        print("Observed model families (one invocation may use several): " + " | ".join(f"{k}={v}" for k, v in observed_counts.items()))
        print("Model routing (family only): " + " | ".join(f"{k.lower()}={v}" for k, v in comparisons.items()))
        if comparisons["MISMATCH"]:
            print("WARNING: requested and observed model families differ; inspect settings and provider availability.")
        if cap and life in {"RUNNING", "DRAIN_REQUESTED"}:
            print(f"Unobserved cap remainder: {max(0, cap - (len(calls) - counts['TERMINAL']))} (not verified idle/free slots)")
    print(f"Unlinked agent task observations: {len(unlinked)} (not additive to invocation count)")
    if unlinked:
        task_counts = {}
        for _, row in unlinked:
            state = view_state(row, life, now)
            task_counts[state] = task_counts.get(state, 0) + 1
        print("Unlinked task states: " + " | ".join(f"{s.lower()}={n}" for s, n in sorted(task_counts.items())))
    print("IDLE requires an explicit idle report. WAITING is an observed outstanding result/backoff, not proof of resource blocking.")
    print(f"Nonterminal observations older than {STALE_SECONDS}s or outside an active run are UNKNOWN.")
    if not brain and progress:
        print("Brain model (reported): " + (clean(progress.get("brain_model"), 80) or "unknown"))
    print(f"{'IDENTITY':<15} {'STATE':<13} {'LAST SEEN':<10} {'MODEL (observed / requested)':<34} ACTIVITY")
    rows = calls + unlinked
    # Display all nonterminal observations and at most ten recent terminal rows.
    active = [(k, r) for k, r in rows if r.get("state") not in TERMINAL]
    ended = [(k, r) for k, r in rows if r.get("state") in TERMINAL]
    ended.sort(key=lambda item: age(item[1], now) if age(item[1], now) is not None else float("inf"))
    for key, row in ([("BRAIN", brain)] if brain else []) + active + ended[:10]:
        state = view_state(row, life, now)
        seen = age(row, now)
        label = f"{state:<13}"
        if colored:
            hue = {"ACTIVE": 32, "WAITING": 33, "IDLE": 36, "STARTING": 34, "FAILED": 31,
                   "RETURN_ERROR": 31, "INTERRUPTED": 31, "UNKNOWN": 33}.get(state, 90)
            label = f"\x1b[{sgr(hue)}m{label}\x1b[0m"
        model = clean(row.get("model"), 80) or "?"
        requested = clean(row.get("requested_model"), 80) or "?"
        phase = clean(row.get("phase"), 120)
        if state == "UNKNOWN" and row.get("state") not in {None, "UNKNOWN"}:
            phase = "Last reported " + clean(row.get("state"), 30) + ": " + phase
        details = " | ".join(v for v in (clean(row.get("role"), 50), clean(row.get("description"), 160), phase, clean(row.get("tool"), 60)) if v)
        if key.startswith("call-"):
            route = comparison(row)
            route_label = "routing=" + route
            if colored and route == "MISMATCH":
                route_label = f"\x1b[{sgr(31)}m" + route_label + "\x1b[0m"
            details = route_label + (" | " + details if details else "")
        seen_text = f"{seen}s ago" if seen is not None else "unknown"
        print(f"{key:<15} {label} {seen_text:<10} {model + ' / ' + requested:<34} {details}")
    if len(ended) > 10:
        print(f"{len(ended) - 10} additional terminal observations omitted.")
    if not rows:
        print("No subagent activity observed yet.")


def main():
    if len(sys.argv) not in {2, 3} or (len(sys.argv) == 3 and sys.argv[2] != "--watch"):
        sys.exit("usage: appdev_agents.py RUN_DIRECTORY [--watch]")
    run = Path(sys.argv[1])
    watch = len(sys.argv) == 3
    tty = sys.stdout.isatty()
    mode = os.environ.get("APPDEV_COLOR", "auto")
    colored = mode != "never" and "NO_COLOR" not in os.environ and os.environ.get("TERM") != "dumb" and (mode == "always" or tty)
    try:
        while True:
            life = lifecycle(run)
            if watch and tty and os.environ.get("TERM") != "dumb":
                print("\x1b[2J\x1b[H", end="")
            display(run, life, colored=colored)
            sys.stdout.flush()
            if not watch or life in {"NOT_RUNNING", "HISTORICAL", "FINALIZED"}:
                return 0
            time.sleep(2)
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:
        sys.stdout = open(os.devnull, "w")
        return 0


if __name__ == "__main__":
    sys.exit(main())
