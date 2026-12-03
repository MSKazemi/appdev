#!/usr/bin/env python3
"""Offline tests for the read-only branch and retro reports."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

LAUNCHER = Path(__file__).resolve().parents[1] / "bin/appdev"
ENV = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", PYTHONDONTWRITEBYTECODE="1",
           GIT_AUTHOR_NAME="Test", GIT_AUTHOR_EMAIL="test@example.invalid",
           GIT_COMMITTER_NAME="Test", GIT_COMMITTER_EMAIL="test@example.invalid")


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="appdev report ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "root"
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.root)], check=True, env=ENV)
        self.commit("file", "base\n")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True,
                              text=True, env=ENV).stdout

    def commit(self, name, text):
        (self.root / name).write_text(text)
        self.git("add", name)
        self.git("commit", "-q", "-m", name)

    def appdev(self, *args):
        done = subprocess.run(["bash", str(LAUNCHER), *args], cwd=self.root, capture_output=True, text=True, env=ENV)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def objects(self):
        return sorted(str(p) for p in (self.root / ".git/objects").rglob("*"))

    def test_branches_reports_without_changing_the_repository(self):
        for name, path, text in (("clean", "other", "new\n"), ("clash", "file", "theirs\n")):
            self.git("switch", "-q", "-c", name, "main")
            self.commit(path, text)
        self.git("switch", "-q", "main")
        self.commit("file", "ours\n")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        run = self.root / ".git/appdev/run.one"
        run.mkdir(parents=True)
        (run / "checkpoint.json").write_text(json.dumps({"note": "clean passed targeted tests; other things"}))
        before = self.objects(), self.git("for-each-ref"), self.git("status", "--porcelain")
        out = self.appdev("branches")
        self.assertEqual(before, (self.objects(), self.git("for-each-ref"), self.git("status", "--porcelain")))
        self.assertIn("2 branch(es).", out)
        self.assertIn("conflicts with origin/main", out)
        self.assertIn("merges cleanly", out)
        self.assertIn("checkpoint claim (run.one, not verification): clean passed targeted tests", out)

    def test_retro_counts_friction_and_replays_refusals(self):
        run = self.root / ".git/appdev/run.one"
        run.mkdir(parents=True)
        (run / "config.json").write_text(json.dumps({"publication": "local"}))
        rows = []
        for key, name, args, error in (
                ("a", "Bash", {"command": "tmux ls"}, "PreToolUse:Bash hook error: Do not launch separate sessions or detached jobs"),
                ("b", "Bash", {"command": "git push SECRET"}, "PreToolUse:Bash hook error: Local-only run"),
                ("c", "Write", {"content": "SECRET"}, "Permission to use Write has been denied because SECRET"),
                ("d", "Bash", {"command": "x"}, "appdev: another local test still holds the lock after 480 s")):
            rows.append({"message": {"content": [{"type": "tool_use", "id": key, "name": name, "input": args}]}})
            rows.append({"message": {"content": [{"type": "tool_result", "tool_use_id": key, "is_error": True, "content": error}]}})
        rows.append({"message": {"content": [{"type": "tool_use", "id": "e", "name": "Agent", "input": {"prompt": "SECRET"}}]}})
        (run / "events.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows) + "broken\n")
        (self.root / ".git/appdev/run.empty").mkdir()
        out = self.appdev("retro")
        for expected in ("detached jobs [now admitted]", "Local-only run [still refused]", "permission denials: Write: 1",
                         "test lock waits that gave up: 1", "agent calls without a result: 1", "Totals over 2 run(s)"):
            self.assertIn(expected, out)
        self.assertNotIn("SECRET", out)
        self.assertIn("Totals over 1 run(s)", self.appdev("retro", "--runs", "1"))


if __name__ == "__main__":
    unittest.main()
