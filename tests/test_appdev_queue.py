#!/usr/bin/env python3
"""Queue stop and reboot-recovery rules, driven with a fake launcher."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

os.environ["GIT_CONFIG_GLOBAL"] = os.devnull
os.environ["GIT_CONFIG_NOSYSTEM"] = "1"
SCRIPT = Path(__file__).resolve().parents[1] / "bin/appdev_queue.py"
FAKE = """#!/usr/bin/env python3
import json, os, pathlib, sys
state = pathlib.Path(os.environ["FAKE_STATE"])
with open(state / "calls", "a") as log:
    log.write(" ".join(sys.argv[1:]) + "\\n")
count = len((state / "calls").read_text().splitlines())
plan = os.environ["FAKE_PLAN"].split(",")
reason = plan[min(count, len(plan)) - 1]
run = state / f"run.{count}"
run.mkdir()
(run / "queue-id").write_text(os.environ["APPDEV_QUEUED"])
(state / "current").write_text(run.name)
outcome = "RECOVERY_REQUIRED" if reason == "bad" else "CHECKPOINT_RECORDED"
(run / "outcome.json").write_text(json.dumps({"outcome": outcome, "checkpoint_reason": reason}))
"""


class QueueTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="appdev queue ")
        self.addCleanup(temp.cleanup)
        top = Path(temp.name)
        self.root, self.state = top / "app", top / "state"
        self.state.mkdir()
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        self.launcher = top / "appdev"
        self.launcher.write_text(FAKE)
        self.launcher.chmod(0o755)
        self.boot = top / "boot"
        self.boot.write_text("one")

    def queue(self, action, *rest, plan="finished", minimum="0"):
        env = dict(os.environ, FAKE_STATE=str(self.state), FAKE_PLAN=plan,
                   APPDEV_BOOT_ID_FILE=str(self.boot), APPDEV_QUEUE_MIN_SECONDS=minimum)
        return subprocess.run([sys.executable, "-B", str(SCRIPT), action, str(self.state), str(self.root),
                               str(self.launcher), *rest], env=env, capture_output=True, text=True, timeout=60)

    def add(self, reboot="0"):
        until = time.strftime("%Y-%m-%d %H:%M", time.localtime(time.time() + 3 * 3600 + 120))
        done = self.queue("add", until, reboot, "start", "2")
        self.assertEqual(done.returncode, 0, done.stderr)

    def calls(self):
        path = self.state / "calls"
        return path.read_text().splitlines() if path.exists() else []

    def interrupted(self, owned=True):
        """As left by a power cut during a run."""
        data = json.loads((self.state / "queue.json").read_text())
        data.update(state="running", boot_id="one", run_before="")
        (self.state / "queue.json").write_text(json.dumps(data))
        (self.state / "run.cut").mkdir(exist_ok=True)
        (self.state / "run.cut/queue-id").write_text(data["id"] if owned else "someone-else")
        (self.state / "current").write_text("run.cut")

    def test_repeats_until_a_run_needs_a_person(self):
        self.add()
        done = self.queue("run", plan="finished,finished,bad")
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertEqual(self.calls(), ["start 2 --unattended --hours=3"] * 3)
        self.assertEqual(self.queue("run").returncode, 0)  # stays stopped
        self.assertEqual(len(self.calls()), 3)

    def test_blocked_and_short_runs_end_the_queue(self):
        self.add()
        self.assertIn("blocked", self.queue("run", plan="blocked").stdout)
        self.add()
        self.assertIn("short run", self.queue("run", minimum="600").stdout)
        self.assertEqual(len(self.calls()), 2)

    def test_interruption_waits_unless_opted_in_and_rebooted(self):
        for reboot, boot, expected in (("0", "two", "not enabled"), ("1", "one", "did not reboot")):
            self.add(reboot)
            self.interrupted()
            self.boot.write_text(boot)
            done = self.queue("run")
            self.assertEqual(done.returncode, 1)
            self.assertIn(expected, done.stdout)
        self.assertEqual(self.calls(), [])

    def test_a_process_in_the_checkout_prevents_recovery(self):
        self.add("1")
        self.interrupted()
        self.boot.write_text("two")
        other = subprocess.Popen(["sleep", "30"], cwd=self.root)
        self.addCleanup(other.wait)
        self.addCleanup(other.kill)
        self.assertIn("processes are working", self.queue("run").stdout)
        self.assertEqual(self.calls(), [])

    def test_recovers_once_after_a_reboot(self):
        self.add("1")
        self.interrupted()
        self.boot.write_text("two")
        done = self.queue("run", plan="finished,blocked")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual([x.endswith("--recover") for x in self.calls()], [True, False])
        data = json.loads((self.state / "queue.json").read_text())
        data.update(state="running", boot_id="two", run_before="")
        (self.state / "queue.json").write_text(json.dumps(data))
        (self.state / "current").write_text("run.cut")
        self.boot.write_text("three")
        self.assertIn("already recovered once", self.queue("run").stdout)

    def test_a_foreign_run_is_never_recovered(self):
        self.add("1")
        self.interrupted(owned=False)
        self.boot.write_text("two")
        self.assertIn("not started by this queue", self.queue("run").stdout)
        self.assertEqual(self.calls(), [])

    def test_a_recorded_ending_still_applies_after_an_interruption(self):
        for outcome, expected in (({"outcome": "CHECKPOINT_RECORDED", "checkpoint_reason": "blocked"}, "blocked"),
                                  ({"outcome": "RECOVERY_REQUIRED"}, "not verified"),
                                  ({"outcome": "CHECKPOINT_RECORDED", "checkpoint_reason": "finished"}, "short run")):
            self.add("1")
            self.interrupted()
            (self.state / "run.cut/outcome.json").write_text(json.dumps(dict(outcome, time=0)))
            self.assertIn(expected, self.queue("run", minimum="600").stdout)
        self.assertEqual(self.calls(), [])

    def test_a_stop_marker_starts_nothing(self):
        self.add()
        (self.state / "queue.stop").touch()
        self.assertIn("operator stop", self.queue("run").stdout)
        self.assertEqual(self.calls(), [])


if __name__ == "__main__":
    unittest.main()
