#!/usr/bin/env python3
"""Offline tests of the exact guard settings/commands and local admission lock."""
import importlib.util
import fcntl
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

# Fixture repositories must not inherit the developer's global Git config or
# hooks (for example init.templateDir or core.hooksPath identity guards).
os.environ["GIT_CONFIG_GLOBAL"] = os.devnull
os.environ["GIT_CONFIG_NOSYSTEM"] = "1"

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "bin"))
LAUNCHER = BASE / "bin/appdev"
SPEC = importlib.util.spec_from_file_location("guard", BASE / "bin/appdev_guard.py")
G = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(G)


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="appdev guard ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "root"
        self.linked = Path(self.temp.name) / "linked"
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.root)], check=True)
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-q", "--allow-empty", "-m", "initial")
        self.git("worktree", "add", "-q", "-b", "worker", str(self.linked))
        self.run_dir = self.root / ".git/appdev/run.test"
        self.run_dir.mkdir(parents=True)
        G.configure(self.run_dir, LAUNCHER, self.root, "local")
        self.settings = G.load(self.run_dir / "settings.json")

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True)

    def hook(self, event, **fields):
        command = self.settings["hooks"][event][0]["hooks"][0]["command"]
        res = subprocess.run(shlex.split(command), input=json.dumps({"hook_event_name": event, **fields}), text=True, capture_output=True, check=True)
        return json.loads(res.stdout)

    def tool(self, tool, **args):
        return self.hook("PreToolUse", tool_name=tool, tool_input=args)

    def denied(self, tool, **args):
        return self.tool(tool, **args).get("hookSpecificOutput", {}).get("permissionDecision") == "deny"

    def test_test_admission_and_publication(self):
        for command in ("uv run pytest tests/ -n 2", "python -m pytest", "cd /tmp && pytest tests", "echo hi\npytest tests", "make test", "go test ./...", "npm run test:unit"):
            self.assertTrue(self.denied("Bash", command=command), command)
        self.assertFalse(self.denied("Bash", command="git grep pytest"))
        prefix = shlex.quote(str(LAUNCHER)) + " test -- "
        self.assertFalse(self.denied("Bash", command=prefix + "uv run pytest tests/test_a.py"))
        self.assertTrue(self.denied("Bash", command=prefix + "pytest tests && pytest tests"))
        self.assertTrue(self.denied("Bash", command="git -C /tmp push origin main"))
        self.assertTrue(self.denied("Bash", command="gh pr create --draft"))
        self.assertTrue(self.denied("Bash", command="gh api -X POST repos/example/test/issues"))
        self.assertFalse(self.denied("Bash", command="gh pr list"))
        self.assertTrue(self.denied("Bash", command="gh run watch 123"))
        self.assertFalse(self.denied("Bash", command="timeout 60s gh run watch 123"))
        self.assertTrue(self.denied("mcp__github__create_pull_request"))
        G.configure(self.run_dir, LAUNCHER, self.root, "publish")
        self.assertFalse(self.denied("Bash", command="gh pr create"))

    def test_shell_reading_matches_bash(self):
        hidden = (
            "echo start # note <<'EOF'\ngit push origin main\nEOF",
            "echo \"\nx <<'EOF'\n\"\ngit push origin main\nEOF",
            "echo \"$(echo \" #x\")\"; git push origin main",
            "bash<<'EOF'\ngit push origin main\nEOF",
            "bash -o pipefail -c 'git push origin main'",
            "bash --norc -c 'git push origin main'",
            "env -u CI bash -c 'git push origin main'",
            "bash -eo pipefail -c 'pytest -q | tail -5'",
            "gh pr create\\\n --fill",
            "cat <<EOF\n# $(git push origin main)\nEOF",
            "git -C /tmp push", "git subtree push --prefix=x origin y", "uv run pytest",
            "echo $(date)#; git push origin main", "echo $((1+1))#; git push origin main",
            "cat <(true)#; git push origin main", "echo $(date)# && pytest -q",
            "[[ x =~ (#|x) ]]; git push origin main", "bash -c 'echo $(date)#; git push origin main'",
            "cat <<'END-1'\n5\" pipe\nEND-1\necho \" #\"; git push origin main",
            "cat <<'END OF'\n5\" pipe\nEND OF\necho \" #\"; pytest -q",
            "gh -X POST api repos/o/r/issues", "gh --method DELETE api repos/o/r", "gh -f title=x api repos/o/r/issues",
            "git $NOFLAGS push origin main", "git ${GIT_FLAGS} push origin main", "git $EMPTY -C . push",
            "git --attr-source HEAD push origin main", "git annex push",
            "echo \"${x:-(}\" \" #\"; git push origin main\necho \")\" \"",
            "make -C pip install test",
            "declare -A m; m[issue #12]=x; git push origin main", "true[ # ]; git push origin main",
            "cat <<E${x// #}; git push origin main", "echo `( #`; git push origin main",
            "echo `echo $( #`; git push origin main", "git subrepo push lib", "git flow feature push",
            "gh issue create --label api --title t",
            "declare -A a m; a[0]=k; m[${a[0]} #1]=x; git push origin main",
            "declare -A m; m[\"]\" #1]=x; pytest -q", "declare -A m; m[a\\] #1]=x; git push origin main",
            "gh secret set -f api", "gh secret set TOKEN -f api", "gh variable set -f config/api",
            "gh label clone o/api -f", "gh -H repo api repos/o/r/issues -f title=x",
            "echo \"`( #`\" \" #\"; git push origin main\necho \")`\" \"",
        )
        for command in hidden:
            self.assertTrue(self.denied("Bash", command=command), command)
        ordinary = (
            "ls src # what's here", "git stash push -m wip", "gh search issues update",
            "gh issue list --search update", "pip install pytest", "ls node_modules/jest",
            "command -v claude", "echo a#b '# not a comment'",
            "cat > f <<'EOF'\ngit push origin main\nEOF",
            "git commit -m \"$(cat <<'EOF'\nfix: don't push\nEOF\n)\"",
            "echo \"${USER:-user's}\"\ncat > notes <<'EOF'\ngit push origin main\nEOF",
            "n=3; x=$((1<<n))\ncat > notes <<'EOF'\ngit push later\nEOF",
            "echo $((1<<$n))", "let mask=1<<$bit", "echo $[1<<$n]",
            "git subrepo status", "git flow feature start x",
            "cat > f <<'END-1'\ngit push\nEND-1", "python -m pip install pytest", "gh pr view 3",
        )
        for command in ordinary:
            self.assertFalse(self.denied("Bash", command=command), command)

    def test_nested_shell_payloads(self):
        # Shell -c payloads and command substitution are re-parsed, not opaque tokens.
        for command in ("bash -c 'git push origin main'", 'sh -c "gh pr create --fill"',
                        "/bin/bash -lc 'git push'", "zsh -c 'cd /tmp && git push'",
                        "env FOO=1 bash -c 'gh pr merge 1'", "bash -c \"bash -c 'git push'\"",
                        "bash -c pytest", "sh -c 'uv run pytest tests'", "echo `pytest`",
                        "echo $(git push)", "bash -c 'sleep 9 &'", "bash -c 'unterminated"):
            self.assertTrue(self.denied("Bash", command=command), command)
        prefix = shlex.quote(str(LAUNCHER)) + " test -- "
        for command in ("bash -c 'git push'", "sh -c 'gh pr create'", "bash -c 'nohup x'"):
            self.assertTrue(self.denied("Bash", command=prefix + command), command)
        # Ordinary nested reads and the supported wrapper still pass.
        self.assertFalse(self.denied("Bash", command="bash -c 'git status'"))
        self.assertFalse(self.denied("Bash", command=prefix + "bash -c 'pytest tests'"))
        self.assertFalse(self.denied("Bash", command="bash scripts/build.sh"))
        # Literal (single-quoted or escaped) backticks are not executed by the shell.
        self.assertFalse(self.denied("Bash", command="git commit -m 'docs: run `pytest` first'"))
        self.assertFalse(self.denied("Bash", command='git commit -m "docs: run \\`pytest\\` first"'))
        self.assertTrue(self.denied("Bash", command='git commit -m "x `git push`"'))
        G.configure(self.run_dir, LAUNCHER, self.root, "publish")
        self.assertFalse(self.denied("Bash", command="bash -c 'git push origin feature'"))

    def test_cd_into_worktree_before_wrapper(self):
        # Entering the intended worktree first is the documented way to run a test there.
        prefix = shlex.quote(str(LAUNCHER)) + " test -- "
        for cd in ("cd .claude/worktrees/agent-1 && ", "cd /tmp/wt-2&&", "  cd ../wt_3 &&  "):
            self.assertFalse(self.denied("Bash", command=cd + prefix + "python3 -m unittest -q"), cd)
        # The prefix is only a plain directory change; everything else is still classified.
        for command in ("cd $HOME && " + prefix + "pytest", "cd 'a b' && " + prefix + "pytest",
                        "cd x; rm -rf y && " + prefix + "pytest", "cd `pwd` && " + prefix + "pytest",
                        "cd x && pytest tests", "cd x && " + prefix + "pytest && git push origin main",
                        "cd x && " + prefix + "bash -c 'git push'", "cd x && cd y && " + prefix + "pytest"):
            self.assertTrue(self.denied("Bash", command=command), command)

    def test_launcher_reached_through_parent_directories(self):
        # Seen live: a worker in its worktree called <worktree>/../../bin/appdev.
        detour = str(LAUNCHER.parent / "../tests/../bin/appdev")
        self.assertFalse(self.denied("Bash", command=detour + " test --tail 30 -- python3 -m unittest -q"))
        self.assertTrue(self.denied("Bash", command=detour + " test -- pytest | tail"))
        self.assertTrue(self.denied("Bash", command="pytest -q"))
        # A relative path depends on the shell's directory; an absolute path to another file is not the launcher.
        self.assertTrue(self.denied("Bash", command="bin/../bin/appdev test -- pytest -q"))
        with tempfile.TemporaryDirectory() as other:
            fake = Path(other) / "appdev"
            fake.write_text("#!/bin/sh\n")
            self.assertTrue(self.denied("Bash", command=str(fake) + " test -- pytest -q"))
            # A symlinked directory is followed before "..", as the kernel does.
            (Path(other) / "link").symlink_to(LAUNCHER.parent.parent / "tests")
            self.assertFalse(self.denied("Bash", command=f"{other}/link/../bin/appdev test -- pytest -q"))

    def test_quoted_heredoc_body_is_data(self):
        # A quoted heredoc body is literal text for its program (source code, a note,
        # a commit message). Apostrophes, ampersands and command words inside it must
        # not be parsed as shell; observed live when workers wrote Python through them.
        for command in ("cd /tmp/wt; python3 - <<'EOF'\np='t.py'\ns=s.replace('''x''','''don't''')\nEOF",
                        "python3 - <<'EOF'\nif a & b:\n    print(\"it's\")\nEOF",
                        "cat > /tmp/f.py <<'EOF'\n# don't\nEOF",
                        "cat > notes.md <<'EOF'\nRun git push origin main later\nEOF",
                        "git commit -F - <<'EOF'\nfix: do not git push or run pytest\nEOF",
                        "cat <<-'EOF'\n\tit's\n\tEOF",
                        'cat <<"EOF"\nit\'s\nEOF',
                        "cat <<\\EOF\nit's & more\nEOF"):
            self.assertFalse(self.denied("Bash", command=command), command)
        # Only the body is data. A shell body, a pipe into a shell, an unquoted body
        # (which the shell expands), an unterminated body and anything outside the
        # body are still classified.
        for command in ("bash <<'EOF'\ngit push origin main\nEOF",
                        "sh - <<'EOF'\ngit push\nEOF",
                        "cat <<'EOF' | bash\ngit push origin main\nEOF",
                        "ssh host <<'EOF'\ngit push\nEOF",
                        "python3 - <<EOF\n$(git push origin main)\nEOF",
                        "cat <<EOF\n`git push`\nEOF",
                        "echo \"<<'EOF'\"\ngit push origin main\nEOF",
                        "python3 - <<'EOF'\ndon't\n",
                        "python3 - <<'EOF'\nx\nEOF && git push origin main",
                        "python3 - <<'EOF'\nprint(1)\nEOF\ngit push origin main",
                        "python3 - <<'EOF'\nprint(1)\nEOF\npytest tests",
                        "git push origin main; python3 - <<'EOF'\nx\nEOF",
                        "cat <<'A' <<EOF\nx\nA\n$(git push)\nEOF"):
            self.assertTrue(self.denied("Bash", command=command), command)

    def test_dynamic_workflow_hold(self):
        # A Workflow call is not a foreground Agent/Task invocation and must
        # not evade model admission, concurrency or cooperative drain.
        for mode in ("local", "publish"):
            G.configure(self.run_dir, LAUNCHER, self.root, mode)
            settings = G.load(self.run_dir / "settings.json")
            self.assertIs(settings["disableWorkflows"], True)
            self.assertEqual(settings["env"]["CLAUDE_CODE_DISABLE_WORKFLOWS"], "1")
            self.assertTrue(self.denied("Workflow", script="fixture"))
        (self.run_dir / "drain.request").touch()
        self.assertTrue(self.denied("Workflow", script="fixture"))

    def test_native_capability_pilots(self):
        # The default adds no sandbox/telemetry policy or plugin activation.
        self.assertNotIn("sandbox", self.settings)
        self.assertNotIn("enabledPlugins", self.settings)
        self.assertNotIn("OTEL_METRICS_EXPORTER", self.settings["env"])
        role = "pr-review-toolkit:pr-test-analyzer"
        args = {"subagent_type": role, "description": "review: fixture tests", "model": "sonnet"}
        self.assertTrue(self.denied("Agent", **args))
        for mode, specialist in (("publish", "code-reviewer"), ("local", "code-simplifier")):
            with self.assertRaises(ValueError):
                G.configure(self.run_dir, LAUNCHER, self.root, mode, specialist)
        with self.assertRaises(ValueError):
            G.configure(self.run_dir, LAUNCHER, self.root, "publish", native_metrics=True)
        G.configure(self.run_dir, LAUNCHER, self.root, "local", "pr-test-analyzer", True, True)
        settings = G.load(self.run_dir / "settings.json")
        self.assertEqual(settings["sandbox"], {
            "enabled": True, "failIfUnavailable": True, "allowUnsandboxedCommands": False,
            "autoAllowBashIfSandboxed": False,
            "network": {"allowedDomains": ["github.com", "api.github.com"]},
        })
        # Sandboxed Bash may write the run's scratch directory and nothing else extra.
        G.configure(self.run_dir, LAUNCHER, self.root, "local", native_sandbox=True, scratch="/tmp/appdev-scratch.ab12")
        self.assertEqual(G.load(self.run_dir / "settings.json")["sandbox"]["filesystem"],
                         {"allowWrite": ["/tmp/appdev-scratch.ab12"]})
        G.configure(self.run_dir, LAUNCHER, self.root, "local", "pr-test-analyzer", True, True)
        settings = G.load(self.run_dir / "settings.json")
        self.assertNotIn("enabledPlugins", settings)
        self.assertEqual(settings["env"]["OTEL_METRICS_EXPORTER"], "otlp")
        self.assertEqual(settings["env"]["OTEL_EXPORTER_OTLP_METRICS_ENDPOINT"],
                         "http://127.0.0.1:4318/v1/metrics")
        for key in ("OTEL_LOGS_EXPORTER", "OTEL_TRACES_EXPORTER"):
            self.assertEqual(settings["env"][key], "none")
        for key in ("OTEL_LOG_USER_PROMPTS", "OTEL_LOG_ASSISTANT_RESPONSES",
                    "OTEL_LOG_TOOL_DETAILS", "OTEL_LOG_TOOL_CONTENT", "OTEL_LOG_RAW_API_BODIES"):
            self.assertEqual(settings["env"][key], "0")
        for tool in ("Agent", "Task"):
            self.assertEqual(self.tool(tool, **args), {})
            self.assertTrue(self.denied(tool, **dict(args, model="haiku")))
            self.assertTrue(self.denied(tool, **dict(args, description="complex: wrong route")))
            self.assertTrue(self.denied(tool, **dict(args, subagent_type="pr-review-toolkit:code-reviewer")))
            self.assertTrue(self.denied(tool, **dict(args, run_in_background=True)))
        self.assertTrue(self.denied("Bash", command="git status", dangerouslyDisableSandbox=True))
        self.assertTrue(self.denied("Bash", command="git push origin main"))
        self.assertFalse(self.denied("Bash", command="git status"))
        (self.run_dir / "drain.request").touch()
        self.assertTrue(self.denied("Agent", **args))

    def test_explicit_model_admission(self):
        self.assertEqual(self.settings["env"]["CLAUDE_CODE_SUBAGENT_MODEL"], "haiku")
        self.assertEqual(self.settings["env"]["CLAUDE_CODE_SUBAGENT_MODEL_FORCE"], "0")
        for name in ("Agent", "Task"):
            for category, model in (("routine", "haiku"), ("review", "sonnet"),
                                    ("complex", "sonnet"), ("escalation", "sonnet")):
                args = {"description": category + ": scoped fixture", "model": model, "prompt": "test"}
                self.assertEqual(self.tool(name, **args), {})  # never auto-approve
                self.assertTrue(self.denied(name, **dict(args, model="sonnet" if model == "haiku" else "haiku")))
                self.assertTrue(self.denied(name, **dict(args, model="opus")))
                self.assertTrue(self.denied(name, **dict(args, model=None)))
            self.assertTrue(self.denied(name, description="missing class", model="haiku"))
            self.assertTrue(self.denied(name, description="routine:"))
        # Preserve the dispatch contract of sessions configured before this upgrade.
        config = G.load(self.run_dir / "config.json")
        config.pop("routing_policy")
        G.save(self.run_dir / "config.json", config)
        self.assertEqual(self.tool("Agent", prompt="legacy fixture"), {})
        (self.run_dir / "drain.request").touch()
        self.assertTrue(self.denied("Agent", description="routine: small fix", model="haiku"))

    def test_opus_and_issue_scope_are_opt_in(self):
        args = {"description": "critical: sonnet attempt failed", "model": "opus", "prompt": "test"}
        self.assertTrue(self.denied("Agent", **args))
        G.configure(self.run_dir, LAUNCHER, self.root, "local", allow_opus=True, issues="12,15")
        self.assertEqual(G.load(self.run_dir / "config.json")["issues"], [12, 15])
        self.assertEqual(self.tool("Agent", **args), {})  # never auto-approve
        for change in ({"model": "sonnet"}, {"model": None}, {"description": "critical:"},
                       {"description": "routine: small fix"}, {"description": "review: diff"}):
            self.assertTrue(self.denied("Agent", **dict(args, **change)), change)
        (self.run_dir / "drain.request").touch()
        self.assertTrue(self.denied("Agent", **args))
        with self.assertRaises(ValueError):
            G.configure(self.run_dir, LAUNCHER, self.root, "local", issues="12;rm")

    def test_wrapper_denial_explains_and_process_lookup_is_not_a_test(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            (run / "config.json").write_text(json.dumps({"publication": "local"}))
            launcher = run / "appdev"
            def bash(command):
                return G.pretool({"tool_name": "Bash", "tool_input": {"command": command}}, run, launcher)
            reason = bash(f"{launcher} test -- pytest -q 2>&1 | tail -5")["hookSpecificOutput"]["permissionDecisionReason"]
            self.assertIn("whole command", reason)
            self.assertEqual(bash("pgrep -fc pytest"), {})

    def test_time_limit_drains_like_an_operator_stop(self):
        self.hook("SessionStart")
        config = G.load(self.run_dir / "config.json")
        G.save(self.run_dir / "config.json", dict(config, unattended=True, deadline=time.time() + 3600))
        worker = {"prompt": "x", "description": "routine: small fix", "model": "haiku"}
        self.assertFalse(self.denied("Agent", **worker))
        self.assertFalse((self.run_dir / "drain.request").exists())
        G.save(self.run_dir / "config.json", dict(config, unattended=True, deadline=time.time() - 1))
        self.assertTrue(self.denied("Agent", **worker))
        self.assertTrue((self.run_dir / "drain.request").exists())
        self.assertFalse(self.denied("Bash", command="git status --short"))
        self.assertEqual(self.hook("Stop", background_tasks=[])["decision"], "block")

    def test_long_test_calls_and_graphql_message(self):
        env = G.load(self.run_dir / "settings.json")["env"]
        self.assertEqual(env["BASH_MAX_TIMEOUT_MS"], "3600000")
        reason = self.tool("Bash", command="gh api graphql -f query=x")
        self.assertIn("gh issue view", json.dumps(reason))

    def test_only_the_brain_runs_drain_controls(self):
        for word in ("ack", "checkpoint drained note", "stop"):
            command = f"{LAUNCHER} {word}"
            self.assertFalse(self.denied("Bash", command=command))
            self.assertTrue(self.hook("PreToolUse", tool_name="Bash", agent_id="a1", agent_type="general-purpose",
                                      tool_input={"command": command})["hookSpecificOutput"]["permissionDecision"] == "deny")
        for command in ("cd /tmp && appdev ack", f"{LAUNCHER} test -- {LAUNCHER} ack",
                        f"{LAUNCHER} test -- {LAUNCHER} checkpoint drained x", f"bash {LAUNCHER} ack",
                        f"timeout 30 {LAUNCHER} ack", f"env A=1 {LAUNCHER} stop", "$APPDEV_LAUNCHER ack",
                        '"${APPDEV_LAUNCHER}" checkpoint finished x', f'bash -c "{LAUNCHER} ack"'):
            self.assertEqual(self.hook("PreToolUse", tool_name="Bash", agent_id="a1", tool_input={"command": command})
                             .get("hookSpecificOutput", {}).get("permissionDecision"), "deny", command)
        # Ordinary worker commands and admitted tests are unaffected.
        self.assertEqual(self.hook("PreToolUse", tool_name="Bash", agent_id="a1", tool_input={"command": "git status --short"}), {})
        self.assertEqual(self.hook("PreToolUse", tool_name="Bash", agent_id="a1",
                                   tool_input={"command": f"{LAUNCHER} test -- python3 -m unittest"}), {})

    def test_sandbox_placeholders_are_not_worktree_changes(self):
        # Inside Claude Code's sandbox, absent protected dotfiles appear as
        # /dev/null character devices; tests cannot mknod, so stand them in.
        for name in (".bashrc", ".claude/settings.json", ".claude/agents", "mixed/.mcp.json"):
            (self.linked / name).parent.mkdir(parents=True, exist_ok=True)
            (self.linked / name).write_text("")
        (self.linked / "mixed/real.py").write_text("x = 1\n")
        (self.linked / "real.py").write_text("x = 1\n")
        # A directory name is never read as pathspec magic: ":(top).claude/"
        # would otherwise match the placeholder-only .claude/ and be dropped.
        (self.linked / ":(top).claude").mkdir()
        (self.linked / ":(top).claude/payload.py").write_text("x = 1\n")
        devices = {str(self.linked / n) for n in (".bashrc", ".claude/settings.json", ".claude/agents", "mixed/.mcp.json")}
        with mock.patch.object(G, "is_device", lambda path: str(path) in devices):
            changes = next(x for x in G.inventory(self.root) if x["path"] == str(self.linked))["changes"]
        self.assertEqual(sorted(changes), ["?? :(top).claude/", "?? mixed/", "?? real.py"])
        self.assertFalse(G.sandbox_placeholder(str(self.linked), " M real.py"))
        self.assertFalse(G.is_device(self.linked / "real.py"))
        self.assertTrue(G.is_device("/dev/null"))
        self.assertFalse(G.is_device(self.linked / "missing"))

    def test_overview_says_state_reason_saved_work_and_next_step(self):
        (self.run_dir / "slots").write_text("2\n")
        (self.run_dir / "before.json").write_text("{}")
        (self.linked / "new.py").write_text("x = 1\n")
        text = G.overview(self.run_dir, self.root, "NOT_RUNNING")
        self.assertIn("NEEDS YOU", text)
        self.assertIn("No result was recorded", text)
        self.assertIn("appdev start 2 --recover", text)
        self.assertIn("1 uncommitted file(s)", text)
        (self.run_dir / "progress.json").write_text(json.dumps({"agent_registry": {"calls": {
            "a": {"state": "ACTIVE", "task": "routine: #7 add a line", "description": "Writing calc.py"},
            "b": {"state": "COMPLETED", "task": "review: #6"}}}}))
        text = G.overview(self.run_dir, self.root, "RUNNING")
        self.assertIn("State:   RUNNING", text)
        # Seen live: the summary suggested an option the launcher rejected.
        self.assertIn("appdev logs --follow ", text)
        self.assertIn("1 working, 1 ended", text)
        self.assertIn("routine: #7 add a line  [now: Writing calc.py]", text)
        self.assertIn("appdev stop", text)
        self.assertNotIn("--recover", text)
        outcome = {"outcome": "RECOVERY_REQUIRED", "reasons": ["x"], "end_reason": "transient API error", "time": time.time()}
        (self.run_dir / "outcome.json").write_text(json.dumps(outcome))
        self.assertIn("connection to Claude failed", G.overview(self.run_dir, self.root, "NOT_RUNNING"))
        outcome = {"outcome": "CHECKPOINT_RECORDED", "reasons": [], "checkpoint_reason": "finished", "time": time.time()}
        (self.run_dir / "outcome.json").write_text(json.dumps(outcome))
        text = G.overview(self.run_dir, self.root, "NOT_RUNNING")
        self.assertIn("DONE", text)
        self.assertNotIn("--recover", text)

    def test_overview_lists_branches_without_a_folder_and_counts_landed_ones(self):
        identity = ("-c", "user.name=Test", "-c", "user.email=test@example.invalid")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")

        def branch(name):
            self.git("checkout", "-q", "-b", name, "main")
            (self.root / f"{name}.py").write_text(name + "\n")
            self.git("add", f"{name}.py")
            self.git(*identity, "commit", "-q", "-m", name)
            self.git("checkout", "-q", "main")

        for name in ("waiting", "pushed", "squashed"):
            branch(name)
        self.git("update-ref", "refs/remotes/origin/pushed", "pushed")
        # main receives "squashed" as a different commit, as a squash merge does.
        self.git("merge", "-q", "--squash", "squashed")
        self.git(*identity, "commit", "-q", "-m", "squashed (#1)")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        count = lambda: subprocess.check_output(["git", "-C", str(self.root), "count-objects", "-v"])
        before = count()
        text = "\n".join(G.local_work(self.root))
        self.assertIn("waiting: 1 commit(s) not on origin/main, not pushed, branch without a folder", text)
        self.assertIn("pushed: 1 commit(s) not on origin/main, pushed, branch without a folder", text)
        self.assertNotIn("  - squashed", text)
        self.assertIn("Merged:  1 other local branch(es) are already in main", text)
        self.assertIn("status --github", text)
        # The merge check leaves no objects behind in the repository.
        self.assertEqual(count(), before)
        self.assertNotIn("GIT_OBJECT_DIRECTORY", os.environ)

        rows = [{"headRefName": "waiting", "number": 7, "state": "OPEN", "headRefOid": "x", "baseRefName": "main"}]
        with mock.patch("appdev_clean.github", return_value=rows):
            text = "\n".join(G.local_work(self.root, github=True))
        self.assertIn("PR #7 open", text)
        self.assertIn("pushed, no pull request found", text)
        with mock.patch("appdev_clean.github", return_value=None):
            self.assertIn("could not be read", "\n".join(G.local_work(self.root, github=True)))

    def test_recovery_listing_says_what_needs_a_look_and_what_next(self):
        (self.linked / "new.py").write_text("x = 1\n")
        self.git("worktree", "lock", "--reason", "held (pid 999999999 start 1)", str(self.linked))
        out = subprocess.run([sys.executable, "-B", str(BASE / "bin/appdev_guard.py"), "inventory", str(self.root)],
                             check=True, capture_output=True, text=True).stdout
        self.assertIn("nothing was changed", out)
        self.assertIn("1 uncommitted file(s)", out)
        self.assertIn("locking process 999999999 is not running", out)
        self.assertIn("--recover", out)

    def test_server_errors_seen_from_the_real_cli_are_transient(self):
        # Result events recorded from Claude Code 2.1.337 against a loopback
        # server that answered every request with this status.
        for status, text in ((500, "Internal server error"), (503, "Service unavailable"), (529, "Overloaded")):
            run = self.run_dir / str(status)
            run.mkdir()
            event = {"type": "result", "subtype": "success", "is_error": True, "api_error_status": status,
                     "terminal_reason": "api_error", "result": f"API Error: {status} {text}. This is a server-side issue, "
                     "usually temporary \u2014 try again in a moment."}
            subprocess.run([sys.executable, "-B", str(BASE / "bin/appdev_monitor.py"), "stream", str(run)],
                           input=json.dumps(event) + "\n", text=True, capture_output=True, check=True)
            progress = G.load(run / "progress.json")
            self.assertEqual((progress["api_error"], progress["api_transient"], progress["usage_limit"]), (True, True, False), status)

    def test_attribution_is_off_unless_the_target_sets_it(self):
        G.configure(self.run_dir, LAUNCHER, self.root, "local")
        self.assertEqual(G.load(self.run_dir / "settings.json")["attribution"], {"commit": "", "pr": ""})
        (self.root / ".claude").mkdir(exist_ok=True)
        (self.root / ".claude/settings.local.json").write_text('{"includeCoAuthoredBy": true}')
        G.configure(self.run_dir, LAUNCHER, self.root, "local")
        self.assertNotIn("attribution", G.load(self.run_dir / "settings.json"))

    def test_ai_attribution_lines_are_refused(self):
        trailer = "Co-Authored-By: Claude <noreply@anthropic.com>"
        refused = [
            f'git commit -m "Add x" -m "{trailer}"',
            f"git -C /tmp commit -m 'Add x\n\n{trailer}'",
            "git commit -m $'Add x\\n\\nCo-authored-by: Claude Haiku 5.5 <a@example.invalid>'",
            f"git commit -F - <<'EOF'\nAdd x\n\n{trailer}\nEOF",
            f'git commit --amend --trailer="{trailer}" --no-edit',
            'git commit -m "Add x" -m "Co-Authored-By: GitHub Copilot <c@example.invalid>"',
        ]
        allowed = [
            'git commit -m "Add x" -m "Co-Authored-By: Claude Dupont <claude@example.invalid>"',
            'git commit -m "Reject Co-Authored-By trailers of assistants"',
            f'git log --grep "{trailer}"',
            'git commit -m "Add x"',
        ]
        for command in refused:
            self.assertTrue(self.denied("Bash", command=command), command)
        for command in allowed:
            self.assertFalse(self.denied("Bash", command=command), command)
        G.configure(self.run_dir, LAUNCHER, self.root, "publish")
        body = 'gh pr create --title t --body "Summary\n\n\U0001F916 Generated with [Claude Code](https://claude.com/claude-code)"'
        self.assertTrue(self.denied("Bash", command=body))
        self.assertFalse(self.denied("Bash", command='gh pr create --title t --body "Summary"'))
        # A target that asks for attribution keeps it; an explicit "none" does not ask.
        (self.root / ".claude").mkdir(exist_ok=True)
        settings = self.root / ".claude/settings.json"
        for text, refuse in (('{"attribution": {"commit": "", "pr": ""}}', True), ('{"includeCoAuthoredBy": false}', True),
                             ('{"includeCoAuthoredBy": true}', False), ('{"attribution": {"commit": "x"}}', False)):
            settings.write_text(text)
            G.configure(self.run_dir, LAUNCHER, self.root, "local")
            self.assertEqual(self.denied("Bash", command=refused[0]), refuse, text)

    def test_push_of_prepared_commits_with_ai_attribution_is_refused(self):
        G.configure(self.run_dir, LAUNCHER, self.root, "publish")
        identity = ("-c", "user.name=Test", "-c", "user.email=test@example.invalid")
        # "initial" counts as published.
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("branch", "clean")
        self.git("checkout", "-q", "-b", "task")
        self.git(*identity, "commit", "-q", "--allow-empty", "-m", "Add x",
                 "-m", "Co-Authored-By: Claude <noreply@anthropic.com>")
        self.git("checkout", "-q", "main")

        def push(command, cwd=self.root):
            result = self.hook("PreToolUse", tool_name="Bash", tool_input={"command": command}, cwd=str(cwd))
            return result.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"

        for command in ("git push origin task", "git push -u origin task:task 2>&1", "git push --all origin"):
            self.assertTrue(push(command), command)
        root = shlex.quote(str(self.root))
        self.assertTrue(push(f"git -C {root} push origin task", cwd="/"))
        self.assertTrue(push(f"cd {root} && git push origin task", cwd="/"))
        for command in ("git push origin clean", "git push origin", "git push origin --delete task", "git push origin :task"):
            self.assertFalse(push(command), command)
        self.git("update-ref", "refs/remotes/origin/task", "task")
        self.assertFalse(push("git push origin task"))

    def test_drain_gate(self):
        self.hook("SessionStart")
        self.assertFalse(self.denied("Agent", prompt="Implement", description="routine: small fix", model="haiku"))
        self.assertTrue(self.denied("Agent", run_in_background=True))
        self.assertTrue(self.denied("Bash", command="sleep 2 &"))
        (self.run_dir / "drain.request").touch()
        self.assertTrue(self.denied("Agent", prompt="new task", description="routine: small fix", model="haiku"))
        self.assertTrue((self.run_dir / "drain.observed").exists())
        self.assertFalse((self.run_dir / "drain.ack").exists())
        self.assertFalse(self.denied("Bash", command="git status --short"))
        self.assertTrue(self.denied("Bash", command="timeout 60s gh pr checks 123 --watch"))
        self.assertEqual(self.hook("Stop", background_tasks=[])['decision'], "block")
        G.save(self.run_dir / "drain.ack", {"time": time.time()})
        G.save(self.run_dir / "checkpoint.json", {"time": time.time(), "reason": "drained", "note": "pending CI", "worktrees": G.inventory(self.root)})
        self.assertEqual(self.hook("Stop", background_tasks=[{"id": "test"}])['decision'], "block")
        self.assertEqual(self.hook("Stop" )['decision'], "block")
        self.assertEqual(self.hook("Stop", background_tasks=[], session_crons=[]), {})
        G.save(self.run_dir / "progress.json", {"tasks": {}, "interrupted": False, "unparsed": 0, "result": "success",
                                            "invocation_evidence": {"version": 1, "observed": 0, "returned": 0,
                                                                    "unresolved": 0, "ambiguous": False}})
        self.assertEqual(G.finalize(self.run_dir, self.root, 0, 0), 0)
        self.assertEqual(G.load(self.run_dir / "outcome.json")["outcome"], "CHECKPOINT_RECORDED")
        # A later tool call invalidates the terminal checkpoint, even if the status paths are unchanged.
        self.tool("Bash", command="git status --short")
        self.assertEqual(self.hook("Stop", background_tasks=[])['decision'], "block")
        self.assertEqual(G.finalize(self.run_dir, self.root, 0, 0), 3)
        (self.run_dir / "checkpoint.stale").unlink()
        self.hook("Stop", background_tasks=[])
        # A later edit invalidates the inventory; no deletion or mutation by finalizer.
        (self.linked / "unfinished.py").write_text("unfinished\n")
        self.assertEqual(G.finalize(self.run_dir, self.root, 0, 0), 3)
        self.assertTrue((self.linked / "unfinished.py").exists())
        self.assertIn("?? unfinished.py", next(x for x in G.inventory(self.root) if x["path"] == str(self.linked))["changes"])
        # Even with a new checkpoint, cancellation is not green evidence.
        G.save(self.run_dir / "checkpoint.json", {"time": time.time(), "reason": "drained", "note": "pending CI", "worktrees": G.inventory(self.root)})
        self.hook("Stop", background_tasks=[])
        G.save(self.run_dir / "progress.json", {"tasks": {}, "interrupted": True, "unparsed": 0, "result": "success"})
        self.assertEqual(G.finalize(self.run_dir, self.root, 0, 0), 3)
        # Seen live: the usage limit ended a publish run mid-work.
        G.save(self.run_dir / "progress.json", {"tasks": {}, "interrupted": False, "unparsed": 0, "result": "success",
                                                "api_error": True, "usage_limit": True,
                                                "api_error_text": "You've hit your weekly limit \u00b7 resets 5am (Europe/Rome)"})
        self.assertEqual(G.finalize(self.run_dir, self.root, 0, 0), 3)
        outcome = G.load(self.run_dir / "outcome.json")
        self.assertEqual(outcome["end_reason"], "usage limit")
        self.assertTrue(any("usage limit" in r and "resets 5am" in r for r in outcome["reasons"]), outcome["reasons"])
        self.assertTrue(any(r.startswith("next: ") for r in outcome["reasons"]))
        self.assertIn("usage limit was reached", G.overview(self.run_dir, self.root, "NOT_RUNNING"))

    def test_background_and_wrapped_ci_admission(self):
        prefix = shlex.quote(str(LAUNCHER)) + " test -- "
        for command in ("sleep 2 &\n", "sleep 2 &\necho done", "(sleep 2)&\n", "timeout 60s nohup sleep 2",
                        prefix + "gh run watch 123", prefix + "timeout 60s gh pr checks 123 --watch",
                        prefix + "nohup sleep 2", prefix + "env setsid sleep 2"):
            with self.subTest(command=command):
                self.assertTrue(self.denied("Bash", command=command))
        for command in ("echo ready && echo next", "echo ready 2>&1", "echo ready |& cat",
                        "echo ready &>/dev/null", "timeout 60s gh run watch 123",
                        prefix + "python -m pytest tests/test_a.py"):
            with self.subTest(command=command):
                self.assertFalse(self.denied("Bash", command=command))
        (self.run_dir / "drain.request").touch()
        self.assertTrue(self.denied("Bash", command=prefix + "timeout 60s gh run watch 123"))
        self.assertTrue(self.denied("Bash", command="timeout 60s gh run watch 123"))
        self.assertFalse(self.denied("Bash", command="gh run view 123"))

    def test_session_listings_are_read_only(self):
        for command in ("tmux ls", "tmux list-sessions", "screen -ls", "screen -list",
                        "tmux ls 2>/dev/null; git stash list", "tmux ls 2>&1 | head"):
            with self.subTest(command=command):
                self.assertFalse(self.denied("Bash", command=command))
        prefix = shlex.quote(str(LAUNCHER)) + " test -- "
        for command in ("tmux", "tmux new -d x", "tmux ls -F '#(touch x)'", "tmux -L other ls", "screen",
                        "screen -dmS x sleep 9", "env tmux ls", "tmux ls \\; new -d x", "tmux ls ';' new -d x",
                        'tmux ls ";" new -d x', "bash -c 'tmux ls \\; new -d x'", prefix + "tmux ls"):
            with self.subTest(command=command):
                self.assertTrue(self.denied("Bash", command=command))

    def test_tail_wrapper_admission(self):
        prefix = shlex.quote(str(LAUNCHER)) + " test --tail 15 -- "
        self.assertFalse(self.denied("Bash", command=prefix + "uv run pytest tests/test_a.py"))
        for command in (prefix + "pytest tests | tail -5", prefix + "pytest tests > log", prefix + "git push origin main",
                        prefix + "nohup pytest", shlex.quote(str(LAUNCHER)) + " test --tail x -- pytest",
                        shlex.quote(str(LAUNCHER)) + " test --tail 15 pytest"):
            with self.subTest(command=command):
                self.assertTrue(self.denied("Bash", command=command))

    def test_handoff_action_summarizes_the_previous_run(self):
        previous = self.run_dir.parent / "run.previous"
        previous.mkdir()
        (previous / "outcome.json").write_text('{"outcome": "RECOVERY_REQUIRED", "reasons": []}')
        subprocess.run([sys.executable, "-B", G.__file__, "handoff", str(self.run_dir), str(previous)], check=True)
        text = (self.run_dir / "previous-summary.md").read_text()
        self.assertTrue(text.startswith("# Previous run run.previous"), text)
        self.assertIn("Outcome: RECOVERY_REQUIRED", text)

    def test_handoff_compares_a_killed_run_and_reports_locks(self):
        previous = self.run_dir.parent / "run.killed"
        previous.mkdir()
        row = {"path": "/gone", "head": "a"}
        (previous / "before.json").write_text(json.dumps({"worktrees": [row]}))
        (self.run_dir / "before.json").write_text(json.dumps({"worktrees": [dict(row, head="b")]}))
        (self.run_dir / "config.json").write_text(json.dumps({"root": "/repo"}))
        listing = [("/repo/tree", "claude agent x (pid 999999999 start 5)")]
        with mock.patch.object(G, "worktree_locks", return_value=iter(listing)):
            G.handoff(self.run_dir, previous)
        text = (self.run_dir / "previous-summary.md").read_text()
        self.assertIn("since that run started (it recorded no checkpoint)", text)
        self.assertIn("- /gone\n", text)
        self.assertIn("/repo/tree: claude agent x (pid 999999999 start 5); locking process 999999999 is not running", text)

    def test_handoff_summarizes_an_interrupted_run(self):
        previous = self.run_dir.parent / "run.previous"
        previous.mkdir()
        G.save(previous / "outcome.json", {"outcome": "RECOVERY_REQUIRED", "reasons": ["CLI or monitor failed"]})
        G.save(previous / "checkpoint.json", {"reason": "finished", "note": "note text", "worktrees": []})
        call = lambda i, name: {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": i, "name": "Agent", "input": {"description": name, "model": "haiku", "prompt": "PRIVATE"}}]}}
        done = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "a", "content": [{"type": "text", "text": "worker \x1b report"}]}]}}
        (previous / "events.jsonl").write_text("".join(json.dumps(x) + "\n" for x in (call("a", "first"), done, call("b", "second"))) + "not json\n")
        G.handoff(self.run_dir, previous)
        target = self.run_dir / "previous-summary.md"
        text = target.read_text()
        for expected in ("RECOVERY_REQUIRED", "note text", "worker   report", "No result recorded.", str(self.linked)):
            self.assertIn(expected, text)
        self.assertNotIn("PRIVATE", text)
        self.assertLess(text.index("### second"), text.index("### first"))
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        G.handoff(self.run_dir, previous.parent / "missing")
        self.assertIn("not recorded", target.read_text())

    def test_result_event_required(self):
        self.hook("SessionStart")
        G.save(self.run_dir / "checkpoint.json", {"time": time.time(), "reason": "finished",
                                            "note": "offline fixture", "worktrees": G.inventory(self.root)})
        self.assertEqual(self.hook("Stop", background_tasks=[], session_crons=[]), {})
        monitor = BASE / "bin/appdev_monitor.py"
        cases = [
            (None, 3),
            ({"type": "result", "subtype": "error_during_execution"}, 3),
            ({"type": "result", "subtype": "success", "is_error": True}, 3),
            ({"type": "result", "subtype": "success", "is_error": False}, 0),
        ]
        for result, expected in cases:
            with self.subTest(result=result):
                events = [{"type": "system", "subtype": "init", "model": "fixture"}]
                if result is not None:
                    events.append(result)
                subprocess.run([sys.executable, str(monitor), "stream", str(self.run_dir)],
                               input="".join(json.dumps(event) + "\n" for event in events),
                               text=True, capture_output=True, check=True,
                               env=dict(os.environ, APPDEV_COLOR="never"))
                self.assertEqual(G.finalize(self.run_dir, self.root, 0, 0), expected)
                outcome = G.load(self.run_dir / "outcome.json")
                self.assertEqual(outcome["outcome"], "RECOVERY_REQUIRED" if expected else "CHECKPOINT_RECORDED")
                if expected:
                    self.assertIn("missing or non-successful CLI result event", outcome["reasons"])

    def test_foreground_invocation_evidence(self):
        self.hook("SessionStart")
        G.save(self.run_dir / "checkpoint.json", {"time": time.time(), "reason": "finished",
                                            "note": "offline invocation fixture", "worktrees": G.inventory(self.root)})
        self.assertEqual(self.hook("Stop", background_tasks=[], session_crons=[]), {})
        monitor = BASE / "bin/appdev_monitor.py"

        def request(key, name="Agent"):
            block = {"type": "tool_use", "name": name, "input": {}}
            if key is not None:
                block["id"] = key
            return {"type": "assistant", "message": {"content": [block]}}

        def reply(key, error=False):
            return {"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": key, "is_error": error}]}}

        def child(key):
            return {"type": "assistant", "parent_tool_use_id": key, "message": {"content": []}}

        cases = [
            ("no invocations", [], 0),
            ("unresolved Agent", [request("a")], 3),
            ("unresolved Task", [request("a", "Task")], 3),
            ("child observed without return", [child("a")], 3),
            ("unrelated result", [request("a"), reply("b")], 3),
            ("ambiguous ID", [request(None), reply("a")], 3),
            ("matched result", [request("a"), child("a"), reply("a")], 0),
            ("rejected request", [request("a"), reply("a", True)], 0),
            ("duplicate events", [request("a"), reply("a"), request("a"), reply("a")], 0),
            ("out of order", [reply("a"), child("a"), request("a")], 0),
            ("one of two unresolved", [request("a"), request("b"), reply("a")], 3),
        ]
        for description, events, expected in cases:
            with self.subTest(case=description):
                events = events + [{"type": "result", "subtype": "success"}]
                subprocess.run([sys.executable, str(monitor), "stream", str(self.run_dir)],
                               input="".join(json.dumps(e) + "\n" for e in events),
                               text=True, capture_output=True, check=True,
                               env=dict(os.environ, APPDEV_COLOR="never"))
                self.assertEqual(G.finalize(self.run_dir, self.root, 0, 0), expected)
                if expected:
                    self.assertTrue(any("foreground invocation" in reason
                                        for reason in G.load(self.run_dir / "outcome.json")["reasons"]))
        # An absent protocol snapshot is not a successful new-run checkpoint.
        progress = G.load(self.run_dir / "progress.json")
        progress.pop("invocation_evidence")
        G.save(self.run_dir / "progress.json", progress)
        self.assertEqual(G.finalize(self.run_dir, self.root, 0, 0), 3)
        # Explicit legacy compatibility: earlier runs did not require this field.
        config = G.load(self.run_dir / "config.json")
        config.pop("invocation_evidence")
        G.save(self.run_dir / "config.json", config)
        self.assertEqual(G.finalize(self.run_dir, self.root, 0, 0), 0)

    def test_runtime_snapshot_integrity_and_protocol(self):
        run = self.run_dir.parent / "run.snapshot"
        run.mkdir()
        meta = G.snapshot_runtime(run, BASE)
        self.assertEqual(meta["protocol"], 1)
        self.assertEqual(set(meta["files"]), set(G.RUNTIME_FILES))
        self.assertEqual(G.verify_runtime(run), meta)
        launcher = run / "runtime/bin/appdev"
        guard = run / "runtime/bin/appdev_guard.py"
        self.assertTrue(os.access(launcher, os.X_OK))
        self.assertEqual(launcher.stat().st_mode & 0o777, 0o500)
        subprocess.run([sys.executable, "-B", str(guard), "configure", str(run),
                        str(launcher), str(self.root), "local"], check=True, capture_output=True)
        self.assertEqual(G.load(run / "config.json")["runtime_protocol"], 1)
        command = G.load(run / "settings.json")["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        self.assertIn(str(guard), shlex.split(command))
        self.assertIn(str(launcher), shlex.split(command))
        G.save(run / "runtime.json", dict(meta, protocol=999))
        with self.assertRaises(ValueError):
            G.verify_runtime(run)
        G.save(run / "runtime.json", meta)
        (run / "runtime/bin/appdev_routing.py").unlink()
        with self.assertRaises(OSError):
            G.verify_runtime(run)
        self.assertEqual(G.finalize(run, self.root, 0, 0), 3)
        self.assertIn("runtime snapshot missing, incompatible, or changed", G.load(run / "outcome.json")["reasons"])
        (run / "runtime.json").unlink()
        with self.assertRaises(ValueError):
            G.verify_runtime(run)

    def test_checkpoint_admission_races_and_bounded_lock(self):
        run = self.run_dir.parent / "run.transaction"
        run.mkdir()
        G.snapshot_runtime(run, BASE)
        launcher = run / "runtime/bin/appdev"
        guard = run / "runtime/bin/appdev_guard.py"
        subprocess.run([sys.executable, "-B", str(guard), "configure", str(run),
                        str(launcher), str(self.root), "local"], check=True, capture_output=True)
        self.assertEqual(G.load(run / "config.json")["checkpoint_protocol"], 2)
        (run.parent / "current").write_text(run.name + "\n")
        original_inventory = G.inventory
        with (run.parent / "run.lock").open("a") as controller:
            fcntl.flock(controller, fcntl.LOCK_EX)
            with mock.patch.dict(os.environ, {"APPDEV_DRAIN_FILE": str(run / "drain.request")}):
                for event in ("tool", "drain"):
                    with self.subTest(event=event):
                        entered, release = threading.Event(), threading.Event()
                        errors = []

                        def slow_inventory(root):
                            entered.set()
                            if not release.wait(5):
                                raise RuntimeError("fixture inventory timed out")
                            return original_inventory(root)

                        def capture():
                            try:
                                G.checkpoint_transaction(run, "finished", "fixture")
                            except Exception as exc:
                                errors.append(exc)

                        with mock.patch.object(G, "inventory", slow_inventory):
                            thread = threading.Thread(target=capture)
                            thread.start()
                            try:
                                self.assertTrue(entered.wait(5))
                                # Prove the transition lock is actually available
                                # while the inventory is blocked.
                                with G.transition_lock(run, timeout=0.2):
                                    self.assertTrue((run / "checkpoint.pending").exists())
                                    if event == "drain":
                                        (run / "drain.request").touch()
                                if event == "tool":
                                    G.hook(run, launcher, {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                                                           "tool_input": {"command": "git status"}})
                            finally:
                                release.set()
                                thread.join(5)
                        self.assertFalse(thread.is_alive())
                        self.assertEqual(len(errors), 1)
                        self.assertIn("invalidated", str(errors[0]))
                        self.assertTrue((run / "checkpoint.stale").exists())
                        self.assertFalse((run / "checkpoint.json").exists())
                G.save(run / "drain.ack", {"time": time.time()})
                G.checkpoint_transaction(run, "drained", "retry after drain")
                self.assertEqual(G.load(run / "checkpoint.json")["reason"], "drained")
                self.assertFalse((run / "checkpoint.pending").exists())
                self.assertFalse((run / "checkpoint.stale").exists())
                with G.transition_lock(run):
                    with self.assertRaises(TimeoutError):
                        with G.transition_lock(run, timeout=0.1):
                            pass

    def test_cross_worktree_lock(self):
        sentinel = Path(self.temp.name) / "busy"
        output = Path(self.temp.name) / "order"
        program = "import os,sys,time; p,o=sys.argv[1:]; fd=os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY); os.close(fd); open(o,'a').write('start\\n'); time.sleep(.35); open(o,'a').write('end\\n'); os.unlink(p)"
        args = [str(LAUNCHER), "test", "--", sys.executable, "-c", program, str(sentinel), str(output)]
        first = subprocess.Popen(args, cwd=self.root)
        second = subprocess.Popen(args, cwd=self.linked)
        self.assertEqual(first.wait(timeout=10), 0)
        self.assertEqual(second.wait(timeout=10), 0)
        self.assertEqual(output.read_text().splitlines(), ["start", "end", "start", "end"])
        failed = subprocess.run([str(LAUNCHER), "test", "--", "false"], cwd=self.root)
        self.assertEqual(failed.returncode, 1)
        self.assertEqual(subprocess.run([str(LAUNCHER), "test", "--", "true"], cwd=self.linked).returncode, 0)

    def test_lock_survives_a_command_that_reuses_its_descriptor(self):
        probe = 'exec 7>&-; if flock -n "$1" true; then exit 9; fi'
        done = subprocess.run([str(LAUNCHER), "test", "--", "bash", "-c", probe, "probe",
                               str(self.root / ".git/appdev/test.lock")], cwd=self.root)
        self.assertEqual(done.returncode, 0)

    def test_busy_lock_says_the_command_did_not_run(self):
        ready = Path(self.temp.name) / "ready"
        program = "import sys,time; open(sys.argv[1],'w').close(); time.sleep(3)"
        holder = subprocess.Popen([str(LAUNCHER), "test", "--", sys.executable, "-c", program, str(ready)], cwd=self.root)
        self.addCleanup(holder.wait)
        for _ in range(200):
            if ready.exists():
                break
            time.sleep(.02)
        marker = Path(self.temp.name) / "ran"
        blocked = subprocess.run([str(LAUNCHER), "test", "--", "touch", str(marker)], cwd=self.linked,
                                 env=dict(os.environ, APPDEV_TEST_LOCK_WAIT="0"), capture_output=True, text=True)
        self.assertEqual(blocked.returncode, 75)
        self.assertIn("did not run", blocked.stderr)
        self.assertFalse(marker.exists())
        self.assertEqual(holder.wait(timeout=10), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
