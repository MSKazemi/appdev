#!/usr/bin/env python3
"""Offline tests of branch cleanup against a local bare origin and a fake gh."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

os.environ["GIT_CONFIG_GLOBAL"] = os.devnull
os.environ["GIT_CONFIG_NOSYSTEM"] = "1"
BASE = Path(__file__).resolve().parents[1]
SCRIPT = BASE / "bin/appdev_clean.py"


class CleanTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="appdev clean ")
        self.addCleanup(temp.cleanup)
        self.top = Path(temp.name)
        self.origin = self.top / "origin.git"
        self.root = self.top / "app"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.origin)], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.root)], check=True)
        # A GitHub-shaped SSH origin, served from the local bare repo by a fake ssh.
        ssh = self.top / "ssh"
        ssh.write_text('#!/bin/sh\nfor a; do last=$a; done\nexec ${last%% *} "$FAKE_ORIGIN"\n')
        ssh.chmod(0o755)
        patch = mock.patch.dict(os.environ, {"GIT_SSH": str(ssh), "GIT_SSH_VARIANT": "ssh", "FAKE_ORIGIN": str(self.origin)})
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("GIT_SSH_COMMAND", None)
        self.git("remote", "add", "origin", "git@github.com:example/test-app.git")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.commit("base", "base.txt")
        fake = self.top / "fake"
        fake.mkdir()
        (fake / "gh").write_text('#!/bin/sh\n[ -z "$FAKE_GH_FAIL" ] || exit 1\ncase "$*" in "repo view github.com/example/test-app "*) echo "{\\"isFork\\":${FAKE_FORK:-false},\\"nameWithOwner\\":\\"example/test-app\\"}" ;; "repo view"*) echo "{\\"isFork\\":false,\\"nameWithOwner\\":\\"upstream/test-app\\"}" ;; *"state merged"*) cat "$FAKE_MERGED" ;; *) cat "$FAKE_PULLS" ;; esac\n')
        (fake / "gh").chmod(0o755)
        self.pulls = self.top / "pulls.json"
        self.pulls.write_text("[]")
        self.merged_pulls = self.top / "merged.json"
        self.merged_pulls.write_text("[]")
        self.env = dict(os.environ, PATH=f"{fake}:{os.environ['PATH']}", FAKE_PULLS=str(self.pulls),
                        FAKE_MERGED=str(self.merged_pulls))
        for name in ("merged", "squashed", "unmerged", "in-pr", "release/1.0"):
            self.git("checkout", "-q", "-b", name, "main")
            if name != "release/1.0":
                self.commit(name, f"{name}.txt")
            self.git("push", "-q", "origin", name)
            self.git("checkout", "-q", "main")
        for name in ("merged", "in-pr"):
            self.git("merge", "-q", "--no-ff", name, "-m", f"merge {name}")
        self.git("merge", "-q", "--squash", "squashed")
        self.git("commit", "-q", "-m", "squash")
        self.commit("later", "later.txt")
        self.git("push", "-q", "origin", "main")
        self.pulls.write_text('[{"headRefName":"in-pr","baseRefName":"main"}]')

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True, text=True).stdout

    def commit(self, message, name):
        (self.root / name).write_text(message + "\n")
        self.git("add", name)
        self.git("commit", "-q", "-m", message)

    def clean(self, *flags, ok=True, **env):
        done = subprocess.run([sys.executable, "-B", str(SCRIPT), str(self.root), *flags],
                              capture_output=True, text=True, env=dict(self.env, **env))
        self.assertEqual(done.returncode == 0, ok, done.stdout + done.stderr)
        return done.stdout

    def branches(self, where="refs/heads"):
        return set(self.git("for-each-ref", "--format=%(refname:lstrip=" + str(where.count("/") + 1) + ")", where).split())

    def remote_branches(self):
        out = self.git("ls-remote", "--heads", "origin")
        return {line.split("refs/heads/")[1] for line in out.splitlines()}

    def test_preview_changes_nothing(self):
        before = self.branches(), self.remote_branches()
        out = self.clean("--remote")
        self.assertIn("Would delete local  merged", out)
        self.assertIn("Nothing was changed", out)
        self.assertEqual((self.branches(), self.remote_branches()), before)

    def test_deletes_only_redundant_branches(self):
        squashed = self.git("rev-parse", "squashed").strip()
        out = self.clean("--yes", "--remote")
        kept = {"main", "unmerged", "in-pr", "release/1.0"}
        self.assertEqual(self.branches(), kept, out)
        self.assertEqual(self.remote_branches(), kept, out)
        self.assertIn("squash or rebase merged", out)
        saved = self.git("for-each-ref", "--format=%(objectname)", "refs/appdev/deleted").split()
        self.assertIn(squashed, saved)
        self.assertIn(f"local {squashed} squashed", (self.root / ".git/appdev/deleted-branches.log").read_text())

    def test_local_only_by_default_and_keep_setting(self):
        self.git("config", "--add", "appdev.keep", "squa*")
        self.clean("--yes")
        self.assertIn("squashed", self.branches())
        self.assertNotIn("merged", self.branches())
        self.assertIn("merged", self.remote_branches())

    def test_unknown_pull_requests_leave_the_remote_alone(self):
        before = self.remote_branches()
        out = self.clean("--yes", "--remote", ok=False, FAKE_GH_FAIL="1")
        self.assertIn("remote branches left alone", out)
        self.assertEqual(self.remote_branches(), before)

    def test_a_branch_being_rebased_stays(self):
        tree = self.top / "rebasing"
        self.git("worktree", "add", "-q", str(tree), "merged")
        env = dict(os.environ, GIT_SEQUENCE_EDITOR="sed -i 1s/^pick/edit/")
        subprocess.run(["git", "-C", str(tree), "rebase", "-q", "-i", "--force-rebase", "HEAD~1"],
                       env=env, check=True, capture_output=True)
        self.assertIn("rebase or bisect", self.clean("--yes", "--worktrees"))
        self.assertIn("merged", self.branches())

    def test_a_fork_keeps_its_remote_branches(self):
        before = self.remote_branches()
        self.assertIn("origin is a fork", self.clean("--yes", "--remote", ok=False, FAKE_FORK="true"))
        self.assertEqual(self.remote_branches(), before)

    def test_synced_merging_and_hidden_edits_keep_a_worktree(self):
        (self.root / ".git/info/exclude").write_text(".claude/\n")
        synced = self.root / ".claude/worktrees/synced"
        self.git("worktree", "add", "-q", "-b", "synced", str(synced), "main~1")
        subprocess.run(["git", "-C", str(synced), "merge", "-q", "--ff-only", "main"], check=True)
        busy = self.top / "busy"
        self.git("worktree", "add", "-q", str(busy), "merged")
        subprocess.run(["git", "-C", str(busy), "merge", "-q", "-s", "ours", "--no-commit", "unmerged"],
                       check=True, capture_output=True)
        out = self.clean("--yes", "--worktrees")
        self.assertIn("no commits yet", out)
        self.assertIn("operation is in progress", out)
        subprocess.run(["git", "-C", str(busy), "merge", "--abort"], check=True)
        subprocess.run(["git", "-C", str(busy), "update-index", "--skip-worktree", "base.txt"], check=True)
        (busy / "base.txt").write_text("local only\n")
        self.assertIn("hides files", self.clean("--yes", "--worktrees"))
        self.assertEqual((busy / "base.txt").read_text(), "local only\n")
        self.assertTrue(synced.is_dir())

    def test_only_evidence_of_landing_deletes(self):
        self.git("checkout", "-q", "-b", "experiment", "main")
        self.commit("try", "try.txt")
        self.git("revert", "--no-edit", "HEAD")
        self.git("checkout", "-q", "-b", "tune", "main")
        self.commit("ours", "settings.cfg")
        self.git("checkout", "-q", "main")
        self.commit("theirs", "settings.cfg")
        self.git("push", "-q", "origin", "main")
        self.git("config", "merge.ours.driver", "true")
        (self.root / ".git/info/attributes").write_text("settings.cfg merge=ours\n")
        self.clean("--yes")
        self.assertLessEqual({"experiment", "tune", "unmerged"}, self.branches())
        self.merged_pulls.write_text('[{"headRefOid":"%s"}]' % self.git("rev-parse", "tune").strip())
        self.assertIn("its pull request was merged", self.clean("--yes"))
        self.assertNotIn("tune", self.branches())

    def test_a_reverted_change_stays_despite_its_merged_pull_request(self):
        tip = self.git("rev-parse", "squashed").strip()
        self.git("rm", "-q", "squashed.txt")
        self.git("commit", "-q", "-m", "revert squashed")
        self.git("push", "-q", "origin", "main")
        self.merged_pulls.write_text('[{"headRefOid":"%s"}]' % tip)
        self.clean("--yes", "--remote")
        self.assertIn("squashed", self.branches())
        self.assertIn("squashed", self.remote_branches())

    def test_a_locked_worktree_stays_and_names_a_finished_locker(self):
        tree = self.top / "locked"
        self.git("worktree", "add", "-q", str(tree), "merged")
        gone = subprocess.Popen(["true"])
        gone.wait()
        self.git("worktree", "lock", "--reason", f"claude agent x (pid {gone.pid} start 1)", str(tree))
        out = self.clean("--yes", "--worktrees")
        self.assertIn(f"locking process {gone.pid} is not running", out)
        self.assertIn("git worktree unlock", out)
        start = Path(f"/proc/{os.getpid()}/stat").read_text().rsplit(")", 1)[1].split()[19]
        self.git("worktree", "unlock", str(tree))
        self.git("worktree", "lock", "--reason", f"x (pid {os.getpid()} start {start})", str(tree))
        out = self.clean("--yes", "--worktrees")
        self.assertIn("is still running", out)
        self.assertNotIn("git worktree unlock", out)
        self.assertTrue(tree.is_dir())

    def test_only_limits_the_scope(self):
        self.clean("--yes", "--only=squashed")
        self.assertIn("merged", self.branches())
        self.assertNotIn("squashed", self.branches())

    def test_a_new_worktree_is_not_garbage(self):
        fresh = self.root / ".claude/worktrees/fresh"
        (self.root / ".git/info/exclude").write_text(".claude/\n")
        self.git("worktree", "add", "-q", "-b", "just-started", str(fresh), "main")
        self.assertIn("no commits yet", self.clean("--yes", "--worktrees"))
        self.assertTrue(fresh.is_dir())

    def test_worktrees_need_permission_and_dirty_ones_stay(self):
        agent = self.root / ".claude/worktrees/a"
        other = self.top / "mine"
        (self.root / ".git/info/exclude").write_text(".claude/\n")
        self.git("worktree", "add", "-q", str(agent), "merged")
        self.git("worktree", "add", "-q", str(other), "squashed")
        self.assertIn("add --worktrees", self.clean("--yes"))
        self.assertTrue(agent.is_dir() and other.is_dir())
        self.clean("--yes", "--agent-worktrees")
        self.assertFalse(agent.exists())
        self.assertTrue(other.is_dir())
        (other / "draft.txt").write_text("keep me\n")
        self.assertIn("uncommitted files", self.clean("--yes", "--worktrees"))
        self.assertEqual((other / "draft.txt").read_text(), "keep me\n")


if __name__ == "__main__":
    unittest.main()
