#!/usr/bin/env python3
"""Test evidence recorded through the real test wrapper in a throwaway repository."""
import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

os.environ["GIT_CONFIG_GLOBAL"] = os.devnull
os.environ["GIT_CONFIG_NOSYSTEM"] = "1"
APPDEV = Path(__file__).resolve().parents[1] / "bin/appdev"
SPEC = importlib.util.spec_from_file_location("evidence", APPDEV.parent / "appdev_evidence.py")
E = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(E)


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

    def test_sandbox_placeholders_leave_the_tree_clean(self):
        # The native sandbox shows absent dotfiles as /dev/null devices.
        self.write(".bashrc", "")
        devices = {str(self.root / ".bashrc")}
        with mock.patch.object(E, "is_device", lambda path: str(path) in devices):
            self.assertTrue(E.snapshot(self.root)["clean"])
            self.write("real.py", "x = 1\n")
            self.assertFalse(E.snapshot(self.root)["clean"])
        (self.root / "real.py").unlink()
        self.assertFalse(E.snapshot(self.root)["clean"])  # a regular file is real
        self.assertTrue(E.is_device("/dev/null"))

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

    def test_place_environment_and_ignored_tool_must_match(self):
        self.write(".git/info/exclude", "tool\n")
        self.write("tool", "#!/bin/sh\nexit 0\n")
        (self.root / "tool").chmod(0o755)
        self.appdev("test", "--", "./tool")
        self.assertIn("exit 0", self.appdev("evidence").stdout)
        self.write("tool", "#!/bin/sh\nexit 1\n")
        self.assertIn("No matching record", self.appdev("evidence").stdout)
        self.env["SKIP"] = "1"
        self.appdev("test", "--", "true")
        self.assertIn("exit 0", self.appdev("evidence").stdout)
        del self.env["SKIP"]
        self.assertIn("No matching record", self.appdev("evidence").stdout)
        self.appdev("test", "--", "true")
        other = self.root.parent / (self.root.name + "-linked")
        self.git("worktree", "add", "-q", "--detach", str(other))
        self.addCleanup(subprocess.run, ["rm", "-rf", str(other)])
        done = subprocess.run(["bash", str(APPDEV), "evidence"], cwd=other, env=self.env, capture_output=True, text=True)
        self.assertIn("No matching record", done.stdout, done.stderr)

    def test_only_known_volatile_variables_are_ignored(self):
        self.appdev("test", "--", "true")
        self.env.update(TERM="other", APPDEV_X="1", GIT_CONFIG_COUNT="1",
                        GIT_CONFIG_KEY_0="url.appdev-local-no-push://blocked/.pushInsteadOf", GIT_CONFIG_VALUE_0="https://")
        self.env.pop("GIT_CONFIG_COUNT")
        self.assertIn("exit 0", self.appdev("evidence").stdout)
        self.env["GIT_CONFIG_COUNT"] = "1"
        self.assertIn("exit 0", self.appdev("evidence").stdout)  # only the push block
        self.env["GIT_CONFIG_KEY_0"] = "x.skip"
        self.assertIn("No matching record", self.appdev("evidence").stdout)
        del self.env["GIT_CONFIG_COUNT"]
        for name in ("TERMINATE_EARLY", "SSHPASS_SKIP", "CLAUDEX"):
            self.env[name] = "1"
            self.assertIn("No matching record", self.appdev("evidence").stdout, name)
            del self.env[name]

    def test_a_changed_submodule_is_not_clean(self):
        library = self.root / ".git/library"
        for command in (["init", "-q", str(library)],
                        ["-C", str(library), "-c", "user.name=T", "-c", "user.email=t@e.invalid",
                         "commit", "-q", "--allow-empty", "-m", "x"]):
            subprocess.run(["git", *command], check=True)
        self.git("-c", "protocol.file.allow=always", "submodule", "add", "-q", str(library), "sub")
        self.git("config", "-f", ".gitmodules", "submodule.sub.ignore", "all")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "submodule")
        self.write("sub/changed", "x")
        self.appdev("test", "--", "true")
        self.assertIn("not clean", self.appdev("evidence").stdout)
        (self.root / "sub/changed").unlink()
        sub = str(self.root / "sub")
        for command in (["-c", "protocol.file.allow=always", "submodule", "add", "-q", str(library), "leaf"],
                        ["config", "-f", ".gitmodules", "submodule.leaf.ignore", "all"],
                        ["add", "-A"], ["-c", "user.name=T", "-c", "user.email=t@e.invalid", "commit", "-q", "-m", "nest"]):
            subprocess.run(["git", "-C", sub, *command], check=True, capture_output=True)
        # Newer Git skips an ignore=all submodule in add and commit: record it directly.
        tip = subprocess.run(["git", "-C", sub, "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
        self.git("update-index", "--cacheinfo", f"160000,{tip},sub")
        self.git("commit", "-q", "--allow-empty", "-m", "nested")
        self.git("diff", "--exit-code", "--ignore-submodules=none", "HEAD", "--", ".gitmodules")
        recorded = subprocess.run(["git", "-C", str(self.root), "rev-parse", "HEAD:sub"], check=True,
                                  capture_output=True, text=True).stdout.strip()
        self.assertEqual(recorded, tip)
        self.write("sub/leaf/changed", "x")
        self.appdev("test", "--", "true")
        self.assertIn("not clean", self.appdev("evidence").stdout)


if __name__ == "__main__":
    unittest.main()
