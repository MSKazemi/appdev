#!/usr/bin/env python3
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

os.environ["GIT_CONFIG_GLOBAL"] = os.devnull
os.environ["GIT_CONFIG_NOSYSTEM"] = "1"
BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "bin"))
import appdev_dashboard as D


class DashboardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="appdev dashboard ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "app"
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.root)], check=True)
        self.commit("initial")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("switch", "-q", "-c", "fix/12-thing")
        self.commit("work")
        self.git("switch", "-q", "main")
        self.run_dir = self.root / ".git/appdev/run.test"
        self.run_dir.mkdir(parents=True)
        (self.run_dir.parent / "current").write_text("run.test\n")
        for name in ("control.lock", "run.lock"):
            (self.run_dir.parent / name).touch()
        self.save("config.json", {"publication": "local", "issues": [12, 1]})

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True, text=True)

    def commit(self, message):
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-q", "--allow-empty", "-m", message)

    def save(self, name, data):
        (self.run_dir / name).write_text(json.dumps(data))

    def test_unmerged_branches_and_unknown_stages(self):
        local = D.branches(self.root)
        self.assertEqual([(b["name"], b["ahead"], b["where"]) for b in local], [("fix/12-thing", "1", "local only")])
        first, second = D.issue_rows([12, 1], local, None)
        self.assertEqual(first["prepared"], "fix/12-thing")
        self.assertEqual(second["prepared"], "no branch found")  # 1 is not part of 12
        self.assertEqual((first["pr"], first["merged"], first["closed"]), ("unknown",) * 3)

    def test_github_stages_and_unavailable_queries(self):
        pulls = [{"number": 30, "state": "MERGED", "title": "x", "headRefName": "fix/12-thing",
                  "statusCheckRollup": [{"conclusion": "SUCCESS"}]}]
        def fake(root, *argv):
            if argv[1:3] == ("pr", "view"):
                return json.dumps({"statusCheckRollup": pulls[0]["statusCheckRollup"]})
            return json.dumps(pulls if argv[1] == "pr" else {"state": "CLOSED", "title": "T"})
        with mock.patch.object(D, "command", fake):
            row = D.issue_rows([12], [], D.github(self.root, [12]))[0]
        self.assertEqual((row["pr"], row["ci"], row["merged"], row["closed"]), ("#30 merged", "passed", "yes", "yes"))
        with mock.patch.object(D, "command", lambda *a: None):
            row = D.issue_rows([12], None, D.github(self.root, [12]))[0]
        self.assertEqual(set(row[k] for k in ("prepared", "pr", "ci", "merged", "closed")), {"unknown"})
        self.assertEqual(D.checks_state([{"conclusion": "SUCCESS"}, {"status": "IN_PROGRESS"}]), "pending")
        self.assertEqual(D.checks_state([{"conclusion": "SKIPPED"}]), "none passed")

    def test_gh_is_pinned_to_origin(self):
        self.assertIsNone(D.command(self.root, "gh", "issue", "list"))  # no origin: unavailable
        self.git("remote", "add", "origin", "git@github.com:me/fork.git")
        self.git("remote", "add", "upstream", "https://github.com/up/stream")
        self.assertEqual(D.origin_repository(self.root), "github.com/me/fork")
        real = subprocess.run
        seen = {}
        def fake(argv, **kwargs):
            if argv[0] != "gh":
                return real(argv, **kwargs)
            seen.update(kwargs["env"])
            return subprocess.CompletedProcess(argv, 0, b"[]", b"")
        with mock.patch.object(D.subprocess, "run", fake):
            D.command(self.root, "gh", "issue", "list")
        self.assertEqual(seen["GH_REPO"], "github.com/me/fork")

    def test_odd_subjects_and_missing_sources(self):
        self.commit("odd\u2028subject\x0cline")
        subjects = [c["subject"] for c in D.commits(self.root, D.dt.date.today())]
        self.assertTrue(any(x.startswith("odd") for x in subjects), subjects)
        self.assertEqual(len(subjects), 3)
        repo = {"open": [{"number": 99}], "pulls": None}
        self.assertIsNone(D.ongoing([], False, [], repo))
        self.assertIsNone(D.ongoing([], False, None, dict(repo, pulls=[])))
        self.assertEqual(len(D.ongoing([99], True, [], repo)), 1)

    def test_carriage_return_in_a_subject_is_not_a_new_record(self):
        self.commit("fix\rsecond")
        subjects = [c["subject"] for c in D.commits(self.root, D.dt.date.today())]
        self.assertIn("fix\rsecond", subjects)

    def test_watch_survives_a_briefly_unknown_state(self):
        states = iter(["UNKNOWN", "RUNNING", "UNKNOWN", "FINALIZED"])
        with mock.patch.object(D, "lifecycle", lambda run: next(states)), mock.patch.object(D.time, "sleep"), \
                mock.patch.object(sys, "argv", ["x", str(self.root), str(self.run_dir), "--watch"]), \
                mock.patch("builtins.print"):
            self.assertEqual(D.main(), 0)
        self.assertIn("FINALIZED", (self.run_dir.parent / "dashboard.html").read_text())
        self.assertRaises(StopIteration, next, states)

    def test_agents_now_and_run_facts(self):
        self.save("progress.json", {"last_activity": 1000, "agent_registry": {"version": 1,
            "brain": {"state": "WAITING", "first": 900, "last": 1000},
            "calls": {"a": {"state": "ACTIVE", "model": "claude-haiku-5-5", "description": "doing", "first": 950, "last": 1000},
                      "b": {"state": "RETURNED", "description": "done"}}}})
        page = D.render(self.root, self.run_dir, "RUNNING", now=1030)
        self.assertIn("Agents now (2)", page)
        self.assertIn("1 workers finished", page)
        self.assertIn("1m 20s", page)
        self.assertIn("local: nothing is published", page)
        self.assertNotIn("No event for", page)
        quiet = D.render(self.root, self.run_dir, "RUNNING", now=5000)
        self.assertIn("No event for 1h 6m", quiet)
        self.assertIn("UNKNOWN", quiet)
        self.assertIn("Agents now (0)", D.render(self.root, self.run_dir, "FINALIZED", now=1030))

    def test_repository_day_view(self):
        now = D.dt.datetime.now().astimezone().replace(hour=12)
        stamp = lambda delta: (now - D.dt.timedelta(days=delta)).isoformat()
        issue = lambda n, **k: dict({"number": n, "title": f"T{n}", "createdAt": stamp(9),
                                     "url": f"https://github.com/o/r/issues/{n}"}, **k)
        repo = {"open": [issue(12), issue(1), issue(7, createdAt=stamp(0), url="javascript:x")],
                "closed": [issue(3, closedAt=stamp(0), stateReason="COMPLETED"), issue(4, closedAt=stamp(2))],
                "pulls": [{"number": 9, "title": "bump 1.0.1", "headRefName": "dependabot/x-1.0.1-a1"}],
                "activity": [{"activity_type": "push", "timestamp": stamp(0), "ref": "refs/heads/main"},
                             {"activity_type": "pr_merge", "timestamp": stamp(3)}]}
        self.assertEqual([r["number"] for r in D.ongoing([], False, D.branches(self.root), repo)], [12])
        self.assertFalse(D.mentions("integration/appdev-2026-12-01", 12))
        self.assertEqual(D.title_issues("docs: record how PR #327 counts (#388, #12)"), {388, 12})
        page = D.render(self.root, self.run_dir, "RUNNING", repo=repo, now=now.timestamp())
        for expected in ("Issues closed today (1)", "Issues opened today (1)", "Pushes today (1)",
                         "PR merges today (0)", "All open issues (3)", 'href="https://github.com/o/r/issues/3"'):
            self.assertIn(expected, page)
        self.assertNotIn("javascript:", page)
        failed = D.render(self.root, self.run_dir, "RUNNING", repo=dict.fromkeys(repo), now=now.timestamp())
        self.assertIn("<strong>unknown</strong>Closed today", failed)
        self.assertNotIn("Issues closed today (0)", failed)
        self.assertEqual([c["where"] for c in D.commits(self.root, D.dt.date.today())].count("local only"), 1)

    def conflicting_branch(self):
        (self.root / "a.txt").write_text("base\n")
        self.git("add", "a.txt")
        self.commit("base")
        self.git("switch", "-q", "-c", "fix/7-clash")
        (self.root / "a.txt").write_text("branch\n")
        self.commit_all("clash")
        self.git("switch", "-q", "-c", "integration/appdev-2026-12-01")
        self.commit("combine")
        self.git("switch", "-q", "main")
        (self.root / "a.txt").write_text("main\n")
        self.commit_all("main moves")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")

    def commit_all(self, message):
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qam", message)

    def test_views_needs_and_evidence(self):
        self.conflicting_branch()
        clash = self.git("rev-parse", "fix/7-clash").stdout.strip()
        repo = {"open": [{"number": 12, "title": "Twelve"}, {"number": 7, "title": "Seven"}], "closed": [], "activity": [],
                "pulls": [{"number": 40, "title": "fix #12", "headRefName": "fix/12-thing", "headRefOid": "0" * 40},
                          {"number": 41, "title": "other", "headRefName": "feat/99-x", "isDraft": False}],
                "details": {40: {"checks": "failed", "review": "none"}, 41: {"checks": "passed", "review": "none"}}}
        self.save("checkpoint.json", {"note": f"fix/7-clash {clash[:8]} reviewed; integration/appdev-2026-12-01b passed"})
        data = {}
        page = D.render(self.root, self.run_dir, "RUNNING", repo=repo, github_age=30, data=data, now=D.time.time())
        for view in ("overview", "board", "branches", "runs"):
            self.assertIn(f"<section class=view id={view}>", page)
        self.assertIn("GitHub read 30s ago", page)
        kinds = {n["kind"]: n for n in data["needs"]}
        self.assertEqual(kinds["Conflict"]["title"], "fix/7-clash conflicts with origin/main")  # integration branch skipped
        self.assertIn("PR #40", kinds["Failing check"]["title"])
        self.assertIn("PR #41", kinds["Review"]["title"])
        self.assertIn("differs from PR #40", kinds["Diverged"]["title"])
        order = [n["problem"] for n in data["needs"]]
        self.assertEqual(order, sorted(order, reverse=True))  # problems first
        self.assertTrue(all(n["evidence"] in D.EVIDENCE for n in data["needs"]))
        board = data["board"]
        self.assertEqual([c["issue"] for c in board["PR open"]], [12, 99])
        self.assertEqual([c["issue"] for c in board["Prepared locally"]], [7])
        self.assertEqual([b["evidence"] for b in board["Prepared locally"][0]["badges"]], ["Verified", "Claimed"])
        self.assertEqual(board["Queued in this run"][0]["issue"], 1)
        self.save("progress.json", {"agent_registry": {"version": 1, "calls": {"w": {
            "state": "ACTIVE", "task": "routine: #7 resolve the clash", "description": "Running Commit locally"}}}})
        working = {}
        D.render(self.root, self.run_dir, "RUNNING", repo=repo, data=working, now=D.time.time())
        self.assertEqual([c["issue"] for c in working["board"]["In progress"]], [7])
        self.assertEqual(working["agents_now"][0][3], "routine: #7 resolve the clash")
        rows = {r["name"]: r for r in data["branches"]}
        self.assertIsNone(rows["integration/appdev-2026-12-01"]["claim"])  # the 01b claim is another branch
        self.assertEqual((rows["fix/7-clash"]["pr"], rows["fix/7-clash"]["checks"]), (None, "-"))
        offline = {}
        D.render(self.root, self.run_dir, "RUNNING", data=offline)
        self.assertEqual(offline["branches"][0]["pr"], "unknown")
        self.assertNotIn("Review", {n["kind"] for n in offline["needs"]})

    def test_runs_view_reads_finished_runs(self):
        old = self.run_dir.parent / "run.old"
        old.mkdir()
        (old / "config.json").write_text(json.dumps({"publication": "publish", "issues": [5]}))
        (old / "outcome.json").write_text(json.dumps({"outcome": "RECOVERY_REQUIRED", "reasons": ["API error"]}))
        (old / "final-report.md").write_text("report")
        refused = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t", "is_error": True,
                                                            "content": "Command timed out after 2m"}]}}
        (old / "events.jsonl").write_text(json.dumps(refused) + "\n" + json.dumps(
            {"type": "result", "duration_ms": 125000, "total_cost_usd": 2.5}) + "\n")
        os.utime(old, (1, 1))
        rows, friction = D.run_rows(self.run_dir.parent, self.run_dir, True)
        self.assertEqual([r["run"] for r in rows], ["run.test", "run.old"])
        self.assertEqual(rows[0]["outcome"], "running")
        first = rows[1]
        self.assertEqual((first["outcome"], first["why"], first["duration"], first["cost"], first["mode"]),
                         ("RECOVERY_REQUIRED", "API error", "2m 5s", "$2.50", "publish · #5"))
        self.assertTrue(first["report"].startswith("file://"))
        self.assertEqual(friction["command timeouts"], 1)

    def test_lock_holder_only_while_the_lock_is_open(self):
        state = self.run_dir.parent
        (state / "test.lock").touch()
        holder = subprocess.Popen(["bash", "-c", 'exec 7<"$1"; sleep 30', "x", str(state / "test.lock")])
        self.addCleanup(holder.kill)
        (state / "test.holder").write_text(f"{holder.pid}\n100\nrun.test\n/x\npytest -q \n")
        for _ in range(50):
            if os.path.exists(f"/proc/{holder.pid}/fd/7"):
                break
            D.time.sleep(0.05)
        self.assertEqual(D.lock_holder(state), {"pid": holder.pid, "started": 100, "run": "run.test", "command": "pytest -q"})
        self.assertIn("Test lock held", D.render(self.root, self.run_dir, "RUNNING", now=160))
        holder.kill()
        holder.wait()
        self.assertIsNone(D.lock_holder(state))

    def test_json_is_written_privately_beside_the_page(self):
        with mock.patch.object(D, "lifecycle", lambda run: "FINALIZED"), \
                mock.patch.object(sys, "argv", ["x", str(self.root), str(self.run_dir)]), mock.patch("builtins.print"):
            self.assertEqual(D.main(), 0)
        target = self.run_dir.parent / "dashboard.json"
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
        data = json.loads(target.read_text())
        self.assertEqual((data["state"], data["branches"][0]["name"]), ("FINALIZED", "fix/12-thing"))

    def test_page_escapes_content_and_is_private(self):
        self.save("progress.json", {"tool_calls": 3, "tool_errors": 1, "agent_registry": {"version": 1, "calls": {
            "a": {"state": "RETURNED", "model": "claude-haiku-5-5", "requested_model": "haiku",
                  "description": "<script>alert(1)</script>"}}}})
        self.save("outcome.json", {"outcome": "RECOVERY_REQUIRED", "reasons": ["stale <b>"]})
        (self.run_dir / "events.jsonl").write_text('{"type":"result","total_cost_usd":1.5}\nnot json "result"\n')
        (self.run_dir / "activity.log").write_text("[10:00:00] [TASK] running: one\n[10:00:01] [BRAIN] PRIVATE\n")
        (self.run_dir / "final-report.md").write_text("done <img src=x>")
        done = subprocess.run(["bash", str(BASE / "bin/appdev"), "--repo", str(self.root), "dashboard"],
                              capture_output=True, text=True, check=True)
        target = self.run_dir.parent / "dashboard.html"
        self.assertIn(target.as_uri(), done.stdout)
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
        page = target.read_text()
        for expected in ("NOT_RUNNING", "Recovery required", "$1.50", "running: one", "fix/12-thing", "&lt;script&gt;"):
            self.assertIn(expected, page)
        for forbidden in ("<script>", "<img", "<b>", "PRIVATE", "http-equiv=refresh"):
            self.assertNotIn(forbidden, page)
        self.assertIn("http-equiv=refresh", D.render(self.root, self.run_dir, "RUNNING", refresh=True))


if __name__ == "__main__":
    unittest.main()
