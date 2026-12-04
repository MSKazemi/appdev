#!/usr/bin/env python3
import contextlib
import fcntl
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
from appdev_agents import AgentRegistry, display, lifecycle, view_state
from appdev_routing import admission_error, comparison, distribution, model_family


def assistant(parent=None, model="sonnet", *content):
    return {"type": "assistant", "parent_tool_use_id": parent,
            "message": {"model": model, "content": list(content)}}


def tool(key, name, **args):
    return {"type": "tool_use", "id": key, "name": name, "input": args}


def task(subtype, key, **fields):
    return {"type": "system", "subtype": subtype, "task_id": key, **fields}


def result(key, error=False):
    return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": key,
             "is_error": error, "content": "PRIVATE_PAYLOAD"}]}}


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.r = AgentRegistry()
        self.now = 1000

    def emit(self, event):
        self.now += 1
        self.r.consume(event, self.now)

    def calls(self):
        return self.r.data["calls"]

    def test_explicit_routing_policy(self):
        for category, expected in (("routine", "haiku"), ("review", "sonnet"),
                                   ("complex", "sonnet"), ("escalation", "sonnet")):
            args = {"description": category + ": specific reason", "model": expected}
            self.assertEqual(admission_error(args), "")
            for invalid in (None, "inherit", "opus", "fable", "claude-haiku-5-5",
                            "sonnet" if expected == "haiku" else "haiku", {}):
                self.assertTrue(admission_error(dict(args, model=invalid)))
        for description in (None, "", "routine:", "misc: task", "Review: reason"):
            self.assertTrue(admission_error({"description": description, "model": "haiku"}))

    def test_model_family_and_invocation_routing(self):
        for value, expected in (("haiku", "haiku"), ("claude-haiku-5-5", "haiku"),
                                ("claude-3-5-haiku-20241022", "haiku"),
                                ("claude-sonnet-4-5-20250929", "sonnet"),
                                ("claude-opus-5-5", "opus"), ("claude-fable-5-1", "fable"),
                                ("not-haiku", "unknown"), ("claude-haiku-test", "unknown"),
                                ("haiku-sonnet", "unknown"), (None, "unknown")):
            self.assertEqual(model_family(value), expected)
        self.emit(assistant(None, "sonnet", tool("a", "Agent", model="haiku"),
                            tool("b", "Agent", model="sonnet"), tool("c", "Agent", model="haiku"),
                            tool("d", "Agent")))
        self.emit(assistant("a", "claude-haiku-5-5"))
        self.emit(assistant("b", "claude-sonnet-5-5"))
        self.assertEqual(comparison(self.calls()["a"]), "MATCH")
        self.assertEqual(comparison(self.calls()["b"]), "MATCH")
        self.assertEqual(comparison(self.calls()["c"]), "UNKNOWN")
        self.emit(assistant("d", "claude-haiku-5-5"))
        self.assertEqual(comparison(self.calls()["d"]), "UNKNOWN")
        warnings = self.r.consume(assistant("a", "claude-sonnet-5-5"), self.now + 1)
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0][0], "ROUTING WARN")
        self.assertEqual(self.r.consume(assistant("a", "claude-sonnet-5-5"), self.now + 2), [])
        self.emit(assistant("a", "claude-haiku-5-5"))  # mismatch remains visible
        self.assertEqual(comparison(self.calls()["a"]), "MISMATCH")
        self.emit(assistant("e", "claude-sonnet-5-5"))  # observation before request
        warnings = self.r.consume(assistant(None, "sonnet", tool("e", "Agent", model="haiku")), self.now + 1)
        self.assertEqual(len(warnings), 1)
        self.emit(assistant(None, "sonnet", tool("e", "Agent", model="sonnet")))  # conflicting duplicate
        self.assertEqual(comparison(self.calls()["e"]), "UNKNOWN")
        self.emit(assistant("c", "unrecognized-model"))
        requested, observed, comparisons = distribution(self.calls().values())
        self.assertEqual(requested, {"haiku": 2, "sonnet": 1, "opus": 0, "fable": 0, "unknown": 2})
        self.assertEqual(observed, {"haiku": 2, "sonnet": 3, "opus": 0, "fable": 0, "unknown": 1})
        self.assertEqual(comparisons, {"MATCH": 1, "MISMATCH": 1, "UNKNOWN": 3})
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            (run / "progress.json").write_text(json.dumps({"agent_registry": self.r.data}))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                display(run, "NOT_RUNNING")
            self.assertIn("Model routing (family only): match=1 | mismatch=1 | unknown=3", out.getvalue())
            self.assertIn("routing=MISMATCH", out.getvalue())

    def test_dispatch_task_survives_progress_descriptions(self):
        self.emit(assistant(None, "sonnet", tool("a", "Agent", description="routine: #889 add a line", model="haiku")))
        self.emit(task("task_progress", "t", task_type="local_agent", tool_use_id="a", description="Running Commit locally"))
        self.assertEqual(self.calls()["a"]["description"], "Running Commit locally")
        self.assertEqual(self.calls()["a"]["task"], "routine: #889 add a line")

    def test_interleaved_workers_and_exact_tool_results(self):
        self.emit(assistant(None, "sonnet", tool("a", "Agent", description="Implement issue 1", model="haiku"),
                            tool("b", "Task", description="Review issue 2", model="sonnet")))
        self.assertEqual(self.calls()["a"]["state"], "STARTING")
        self.emit(assistant("a", "haiku", tool("read-a", "Read", file_path="PRIVATE_PATH")))
        self.emit(assistant("b", "sonnet", tool("bash-b", "Bash", description="Run tests", command="PRIVATE_COMMAND")))
        self.assertEqual(self.calls()["a"]["state"], "WAITING")
        self.emit({"type": "tool_progress", "tool_use_id": "bash-b", "tool_name": "Bash", "parent_tool_use_id": "b"})
        self.assertEqual(self.calls()["b"]["state"], "ACTIVE")
        self.emit(result("read-a"))
        self.assertEqual(self.calls()["a"]["state"], "ACTIVE")
        self.emit(result("a"))
        self.assertEqual(self.calls()["a"]["state"], "RETURNED")
        self.emit(assistant("a", "haiku"))
        self.assertEqual(self.calls()["a"]["state"], "RETURNED")
        self.assertEqual(self.r.data["brain"]["state"], "WAITING")
        self.emit(result("b", True))
        self.assertEqual(self.calls()["b"]["state"], "RETURN_ERROR")
        self.assertEqual(self.r.data["brain"]["state"], "ACTIVE")
        self.assertNotIn("PRIVATE_", json.dumps(self.r.data))

    def test_shell_heartbeat_is_not_a_new_invocation(self):
        self.emit(assistant(None, "sonnet", tool("a", "Agent", description="Implement", model="haiku")))
        self.emit(assistant("a", "haiku", tool("bash-a", "Bash", command="PRIVATE_COMMAND")))
        self.emit(assistant(None, "sonnet", tool("bash-brain", "Bash", command="PRIVATE_COMMAND")))
        for key in ("bash-a", "bash-brain"):
            beat = {"type": "tool_progress", "tool_use_id": key + "-heartbeat-0", "tool_name": "Bash",
                    "parent_tool_use_id": key, "heartbeat": True}
            self.emit(beat)
        self.assertEqual(list(self.calls()), ["a"])
        self.assertEqual(self.r.data["brain"]["state"], "ACTIVE")
        self.assertEqual(self.r.data["brain"]["last"], self.now)
        self.emit(result("bash-brain"))
        self.emit(beat)
        self.assertEqual(list(self.calls()), ["a"])

    def test_brain_stays_waiting_while_its_agent_reports(self):
        self.emit(assistant(None, "sonnet", tool("a", "Agent", description="Implement", model="haiku")))
        self.assertEqual(self.r.data["brain"]["state"], "WAITING")
        self.now += 500
        self.emit(assistant("a", "haiku", tool("bash-a", "Bash", command="PRIVATE_COMMAND")))
        self.assertEqual(self.r.data["brain"]["last"], self.now)
        self.now += 500
        self.emit({"type": "tool_progress", "tool_use_id": "bash-a-heartbeat-0", "tool_name": "Bash",
                   "parent_tool_use_id": "bash-a", "heartbeat": True})
        self.assertEqual((self.r.data["brain"]["state"], self.r.data["brain"]["last"]), ("WAITING", self.now))
        self.emit(result("a"))
        self.assertEqual(self.r.data["brain"]["state"], "ACTIVE")

    def test_tasks_join_only_by_id_and_resumed_runs(self):
        self.emit(assistant(None, "sonnet", tool("a", "Agent", description="Same")))
        self.emit(task("task_started", "t", run_id="01", task_type="local_agent", description="Same"))
        self.assertEqual(len([v for v in self.r.data["tasks"].values() if not v["call"]]), 1)
        self.emit(task("task_progress", "t", run_id="01", tool_use_id="a"))
        self.assertEqual(self.calls()["a"]["state"], "ACTIVE")
        self.assertEqual(len([v for v in self.r.data["tasks"].values() if not v["call"]]), 0)
        self.emit(task("task_notification", "t", run_id="01", status="completed"))
        self.emit(task("task_started", "t", run_id="02", task_type="local_agent", tool_use_id="b"))
        self.emit(task("task_notification", "t", run_id="01", status="failed"))
        self.assertEqual(self.calls()["a"]["state"], "COMPLETED")
        self.assertEqual(self.calls()["b"]["state"], "ACTIVE")
        self.emit(task("task_started", "shell", task_type="local_bash"))
        self.emit(task("task_started", "ambient", task_type="local_agent", ambient=True))
        self.assertEqual(len(self.r.data["tasks"]), 2)

    def test_retry_heartbeat_idle_and_stale(self):
        self.emit(assistant(None, "sonnet", tool("a", "Agent")))
        self.emit({"type": "tool_progress", "tool_name": "Agent", "parent_tool_use_id": "a",
                   "tool_use_id": "shared", "subagent_retry": {"error_category": "rate_limit"}})
        self.assertIn("rate limit", self.calls()["a"]["phase"])
        self.emit({"type": "tool_progress", "tool_name": "Agent", "parent_tool_use_id": "a", "heartbeat": True})
        self.assertEqual(self.calls()["a"]["state"], "WAITING")
        self.emit({"type": "tool_progress", "tool_name": "Agent", "parent_tool_use_id": "a"})
        self.assertEqual(self.calls()["a"]["state"], "ACTIVE")
        self.assertEqual(view_state(self.calls()["a"], "RUNNING", self.now + 121), "UNKNOWN")
        self.assertEqual(view_state(self.calls()["a"], "NOT_RUNNING", self.now), "UNKNOWN")
        self.emit({"type": "system", "subtype": "session_state_changed", "state": "idle"})
        self.assertEqual(self.r.data["brain"]["state"], "IDLE")
        self.emit({"type": "result", "subtype": "success"})
        self.assertEqual(self.r.data["brain"]["state"], "IDLE")
        self.emit({"type": "system", "subtype": "session_state_changed", "state": "running"})
        self.emit({"type": "result", "subtype": "success"})
        self.emit({"type": "system", "subtype": "session_state_changed", "state": "idle"})
        self.assertEqual(self.r.data["brain"]["state"], "IDLE")
        self.emit(result("late-request"))
        self.emit(assistant(None, "sonnet", tool("late-request", "Agent")))
        self.assertEqual(self.calls()["late-request"]["state"], "RETURNED")
        self.emit(task("task_started", "x", task_type="local_agent", tool_use_id="a"))
        self.emit(task("task_updated", "x", patch={"status": "idle"}))
        self.assertEqual(self.calls()["a"]["state"], "IDLE")
        self.emit({"type": "future", "subtype": {}})

    def test_legacy_and_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            run = state / "run.test"
            run.mkdir()
            (state / "current").write_text(run.name + "\n")
            (state / "control.lock").touch()
            (run / "slots").write_text("3\n")
            with (state / "run.lock").open("w") as lock:
                self.assertEqual(lifecycle(run), "NOT_RUNNING")
                fcntl.flock(lock, fcntl.LOCK_EX)
                self.assertEqual(lifecycle(run), "RUNNING")
                (run / "drain.request").touch()
                self.assertEqual(lifecycle(run), "DRAIN_REQUESTED")
                (run / "exit-code").write_text("0\n")
                self.assertEqual(lifecycle(run), "FINALIZING")
                (run / "outcome.json").write_text('{"outcome":"CHECKPOINT_RECORDED"}')
                self.assertEqual(lifecycle(run), "FINALIZED")
            (run / "progress.json").write_text(json.dumps({"tasks": {"a": {"kind": "local_agent", "status": "running", "updated": time.time()}}}))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                display(run, "NOT_RUNNING")
            self.assertIn("Legacy/missing", out.getvalue())
            self.assertIn("Last reported ACTIVE", out.getvalue())
            script = Path(__file__).resolve().parents[1] / "bin" / "appdev_agents.py"
            observed = subprocess.run([sys.executable, str(script), str(run), "--watch"], capture_output=True, text=True, timeout=5, check=True)
            self.assertIn("NOT_RUNNING", observed.stdout)


class MonitorSnapshotTests(unittest.TestCase):
    def test_throttled_snapshot_flushes_when_quiet_and_at_eof(self):
        script = Path(__file__).resolve().parents[1] / "bin" / "appdev_monitor.py"
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            progress = run / "progress.json"
            proc = subprocess.Popen([sys.executable, "-B", str(script), "stream", str(run)],
                                    stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
            assert proc.stdin is not None

            def line(event):
                proc.stdin.write((json.dumps(event) + "\n").encode())
                proc.stdin.flush()

            try:
                line({"type": "system", "subtype": "init", "model": "claude-sonnet-5-5"})  # urgent
                for _ in range(4):  # non-urgent burst inside one throttle interval
                    line(assistant(None, "claude-sonnet-5-5", {"type": "text", "text": "x"}))
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    # The periodic flusher publishes the burst while stdin is quiet.
                    if progress.exists() and json.loads(progress.read_text())["events"] == 5:
                        break
                    time.sleep(0.1)
                self.assertEqual(json.loads(progress.read_text())["events"], 5)
                line(assistant(None, "claude-sonnet-5-5", {"type": "text", "text": "y"}))
            finally:
                proc.stdin.close()
                self.assertEqual(proc.wait(timeout=10), 0)
            self.assertEqual(json.loads(progress.read_text())["events"], 6)  # final flush at EOF

    def test_final_report_saved_privately_and_not_repeated(self):
        script = Path(__file__).resolve().parents[1] / "bin" / "appdev_monitor.py"
        report = "## Terminal report\n\n- issue #1: done\n- issue #2: blocked\n"
        cases = [
            (report, "Final report is the Brain message above; full text: final-report.md"),
            ("Different summary\n" + "x" * 2000, "(truncated; full text: final-report.md)"),
            ("", "No report text in the result event; saved the Brain's last message to final-report.md"),
        ]
        for result, expected in cases:
            with self.subTest(expected=expected), tempfile.TemporaryDirectory() as temp:
                run = Path(temp)
                events = [{"type": "system", "subtype": "init", "model": "claude-sonnet-5-5"},
                          assistant(None, "claude-sonnet-5-5", {"type": "text", "text": report}),
                          {"type": "result", "subtype": "success", "result": result}]
                data = "".join(json.dumps(e) + "\n" for e in events).encode()
                done = subprocess.run([sys.executable, "-B", str(script), "stream", str(run)],
                                      input=data, capture_output=True, timeout=20)
                self.assertEqual(done.returncode, 0, done.stderr)
                log = (run / "activity.log").read_text()
                self.assertIn(expected, log)
                self.assertEqual(log.count("issue #1: done"), 1)  # shown once, by the Brain line
                saved = run / "final-report.md"
                kept = result or report
                self.assertEqual(saved.read_text(), kept if kept.endswith("\n") else kept + "\n")
                self.assertEqual(saved.stat().st_mode & 0o777, 0o600)
                summary = subprocess.run([sys.executable, "-B", str(script), "summary", str(run)],
                                         capture_output=True, text=True, timeout=20)
                self.assertIn("Final report: " + str(saved), summary.stdout)

    def test_short_follow_up_keeps_the_earlier_report(self):
        script = Path(__file__).resolve().parents[1] / "bin" / "appdev_monitor.py"
        report = "## Terminal report\n\n- issue #1: done\n- issue #2: blocked\n"
        follow_up = "Nothing has changed."
        brain = lambda text: assistant(None, "claude-sonnet-5-5", {"type": "text", "text": text})
        feedback = {"type": "user", "isSynthetic": True, "parent_tool_use_id": None,
                    "message": {"content": [{"type": "text", "text": "Stop hook feedback:\nmet"}]}}
        result = lambda text: {"type": "result", "subtype": "success", "result": text}
        streams = {
            "completion check": [brain(report), feedback, brain(follow_up), result(follow_up)],
            "empty result": [brain(report), feedback, brain(follow_up), result("")],
            "second result": [brain(report), result(report), brain(follow_up), result(follow_up)],
        }
        for name, events in streams.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as temp:
                run = Path(temp)
                data = "".join(json.dumps(e) + "\n" for e in events).encode()
                done = subprocess.run([sys.executable, "-B", str(script), "stream", str(run)],
                                      input=data, capture_output=True, timeout=20)
                self.assertEqual(done.returncode, 0, done.stderr)
                saved = (run / "final-report.md").read_text()
                self.assertTrue(saved.startswith(follow_up), saved)
                self.assertEqual(saved.count("issue #2: blocked"), 1)
                self.assertIn("longer earlier report is kept", (run / "activity.log").read_text())

    def test_error_ending_keeps_the_real_report_first(self):
        script = Path(__file__).resolve().parents[1] / "bin" / "appdev_monitor.py"
        report = "## Terminal report\n\n- issue #1: done\n- issue #2: blocked\n"
        error = "API Error: Can't reach the API server (EAI_AGAIN)"
        brain = lambda text: assistant(None, "claude-sonnet-5-5", {"type": "text", "text": text})
        feedback = {"type": "user", "isSynthetic": True, "parent_tool_use_id": None,
                    "message": {"content": [{"type": "text", "text": "Stop hook feedback:\nnot met"}]}}
        failed = {"type": "result", "subtype": "success", "is_error": True, "result": error}
        for events, expected_start in (([brain(report), feedback, brain(error), failed], "**This session ended on an error"),
                                       ([brain(error), failed], error)):
            with self.subTest(expected_start=expected_start), tempfile.TemporaryDirectory() as temp:
                run = Path(temp)
                data = "".join(json.dumps(e) + "\n" for e in events).encode()
                done = subprocess.run([sys.executable, "-B", str(script), "stream", str(run)],
                                      input=data, capture_output=True, timeout=20)
                self.assertEqual(done.returncode, 0, done.stderr)
                saved = (run / "final-report.md").read_text()
                self.assertTrue(saved.startswith(expected_start), saved)
                self.assertIn(error, saved)
                progress = json.loads((run / "progress.json").read_text())
                self.assertTrue(progress["api_error"] and progress["api_transient"])
                self.assertIn(error, (run / "activity.log").read_text())

    def test_a_login_error_is_not_transient(self):
        script = Path(__file__).resolve().parents[1] / "bin" / "appdev_monitor.py"
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            data = json.dumps({"type": "result", "subtype": "success", "is_error": True,
                               "result": "API Error: 401 authentication_error"}) + "\n"
            subprocess.run([sys.executable, "-B", str(script), "stream", str(run)],
                           input=data.encode(), capture_output=True, timeout=20, check=True)
            progress = json.loads((run / "progress.json").read_text())
            self.assertEqual((progress["api_error"], progress["api_transient"]), (True, False))

    def test_usage_limit_and_status_only_api_endings(self):
        script = Path(__file__).resolve().parents[1] / "bin" / "appdev_monitor.py"
        limit = {"type": "result", "subtype": "success", "is_error": True, "terminal_reason": "api_error",
                 "api_error_status": 429, "result": "You've hit your weekly limit \u00b7 resets 5am (Europe/Rome)"}
        cases = ((limit, (True, True, False)),
                 (dict(limit, result="API Error: 429 rate_limit_error"), (True, False, False)),
                 ({"type": "result", "subtype": "success", "is_error": True, "terminal_reason": "api_error",
                   "result": "Request timed out"}, (True, False, True)),
                 ({"type": "result", "subtype": "success", "is_error": True, "result": "hit your limit of patience"},
                  (False, False, False)))
        for event, expected in cases:
            with self.subTest(event=event["result"]), tempfile.TemporaryDirectory() as temp:
                run = Path(temp)
                subprocess.run([sys.executable, "-B", str(script), "stream", str(run)],
                               input=(json.dumps(event) + "\n").encode(), capture_output=True, timeout=20, check=True)
                progress = json.loads((run / "progress.json").read_text())
                self.assertEqual((progress["api_error"], progress["usage_limit"], progress["api_transient"]), expected)

    def test_unpaired_surrogate_does_not_end_the_monitor(self):
        script = Path(__file__).resolve().parents[1] / "bin" / "appdev_monitor.py"
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            data = (json.dumps({"type": "result", "subtype": "success", "result": "cut \ud83d"}) + "\n").encode()
            done = subprocess.run([sys.executable, "-B", str(script), "stream", str(run)],
                                  input=data, capture_output=True, timeout=20)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual((run / "final-report.md").read_text(), "cut ?\n")
            self.assertEqual(json.loads((run / "progress.json").read_text())["events"], 1)

    def test_repeated_terminal_task_report_is_shown_once(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
        from appdev_monitor import Observer
        observer = Observer()
        base = {"type": "system", "task_id": "t1", "description": "Run tests", "task_type": "local_agent"}
        shown = []
        for subtype, status in (("task_started", None), ("task_updated", "completed"),
                                ("task_notification", "completed"), ("task_updated", "failed")):
            event = dict(base, subtype=subtype, **({"status": status} if status else {}))
            shown += [m for role, m in observer.consume(event) if role == "TASK"]
        self.assertEqual([m.split(":", 1)[0] for m in shown], ["running", "completed", "failed"])
        self.assertEqual(observer.data["events"], 4)  # every event still counted


if __name__ == "__main__":
    unittest.main()
