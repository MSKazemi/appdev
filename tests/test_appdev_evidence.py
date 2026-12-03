#!/usr/bin/env python3
"""Test evidence recorded through the real test wrapper in a throwaway repository."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

os.environ["GIT_CONFIG_GLOBAL"] = os.devnull
os.environ["GIT_CONFIG_NOSYSTEM"] = "1"
APPDEV = Path(__file__).resolve().parents[1] / "bin/appdev"


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="appdev evidence ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("remote", "add", "origin", "https://github.com/example/test-app.git")
        self.write("requirements.txt", "a==1\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "base")
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("APPDEV_")}

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True)

    def write(self, name, text):
        (self.root / name).write_text(text)

    def appdev(self, *args):
        return subprocess.run(["bash", str(APPDEV), *args], cwd=self.root, env=self.env,
                              capture_output=True, text=True, timeout=60)

    def test_only_the_latest_result_on_a_clean_commit_is_listed(self):
        self.assertEqual(self.appdev("test", "--", "sh", "-c", "exit 0").returncode, 0)
        self.assertIn("exit 0 after", self.appdev("evidence").stdout)
        self.write("draft", "x")
        self.assertIn("not clean", self.appdev("evidence").stdout)
        (self.root / "draft").unlink()
        self.write(".git/info/exclude", "flag\n")
        command = ("test", "--", "sh", "-c", "test ! -e flag")
        self.assertEqual(self.appdev(*command).returncode, 0)
        self.write("flag", "")
        self.assertEqual(self.appdev(*command).returncode, 1)
        self.assertIn("exit 1 after", self.appdev("evidence").stdout)  # not the earlier pass

    def test_dirty_changed_and_new_commits_never_match(self):
        self.assertEqual(self.appdev("test", "--", "sh", "-c", "echo x > made-by-test").returncode, 0)
        (self.root / "made-by-test").unlink()
        self.assertIn("No matching record", self.appdev("evidence").stdout)
        self.appdev("test", "--", "true")
        self.git("commit", "-q", "--allow-empty", "-m", "next")
        self.assertIn("No matching record", self.appdev("evidence").stdout)
        self.write(".git/info/exclude", "yarn.lock\n")
        self.appdev("test", "--", "true")
        self.assertIn("exit 0", self.appdev("evidence").stdout)
        self.write("yarn.lock", "changed environment\n")  # ignored, so the tree stays clean
        self.assertIn("No matching record", self.appdev("evidence").stdout)


if __name__ == "__main__":
    unittest.main()
