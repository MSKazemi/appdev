#!/usr/bin/env bash
# Local, offline smoke tests. The fake Claude does not execute any real agent work.
set -euo pipefail
# Fixture repositories must not inherit the developer's global Git config or
# hooks (for example init.templateDir or core.hooksPath identity guards).
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
base=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
appdev="$base/bin/appdev"
work=$(mktemp -d)
mkdir "$work/tmp"; export TMPDIR="$work/tmp"  # run scratch directories stay inside the fixture
pid=''
cleanup() {
  if [[ -n "$pid" ]]; then kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; fi
  rm -rf -- "$work"
}
trap cleanup EXIT
mkdir -p "$work/fake" "$work/target"
cat > "$work/fake/claude" <<'FAKE'
#!/usr/bin/env bash
set -euo pipefail
case "${1:-}" in
  --version) printf '%s\n' "${FAKE_VERSION:-2.1.330} (Claude Code)"; exit 0 ;;
  auth) [[ ${FAKE_CLAUDE_AUTH_FAIL:-0} == 0 ]] || exit 1
        printf '{"loggedIn":true,"authMethod":"%s","apiProvider":"%s","subscriptionType":"%s"}\n' "${FAKE_AUTH_METHOD:-claude.ai}" "${FAKE_PROVIDER:-firstParty}" "${FAKE_SUBSCRIPTION-max}"; exit 0 ;;
esac
printf '%s\n' "$@" > "$APPDEV_DRAIN_FILE.args"
[[ "$CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS" == 0 && "$CLAUDE_CODE_DISABLE_ADVISOR_TOOL" == 1 ]]
[[ "$CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH" == 1 && "$CLAUDE_CODE_FORK_SUBAGENT" == 0 ]]
[[ "$CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS" == "$((APPDEV_MAX_DEVELOPERS+2))" ]]
[[ "$CLAUDE_CODE_SUBAGENT_MODEL" == haiku && "$CLAUDE_CODE_SUBAGENT_MODEL_FORCE" == 0 ]]
[[ "$CLAUDE_CODE_DISABLE_BACKGROUND_TASKS" == 1 && "$CLAUDE_CODE_DISABLE_AGENT_VIEW" == 1 ]]
[[ "$CLAUDE_CODE_DISABLE_WORKFLOWS" == 1 ]]
settings=''
while [[ $# -gt 0 ]]; do
  if [[ $1 == --settings ]]; then settings=$2; break; fi
  shift
done
[[ -s "$settings" ]]
run_hook() {
  python3 -c 'import json,shlex,subprocess,sys; cfg=json.load(open(sys.argv[1])); command=cfg["hooks"][sys.argv[2]][0]["hooks"][0]["command"]; p=subprocess.run(shlex.split(command),input=sys.stdin.read(),text=True,capture_output=True,check=True); print(p.stdout.strip())' "$settings" "$1"
}
printf '%s' '{"hook_event_name":"SessionStart"}' | run_hook SessionStart >/dev/null

printf '%s\n' "$APPDEV_MAX_DEVELOPERS" > "$APPDEV_DRAIN_FILE.slots"
{ git remote get-url --push --all origin; git remote get-url --all origin; printf '%s\n' "${GH_TOKEN-unset}"; } > "$APPDEV_DRAIN_FILE.push"
if [[ $APPDEV_PUBLICATION_MODE == local ]]; then
  if git push origin HEAD >/dev/null 2>"$APPDEV_DRAIN_FILE.pusherr"; then exit 97; fi
  grep -q 'appdev-local-no-push' "$APPDEV_DRAIN_FILE.pusherr"
fi
printf '%s\n' '{"type":"system","subtype":"init","model":"claude-sonnet-test"}' '{"type":"assistant","message":{"model":"claude-sonnet-test","content":[{"type":"tool_use","id":"agent1","name":"Agent","input":{"description":"Implement issue 1","model":"haiku","prompt":"SECRET_PROMPT"}}]}}' '{"type":"system","subtype":"task_started","task_id":"worker1","task_type":"local_agent","description":"Implement issue 1"}' '{"type":"assistant","parent_tool_use_id":"agent1","message":{"model":"claude-haiku-test","content":[{"type":"tool_use","name":"Bash","input":{"description":"Run targeted tests","command":"SECRET_COMMAND"}}]}}' '{"type":"user","message":{"content":[{"type":"tool_result","content":"SECRET_RESULT"}]}}'
: > "$APPDEV_DRAIN_FILE.ready"
for ((i=0;i<200;i++)); do
  if [[ -f "$APPDEV_DRAIN_FILE" ]]; then
    sleep 0.4
    if [[ ${FAKE_INTERRUPTED:-0} == 1 ]]; then
      printf '%s\n' '{"type":"system","subtype":"task_updated","task_id":"worker1","patch":{"status":"killed"}}' '{"type":"result","subtype":"success"}'
      exit 0
    fi
    if [[ ${FAKE_NO_CHECKPOINT:-0} == 1 ]]; then
      printf '%s\n' '{"type":"system","subtype":"task_notification","task_id":"worker1","status":"completed"}' '{"type":"result","subtype":"success"}'
      exit 0
    fi
    "$APPDEV_LAUNCHER" ack >&2
    "$APPDEV_LAUNCHER" checkpoint drained 'Fake CI pending; worker changes preserved.' >&2
    stop_result=$(printf '%s' '{"hook_event_name":"Stop","background_tasks":[],"session_crons":[]}' | run_hook Stop)
    [[ $stop_result == '{}' ]]
    printf '%s\n' '{"type":"system","subtype":"task_notification","task_id":"worker1","status":"completed"}' '{"type":"user","message":{"content":[{"type":"tool_result","tool_use_id":"agent1","is_error":false}]}}' '{"type":"result","subtype":"success","result":"fake worker completed drain"}'
    exit "${FAKE_EXIT:-0}"
  fi
  sleep 0.05
done
exit 124
FAKE
cat > "$work/fake/gh" <<'FAKE'
#!/usr/bin/env bash
set -euo pipefail
case "$1 $2" in
  'auth status') [[ ${FAKE_GH_AUTH_FAIL:-0} == 0 ]] || exit 1
    [[ " $* " != *' --json '* ]] || printf '%s\n' "${FAKE_GH_TOKEN_SOURCE:-GH_TOKEN}" ;;
  'repo view') [[ ${FAKE_REPO_FAIL:-0} == 0 ]] || exit 1
    printf '%s\t%s\t%s\n' "${FAKE_REPO:-example/test-app}" "${FAKE_BRANCH:-main}" "${FAKE_PERMISSION:-WRITE}" ;;
  'issue list')
    python3 - "$@" <<'PY'
import datetime as dt
import json
import os
import sys
args = sys.argv[1:]
assert args[:4] == ["issue", "list", "--repo", "github.com/example/test-app"], args
assert os.environ["GH_PROMPT_DISABLED"] == "1"
assert args[4:] in (
    ["--state", "open", "--limit", "1000", "--json", "number,title,state,stateReason,closedAt"],
    ["--state", "closed", "--limit", "1000", "--json", "number,title,state,stateReason,closedAt"],
)
state = args[5]
if os.getenv("FAKE_ISSUE_FAIL"):
    print("private diagnostic", file=sys.stderr)
    sys.exit(1)
if os.getenv("FAKE_ISSUE_BAD"):
    print("invalid")
    sys.exit(0)
now = dt.datetime.now(dt.timezone.utc).isoformat()
rows = [{"number": 11, "title": "open issue", "state": "OPEN"}] if state == "open" else [
    {"number": 10, "title": "fixed\x1b\nissue", "state": "CLOSED", "stateReason": "COMPLETED", "closedAt": now},
    {"number": 9, "title": "old", "state": "CLOSED", "stateReason": "COMPLETED", "closedAt": "2020-01-01T00:00:00Z"},
    {"number": 8, "title": "duplicate", "state": "CLOSED", "stateReason": "DUPLICATE", "closedAt": now},
    {"number": 7, "title": "unknown", "state": "CLOSED", "stateReason": None, "closedAt": now},
]
if os.getenv("FAKE_ISSUE_CAP") and state == "open":
    rows = [{"number": n, "title": "open", "state": "OPEN"} for n in range(1001, 2001)]
if os.getenv("FAKE_ISSUE_OVERLAP") and state == "open":
    rows[0]["number"] = 10
json.dump(rows, sys.stdout)
PY
    ;;
  'pr list') printf 'PR #123 OPEN\n' ;;
  'run list') printf 'CI #456 pending\n' ;;
  *) exit 99 ;;
esac
FAKE
chmod +x "$work/fake/claude" "$work/fake/gh"
export PATH="$work/fake:$PATH"
export APPDEV_COLOR=never
unset CLAUDE_CODE_OAUTH_TOKEN
unset ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN ANTHROPIC_AWS_API_KEY ANTHROPIC_BASE_URL ANTHROPIC_PROFILE ANTHROPIC_FEDERATION_RULE_ID
unset CLAUDE_CODE_USE_BEDROCK CLAUDE_CODE_USE_VERTEX CLAUDE_CODE_USE_FOUNDRY CLAUDE_CODE_USE_ANTHROPIC_AWS CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD
cd "$work/target"
git init -q
git -c user.name=Test -c user.email=test@example.invalid commit -q --allow-empty -m initial
git remote add origin https://github.com/example/test-app.git
git worktree add -q -b second "$work/linked"
state="$(git rev-parse --path-format=absolute --git-common-dir)/appdev"
wait_ready() {
  local run
  for ((i=0;i<200;i++)); do
    if [[ -f "$state/current" ]]; then
      run="$state/$(cat "$state/current")"
      if [[ -f "$run/drain.request.ready" ]]; then printf '%s\n' "$run"; return 0; fi
    fi
    sleep 0.05
  done
  return 1
}
expect_fail() { if "$@" >/dev/null 2>&1; then printf 'expected failure: %s\n' "$*" >&2; exit 1; fi; }
[[ $(bash "$appdev" check) == PREFLIGHT_OK:* ]]
[[ ! -e "$state" ]] # check must not create a run or lock directory
# A checkout without a commit identity is reported; one with it is not.
GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 bash "$appdev" check 2>&1 >/dev/null | grep -Fq 'no Git commit identity'
git config user.email test@example.invalid
GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 bash "$appdev" check 2>&1 >/dev/null | grep -Fq 'no Git commit identity'
git config user.name Test
if GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 bash "$appdev" check 2>&1 >/dev/null | grep -Fq 'no Git commit identity'; then
  echo 'identity warning shown although the checkout has one' >&2; exit 1
fi
git config --unset user.email
git config --unset user.name
# Issue snapshots do not depend on a run or initialize any AppDev state.
issue_snapshot=$(TZ=UTC bash "$appdev" issues)
[[ $issue_snapshot == *'APPDEV ISSUES | example/test-app'*'Open issues: 1'*'Closed as completed: 2'*'Closed not planned / duplicate: 1'*'Closed with unknown reason: 1'*'local time): 1'*'#10'*'#9 '* ]]
[[ $issue_snapshot != *$'\033'* && $issue_snapshot != *'#8 '* && $issue_snapshot != *'#7 '* ]]
issue_snapshot=$(cd "$work"; TZ=UTC bash "$appdev" --repo linked issues --today)
[[ $issue_snapshot == *'Completed today (sample):'*'#10'* && $issue_snapshot != *'#9 '* ]]
issue_snapshot=$(FAKE_ISSUE_CAP=1 bash "$appdev" issues)
[[ $issue_snapshot == *'Open issues: 1000'*'1000-issue limit reached'* ]]
for issue_failure in FAKE_ISSUE_FAIL FAKE_ISSUE_BAD FAKE_ISSUE_OVERLAP; do
  if env "$issue_failure=1" bash "$appdev" issues > "$work/issue.out" 2> "$work/issue.err"; then
    echo 'invalid issue snapshot accepted' >&2; exit 1
  fi
  [[ ! -s "$work/issue.out" && $(cat "$work/issue.err") != *'private diagnostic'* ]]
done
expect_fail bash "$appdev" issues --unknown
expect_fail bash "$appdev" issues --watch --follow
expect_fail bash "$appdev" issues --today --today
expect_fail bash "$appdev" --repo "$work/nonexistent" issues
# Interrupt the viewer only after its first complete snapshot is visible.
# A fixed short timeout can interrupt slow CI before the fake queries finish.
python3 - "$appdev" <<'PY'
import os
import signal
import subprocess
import sys
import tempfile
import time
with tempfile.TemporaryFile() as output:
    proc = subprocess.Popen(["bash", sys.argv[1], "issues", "--watch", "--today"],
                            env=dict(os.environ, TZ="UTC"), stdout=output, start_new_session=True)
    try:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            data = os.pread(output.fileno(), 65536, 0)
            if b"See appdev status --github" in data:
                break
            assert proc.poll() is None, "issue viewer exited before its first snapshot"
            time.sleep(0.05)
        else:
            raise AssertionError("issue viewer did not render a snapshot")
        assert b"Completed today (sample):" in data and b"#10 " in data
        os.killpg(proc.pid, signal.SIGINT)
        assert proc.wait(timeout=10) == 0
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
PY
[[ ! -e "$state" ]]
printf 'PASS read-only issue snapshots, closure reasons, local-day filter, cap, watch and failure handling\n'
FAKE_CLAUDE_AUTH_FAIL=1 expect_fail bash "$appdev" start
FAKE_AUTH_METHOD=api_key expect_fail bash "$appdev" check
FAKE_PROVIDER=bedrock expect_fail bash "$appdev" check
FAKE_SUBSCRIPTION='' expect_fail bash "$appdev" check
FAKE_AUTH_METHOD=oauth_token FAKE_SUBSCRIPTION='' CLAUDE_CODE_OAUTH_TOKEN=fake bash "$appdev" check >/dev/null
FAKE_GH_AUTH_FAIL=1 expect_fail bash "$appdev" check
FAKE_REPO_FAIL=1 expect_fail bash "$appdev" check
FAKE_REPO=other/repo expect_fail bash "$appdev" check
FAKE_BRANCH=develop expect_fail bash "$appdev" check
FAKE_PERMISSION=READ expect_fail bash "$appdev" check
FAKE_VERSION=2.1.260 expect_fail bash "$appdev" check
out=$(APPDEV_EFFORT=extreme bash "$appdev" start 1 2>&1) && { printf 'invalid effort accepted\n' >&2; exit 1; }
[[ $out == *'APPDEV_EFFORT must be'* ]]
ANTHROPIC_AUTH_TOKEN=fake expect_fail bash "$appdev" check
CLAUDE_CODE_USE_BEDROCK=1 expect_fail bash "$appdev" check
git remote set-url --push origin https://github.com/example/other.git
expect_fail bash "$appdev" check
git remote set-url --push origin https://github.com/example/test-app.git
git remote set-url --add --push origin https://github.com/example/other.git
expect_fail bash "$appdev" check
git remote set-url --delete --push origin https://github.com/example/other.git
git config --unset-all remote.origin.pushurl
git remote set-url origin https://user:secret@github.com/example/test-app.git
expect_fail bash "$appdev" check
git remote set-url origin https://github.com/example/test-app.git
[[ $(bash "$appdev" status) == NOT_RUNNING* ]]
expect_fail bash "$appdev" start 0
expect_fail bash "$appdev" start 7
expect_fail bash "$appdev" start 2 extra
expect_fail bash "$appdev" start 1 --issues=
expect_fail bash "$appdev" start 1 --issues=0
expect_fail bash "$appdev" start 1 --issues=1,
expect_fail bash "$appdev" start 1 --issues=a
expect_fail bash "$appdev" start 1 --issues=1 --issues=2
expect_fail bash "$appdev" start 1 --allow-opus --allow-opus
expect_fail bash "$appdev" start 1 --unattended --unattended
expect_fail bash "$appdev" start 1 --hours=0
expect_fail bash "$appdev" start 1 --hours=25
expect_fail bash "$appdev" start 1 --hours=1 --hours=2
expect_fail bash "$appdev" start 1 --review-specialist=code-simplifier
expect_fail bash "$appdev" start 1 --review-specialist=code-reviewer --review-specialist=pr-test-analyzer
expect_fail bash "$appdev" start 1 --publish --review-specialist=code-reviewer
expect_fail bash "$appdev" start 1 --publish --native-sandbox
expect_fail bash "$appdev" start 1 --publish --native-metrics
expect_fail bash "$appdev" start 1 --native-metrics --native-metrics
FAKE_VERSION=2.1.284 expect_fail bash "$appdev" start 1 --native-sandbox
ANTHROPIC_API_KEY=fake expect_fail bash "$appdev" start
[[ $(bash "$appdev" stop) == "No active appdev launcher; nothing to drain." ]]
printf 'PASS read-only preflight, auth/version/provider/target guards and argument validation\n'
# Start through a disposable copy so a real installation update can be
# simulated without altering the source checkout or its other tests.
install="$work/install version"
mkdir -p "$install/bin"
cp "$base"/bin/appdev* "$install/bin/"
cp "$base/AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md" "$install/"
CLAUDE_CODE_DISABLE_WORKFLOWS=0 bash "$install/bin/appdev" start 3 > "$work/first.log" 2>&1 & pid=$!
run1=$(wait_ready)
[[ -s "$run1/runtime.json" ]]
cmp "$install/bin/appdev" "$run1/runtime/bin/appdev"
cmp "$install/bin/appdev_guard.py" "$run1/runtime/bin/appdev_guard.py"
cmp "$install/AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md" "$run1/runtime/AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md"
grep -Fq "$run1/runtime/bin/appdev" "$run1/drain.request.args"
[[ $(cat "$run1/drain.request.slots") == 3 ]]
grep -Fxq -- '--permission-mode' "$run1/drain.request.args"
grep -Fxq -- 'dontAsk' "$run1/drain.request.args"
grep -Fxq -- '--append-subagent-system-prompt' "$run1/drain.request.args"
grep -Fxq -- '--setting-sources' "$run1/drain.request.args"
grep -Fxq -- 'project,local' "$run1/drain.request.args"
grep -Fxq -- '--strict-mcp-config' "$run1/drain.request.args"
grep -Fxq -- '--effort' "$run1/drain.request.args"
grep -Fxq -- 'high' "$run1/drain.request.args"
grep -Fq -- '/goal Completion condition (local publication mode): every eligible backlog issue is either prepared locally' "$run1/drain.request.args"
grep -Fq -- 'verifying main are outside local mode and are not required for completion' "$run1/drain.request.args"
# The goal holds only the completion condition: short and free of run paths
# (Claude Code rejects goals over 4000 characters). Run details go in the brief.
goal_arg=$(grep -F -- '/goal ' "$run1/drain.request.args")
(( ${#goal_arg} < 1500 )) || { printf 'goal too long: %s\n' "${#goal_arg}" >&2; exit 1; }
[[ $goal_arg != *"$run1"* ]]
grep -Fxq -- "$run1/brain-prompt.md" "$run1/drain.request.args"
cmp <(head -c "$(wc -c < "$run1/runtime/AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md")" "$run1/brain-prompt.md") "$run1/runtime/AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md"
grep -Fq -- '## This run' "$run1/brain-prompt.md"
grep -Fq -- "Drain marker: $run1/drain.request." "$run1/brain-prompt.md"
grep -Fq -- "cd WORKTREE_PATH && $run1/runtime/bin/appdev test -- COMMAND" "$run1/brain-prompt.md"
grep -Fq -- "$run1/before.json" "$run1/brain-prompt.md"
grep -Fq -- 'Publication mode: local.' "$run1/brain-prompt.md"
if grep -Fq -- 'is merged with main verified' "$run1/drain.request.args"; then printf 'wrong completion condition for run1\n' >&2; exit 1; fi
# SSH pushes are refused whatever the URL looks like; fetches reach the
# operator's SSH command. Unblockable push URLs are reported.
(
  # shellcheck disable=SC2034
  root="$work/pushblock"; run="$work/push block run"; die() { exit 1; }
  mkdir -p "$run"; git init -q "$root"
  git -C "$root" -c user.name=Test -c user.email=test@example.invalid commit -q --allow-empty -m initial
  printf '#!/bin/sh\necho "$*" >> "%s"\nexit 1\n' "$work/ssh.log" > "$work/fake-ssh"; chmod +x "$work/fake-ssh"
  export GIT_SSH_COMMAND="$work/fake-ssh" GIT_SSH_VARIANT=ssh
  eval "$(sed -n '/^block_pushes() {/,/^}/p' "$appdev")"
  block_pushes
  for url in deploy@host.invalid:o/r.git host.invalid:o/r.git; do
    [[ $(git -C "$root" push "$url" HEAD 2>&1 || true) == *'pushes are blocked in a local run'* ]]
  done
  [[ ! -e "$work/ssh.log" ]]
  git -C "$root" ls-remote host.invalid:o/r.git >/dev/null 2>&1 || true
  grep -q 'git-upload-pack' "$work/ssh.log"
  git -C "$root" remote add origin https://github.com/example/test-app.git
  git -C "$root" config remote.origin.pushurl https://github.com/example/test-app.git
  git -C "$root" config url.git@host.invalid:.pushInsteadOf https://host.invalid/
  unset GIT_CONFIG_COUNT
  warnings=$(block_pushes 2>&1)
  [[ $warnings == *'has pushInsteadOf rules'*'remote origin are NOT blocked'* ]]
)
# Local mode: git itself refuses the push, while fetch URLs stay untouched.
[[ $(cat "$run1/drain.request.push") == 'appdev-local-no-push://blocked/'*$'\n''https://github.com/example/test-app.git'$'\n'* ]]
[[ $(bash "$appdev" status) == RUNNING* ]]
for ((i=0;i<200;i++)); do
  if [[ -f "$run1/progress.json" ]] && grep -q 'claude-haiku-test' "$run1/progress.json"; then break; fi
  sleep 0.05
done
snapshot=$(bash "$appdev" status --github)
[[ $snapshot == *'Brain model (reported): claude-sonnet-test'* && $snapshot == *'Worker models observed: claude-haiku-test'* ]]
[[ $snapshot == *'Reported non-terminal tasks: 1'* && $snapshot == *'PR #123 OPEN'* && $snapshot == *'CI #456 pending'* ]]
[[ $(bash "$appdev" logs) == *'[AGENT REQUEST] Implement issue 1; requested model: haiku'* ]]
[[ $(bash "$appdev" logs --raw) == *'SECRET_PROMPT'* ]]
if grep -q 'SECRET_' "$run1/activity.log"; then echo 'raw payload leaked into activity log' >&2; exit 1; fi
[[ $(stat -c %a "$run1/events.jsonl") == 600 ]]
[[ $(stat -c %a "$run1/progress.json") == 600 ]]
agent_snapshot=$(bash "$appdev" agents)
[[ $agent_snapshot == *'Configured subagent cap: 5'* && $agent_snapshot == *'Observed invocation states'* && $agent_snapshot == *'claude-haiku-test'* ]]
[[ $agent_snapshot == *'Unlinked agent task observations: 1'* ]]
[[ $(cd "$base"; bash "$appdev" --repo "$work/target" agents) == *'APPDEV AGENTS | RUNNING'*'Target checkout: '*"$work/target"*'claude-haiku-test'* ]]
printf 'PASS readable logs, observed worker status, private raw stream and optional GitHub snapshot\n'
expect_fail bash "$appdev" start 2
(cd "$work/linked"; expect_fail bash "$appdev" start 1)
printf 'PASS launch contract and shared worktree lock\n'
# Replace the shared guard atomically while the active run is still using
# its hooks. An incompatible replacement must not affect its finalization.
printf '%s\n' 'raise SystemExit("incompatible installation fixture")' > "$install/bin/guard.next"
mv "$install/bin/guard.next" "$install/bin/appdev_guard.py"
printf '\nUpdated installation prompt fixture B.\n' >> "$install/AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md"
[[ $(cd "$work/linked"; bash "$appdev" stop) == *"No process was killed"* ]]
[[ -f "$run1/drain.request" ]]
[[ $(bash "$appdev" status) == DRAIN_REQUESTED* ]]
bash "$appdev" stop >/dev/null
wait "$pid"; pid=''
[[ $(cat "$run1/exit-code") == 0 && $(cat "$run1/monitor-exit-code") == 0 ]]
[[ $(bash "$appdev" status) == NOT_RUNNING*'Outcome: CHECKPOINT_RECORDED'*'Reported non-terminal tasks: 0'* ]]
[[ $(bash "$appdev" logs) == *'fake worker completed drain'* ]]
[[ $(timeout 5s bash "$appdev" agents --watch) == *'NOT_RUNNING'* ]]
[[ $(timeout 5s bash "$appdev" agent --follow) == *'NOT_RUNNING'* ]]
expect_fail bash "$appdev" agents --unknown
[[ $(bash "$appdev" status) != *'No outcome was recorded'* ]]
# A power-off leaves a run without an outcome; status must say how to continue.
mv "$run1/outcome.json" "$run1/outcome.saved"
[[ $(bash "$appdev" status) == NOT_RUNNING*'What is going on'*'NEEDS YOU'*'appdev recover'*'No outcome was recorded'*'start --recover'* ]]
mv "$run1/outcome.saved" "$run1/outcome.json"
# A leftover process holding the run lock is named instead of only reported.
exec 6>"$state/run.lock"; flock -n 6
sleep 30 & holder=$!
exec 6>&-
[[ $(bash "$appdev" status) == *"Lock held by process $holder (sleep)"* ]]
[[ $(bash "$appdev" start 1 2>&1 || true) == *"Lock held by process $holder"*'another appdev launcher'* ]]
kill "$holder"; wait "$holder" 2>/dev/null || true
printf 'PASS cooperative stop and exit recording\n'
cmp "$base/bin/appdev_guard.py" "$run1/runtime/bin/appdev_guard.py"
if cmp -s "$install/AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md" "$run1/runtime/AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md"; then
  echo 'active prompt changed during installation upgrade' >&2; exit 1
fi
# Restore a compatible version B guard; its new prompt must appear only in
# subsequent runs. Invalid current pointers must never be overwritten.
cp "$base/bin/appdev_guard.py" "$install/bin/appdev_guard.py"
printf '%s\n' '../invalid' > "$state/current"
expect_fail bash "$appdev" start 1 --recover
[[ $(cat "$state/current") == '../invalid' ]]
printf '%s\n' "${run1##*/}" > "$state/current"
printf 'PASS active runtime snapshot survives installation replacement; invalid history preserved\n'

# Select a known application checkout from another directory; linked
# worktrees must resolve to the same Git-common run history.
[[ $(cd "$work"; bash "$appdev" --repo target agents) == *'Target checkout: '*"$work/target"*'Run: '*"${run1##*/}"* ]]
[[ $(cd "$work"; timeout 5s bash "$appdev" --repo linked agent --watch) == *'Target checkout: '*"$work/linked"*'Run: '*"${run1##*/}"* ]]
[[ $(cd "$work"; bash "$appdev" --repo target status) == NOT_RUNNING*'Target checkout: '*"$work/target"*'Outcome: CHECKPOINT_RECORDED'* ]]
[[ $(cd "$work"; bash "$appdev" --repo target status --github) == *'PR #123 OPEN'*'CI #456 pending'* ]]
(cd "$work"; bash "$appdev" --repo target logs --raw --lines 10000) > "$work/explicit-raw"
cmp "$work/explicit-raw" "$run1/events.jsonl"
mkdir "$work/no history"
git init -q "$work/no history"
empty="$work/no history/.git/appdev"
message=$(cd "$work/no history"; bash "$appdev" agents --watch)
[[ $message == 'No recorded run for target checkout:'*'appdev --repo PATH agents.'* ]]
[[ ! -e "$empty" ]]
message=$(cd "$work"; bash "$appdev" --repo 'no history' agents)
[[ $message == 'No recorded run for target checkout:'*'appdev --repo PATH agents.'* ]]
[[ ! -e "$empty" ]]
expect_fail bash "$appdev" --repo "$work/no history" logs --raw
[[ ! -e "$empty" ]]
mkdir -p "$empty"
printf '%s\n' '../outside' > "$empty/current"
if bash "$appdev" --repo "$work/no history" agents > "$work/bad-pointer.out" 2> "$work/bad-pointer.err"; then
  echo 'invalid current-run record was accepted' >&2; exit 1
fi
grep -Fq 'invalid current-run record for target checkout:' "$work/bad-pointer.err"
[[ ! -s "$work/bad-pointer.out" && $(cat "$empty/current") == '../outside' ]]
printf '%s\n' 'run.missing' > "$empty/current"
expect_fail bash "$appdev" --repo "$work/no history" agents
expect_fail bash "$appdev" --repo "$work/nonexistent" agents
expect_fail bash "$appdev" --repo ''
expect_fail bash "$appdev" --repo "$work/target" start 2
expect_fail bash "$appdev" --repo "$work/target" stop
expect_fail bash "$appdev" --repo "$work/target" test -- true
GIT_DIR="$work/no history/.git" expect_fail bash "$appdev" --repo "$work/target" agents
printf 'PASS explicit monitoring checkout, linked worktree, raw output, missing/invalid history and read-only scope\n'
FAKE_EXIT=17 bash "$install/bin/appdev" start 1 --publish > "$work/second.log" 2>&1 & pid=$!
for ((i=0;i<200;i++)); do
  if [[ $(cat "$state/current") != "${run1##*/}" ]]; then break; fi
  sleep 0.05
done
run2=$(wait_ready)
[[ $run1 != "$run2" && ! -f "$run2/drain.request" ]]
# Publish mode states its own completion condition (merged and main verified).
grep -Fq -- '/goal Completion condition (publish publication mode): every eligible backlog issue is merged with main verified' "$run2/drain.request.args"
if grep -Fq -- 'outside local mode' "$run2/drain.request.args"; then printf 'wrong completion condition for run2\n' >&2; exit 1; fi
grep -Fq -- 'Publication mode: publish.' "$run2/brain-prompt.md"
cmp "$install/AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md" "$run2/runtime/AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md"
if cmp -s "$run1/runtime/AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md" "$run2/runtime/AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md"; then
  echo 'new run did not capture updated prompt' >&2; exit 1
fi
bash "$appdev" drain >/dev/null
rc=0; wait "$pid" || rc=$?; pid=''
[[ $rc == 17 && $(cat "$run2/exit-code") == 17 && $(cat "$run2/monitor-exit-code") == 0 ]]
printf 'PASS new run isolation and failure propagation\n'
# A process that exits zero after killing an active test is not a successful drain.
expect_fail bash "$appdev" start 1
FAKE_INTERRUPTED=1 bash "$appdev" start 1 --recover --issues=4,7 --allow-opus --unattended > "$work/interrupted.log" 2>&1 & pid=$!
for ((i=0;i<200;i++)); do
  if [[ $(cat "$state/current") != "${run2##*/}" ]]; then break; fi
  sleep 0.05
done
run3=$(wait_ready)
grep -Fq -- "/goal Completion condition (local publication mode): every issue in this run's scope (#4, #7) is either prepared locally" "$state/$(cat "$state/current")/drain.request.args"
grep -Fq -- 'Issue scope: work only #4, #7.' "$state/$(cat "$state/current")/brain-prompt.md"
grep -Fq -- 'Opus is enabled by the operator' "$state/$(cat "$state/current")/brain-prompt.md"
grep -Fq -- 'Unattended run: nobody will answer' "$state/$(cat "$state/current")/brain-prompt.md"
grep -Fq -- 'Time limit: 8 hours.' "$state/$(cat "$state/current")/brain-prompt.md"
python3 -c 'import json,sys,time; c=json.load(open(sys.argv[1])); assert c["unattended"] is True and 28000 < c["deadline"]-time.time() <= 28800' "$state/$(cat "$state/current")/config.json"
bash "$appdev" stop >/dev/null
rc=0; wait "$pid" || rc=$?; pid=''
[[ $rc == 3 && $(cat "$run3/exit-code") == 0 ]]
[[ $(bash "$appdev" status) == NOT_RUNNING*'Outcome: RECOVERY_REQUIRED'*'Interrupted task events observed'* ]]
expect_fail bash "$appdev" start 1
printf 'PASS zero CLI exit with interrupted work requires recovery\n'
FAKE_NO_CHECKPOINT=1 bash "$appdev" start 1 --recover > "$work/no-checkpoint.log" 2>&1 & pid=$!
for ((i=0;i<200;i++)); do
  if [[ $(cat "$state/current") != "${run3##*/}" ]]; then break; fi
  sleep 0.05
done
run4=$(wait_ready)
bash "$appdev" stop >/dev/null
rc=0; wait "$pid" || rc=$?; pid=''
[[ $rc == 3 && $(cat "$run4/exit-code") == 0 ]]
[[ $(bash "$appdev" status) == NOT_RUNNING*'Outcome: RECOVERY_REQUIRED'*'missing or stale worktree checkpoint'* ]]
printf 'PASS zero CLI exit without checkpoint requires recovery\n'
for canonical in MSKazemi/appdev MSKazemi/aws-dev-pipeline; do
  git remote set-url origin "git@github.com:$canonical.git"
  git remote set-url --push origin "git@github.com:$canonical.git"
  out=$(bash "$appdev" start 2>&1) && { printf 'canonical self-target accepted: %s\n' "$canonical" >&2; exit 1; }
  [[ $out == *'not AppDev'* ]]
done
fork="$work/renamed fork"
git init -q "$fork"
git -C "$fork" -c user.name=Test -c user.email=test@example.invalid commit -q --allow-empty -m initial
git -C "$fork" remote add origin https://github.com/example/appdev-fork.git
mkdir -p "$fork/bin"
cp "$base/AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md" "$fork/"
cp "$base/bin/appdev_guard.py" "$fork/bin/"
out=$(cd "$fork" && FAKE_REPO=example/appdev-fork bash "$appdev" check 2>&1) && { printf 'fork self-target accepted\n' >&2; exit 1; }
[[ $out == *'not an AppDev checkout'* ]]
printf 'PASS pipeline self-target guard (canonical name and renamed fork)\n'
# Simulate a pre-monitor run record: status/stop remain compatible.
mv "$run4/progress.json" "$run4/progress.saved"
mv "$run4/activity.log" "$run4/activity.saved"
[[ $(bash "$appdev" status) == NOT_RUNNING*'Telemetry: unavailable'* ]]
[[ $(bash "$appdev" logs) == 'No log yet'* ]]
printf 'PASS backward-compatible status and missing-log handling\n'
monitor="$base/bin/appdev_monitor.py"
mkdir "$work/events"
cat <<'EVENTS' | python3 "$monitor" stream "$work/events" > "$work/rendered"
{"type":"system","subtype":"task_started","task_id":"x","run_id":"01","task_type":"local_agent","description":"Old task"}
{"type":"system","subtype":"task_notification","task_id":"x","run_id":"01","status":"completed"}
{"type":"system","subtype":"task_started","task_id":"x","run_id":"02","task_type":"local_agent","description":"Resumed task"}
{"type":"system","subtype":"task_notification","task_id":"x","run_id":"01","status":"failed"}
{"type":"system","subtype":"task_progress","task_id":"x","run_id":"02","description":"Resumed task","last_tool_name":"Read"}
{"type":"system","subtype":"task_started","task_id":"ambient","ambient":true,"description":"Hidden watcher"}
{"type":"future_event","content":"RAW_ONLY"}
not JSON
{"type":"user","message":{"content":[{"type":"tool_result","is_error":true,"content":"RAW_ONLY"}]}}
EVENTS
snapshot=$(python3 "$monitor" summary "$work/events")
[[ $snapshot == *'Reported non-terminal tasks: 1'* && $snapshot == *'Resumed task [Read]'* && $snapshot == *'Tool errors: 1'* && $snapshot == *'Unparsed stream lines: 1'* ]]
if grep -q 'RAW_ONLY\|Hidden watcher' "$work/rendered"; then echo 'unexpected raw payload or ambient task' >&2; exit 1; fi
mkdir "$work/broken-log" "$work/broken-log/events.jsonl"
rc=0
printf '%s\n' '{"type":"result","subtype":"success"}' | python3 "$monitor" stream "$work/broken-log" >/dev/null 2>&1 || rc=$?
[[ $rc == 1 && -f "$work/broken-log/progress.json" ]]
printf 'PASS malformed/unknown events, resumed task ordering and log failure reporting\n'

# Simulate a held launcher lock at the post-Claude finalization boundary.
# No live process is needed; the fixture reproduces the previously unsafe state.
late_run="$state/run.late"
mkdir "$late_run"
printf '%s\n' "${late_run##*/}" > "$state/current"
exec 7>"$state/run.lock"
flock -n 7
printf '0\n' > "$late_run/monitor-exit-code"
printf '0\n' > "$late_run/exit-code"
[[ $(bash "$appdev" status) == FINALIZING* ]]
expect_fail bash "$appdev" stop
[[ ! -e "$late_run/drain.request" ]]
APPDEV_DRAIN_FILE="$late_run/drain.request" expect_fail bash "$appdev" ack
APPDEV_DRAIN_FILE="$late_run/drain.request" expect_fail bash "$appdev" checkpoint finished late
printf '%s\n' '{"outcome":"CHECKPOINT_RECORDED","reasons":[]}' > "$late_run/outcome.json"
[[ $(bash "$appdev" status) == FINALIZED* ]]
expect_fail bash "$appdev" stop
[[ ! -e "$late_run/drain.request" ]]
# An already-admitted drain remains idempotent while finalization completes.
: > "$late_run/drain.request"
[[ $(bash "$appdev" stop) == 'Drain already requested;'* ]]
exec 7>&-
[[ $(bash "$appdev" status) == NOT_RUNNING* ]]
printf 'PASS late drain and checkpoint requests are rejected during finalization\n'

# Display modes preserve the stored plain log and exact raw bytes.
mkdir "$work/presentation"
cat > "$work/presentation-input" <<'EVENTS'
{"type":"system","subtype":"init","model":"sonnet"}
{"type":"assistant","message":{"model":"sonnet","content":[{"type":"tool_use","id":"call-a","name":"Agent","input":{"description":"Implement","model":"haiku","prompt":"PRIVATE_PAYLOAD"}}]}}
{"type":"assistant","parent_tool_use_id":"call-a","message":{"model":"haiku","content":[{"type":"tool_use","name":"Read","input":{"description":"Read file\u001b[31m","command":"PRIVATE_PAYLOAD"}}]}}
{"type":"assistant","parent_tool_use_id":"call-b","message":{"model":"sonnet","content":[{"type":"text","text":"Second worker"}]}}
{"type":"system","subtype":"task_started","task_id":"one","description":"First worker"}
{"type":"system","subtype":"task_progress","task_id":"one","last_tool_name":"Read"}
{"type":"system","subtype":"task_progress","task_id":"one","last_tool_name":"Read"}
{"type":"system","subtype":"task_notification","task_id":"one","status":"completed"}
{"type":"user","parent_tool_use_id":"call-a","message":{"content":[{"type":"tool_result","is_error":true,"content":"PRIVATE_PAYLOAD"}]}}
EVENTS
(env -u NO_COLOR TERM=xterm APPDEV_COLOR=always python3 "$monitor" stream "$work/presentation" < "$work/presentation-input") > "$work/colored"
cmp "$work/presentation-input" "$work/presentation/events.jsonl"
python3 - "$work" <<'PYTEST'
import json, hashlib, pathlib, sys
p = pathlib.Path(sys.argv[1])
plain = (p / "presentation/activity.log").read_text()
colored = (p / "colored").read_text()
progress = json.loads((p / "presentation/progress.json").read_text())
a = hashlib.sha256(b"call-a").hexdigest()[:8]
b = hashlib.sha256(b"call-b").hexdigest()[:8]
assert f"call={a} observed=haiku" in plain and f"call={b} observed=sonnet" in plain
assert f"requested model: haiku; call={a}" in plain
assert plain.count("last tool: Read") == 2  # one progress and one completion
assert "observed elapsed=" in plain and progress["events"] == 9
assert "PRIVATE_PAYLOAD" not in plain and "\x1b" not in plain
assert "\x1b" in colored and "ERROR" in colored and "OK" in colored
PYTEST
printf 'PASS worker context, repeated progress, colored output and exact private raw stream\n'
cp "$work/presentation/activity.log" "$late_run/activity.log"
cp "$work/presentation/events.jsonl" "$late_run/events.jsonl"
[[ $(bash "$appdev" logs --lines 0) == '' ]]
[[ $(timeout 30 bash "$appdev" logs --lines 0 -f 2>/dev/null) == '' ]]
[[ $(bash "$appdev" logs --lines 1 --color never) == *'[TOOL ERROR]'* ]]
[[ $(bash "$appdev" logs --lines 2 --color auto | wc -l) == 2 ]]
[[ $(env -u NO_COLOR TERM=xterm bash "$appdev" logs --lines 1 --color always) == *$'\e['* ]]
# The light theme swaps hard-to-read hues; the default stays on the 16-color set.
[[ $(env -u NO_COLOR TERM=xterm APPDEV_THEME=light bash "$appdev" logs --lines 1 --color always) == *$'\e[38;5;'* ]]
[[ $(env -u NO_COLOR TERM=xterm bash "$appdev" logs --lines 1 --color always) != *$'\e[38;5;'* ]]
[[ $(env -u NO_COLOR TERM=xterm APPDEV_THEME=light bash "$appdev" logs --lines 1 --color never) != *$'\e['* ]]
expect_fail env APPDEV_THEME=solarized bash "$appdev" logs --lines 1
[[ $(NO_COLOR=1 TERM=xterm bash "$appdev" logs --lines 1 --color always) != *$'\e['* ]]
[[ $(env -u NO_COLOR TERM=dumb bash "$appdev" logs --lines 1 --color always) != *$'\e['* ]]
bash "$appdev" logs --raw --lines 10000 --color always > "$work/raw-view"
cmp "$work/raw-view" "$late_run/events.jsonl"
for invalid in -1 10001 999999999999999999 1.5 x; do expect_fail bash "$appdev" logs --lines "$invalid"; done
expect_fail bash "$appdev" logs --lines
expect_fail bash "$appdev" logs --color unknown
# Legacy log lines may contain arbitrary text/control characters: never emit their control bytes.
printf 'old log\033[31m\007\n' >> "$late_run/activity.log"
[[ $(bash "$appdev" logs --lines 1) == 'old log [31m ' ]]
# A PTY exercises actual auto-color; a process group exercises Ctrl+C in follow mode.
python3 - "$appdev" "$late_run/activity.log" <<'PYTEST'
import errno, os, pty, select, signal, subprocess, sys, time
appdev, logfile = sys.argv[1:]
env = dict(os.environ, APPDEV_COLOR="auto", TERM="xterm")
env.pop("NO_COLOR", None)
master, slave = pty.openpty()
p = subprocess.Popen(["bash", appdev, "logs", "--lines", "3"], stdout=slave, stderr=slave, env=env)
os.close(slave)
output = b""
try:
    while True:
        ready, _, _ = select.select([master], [], [], 10)
        assert ready, "PTY viewer timed out"
        try:
            chunk = os.read(master, 8192)
        except OSError as exc:
            if exc.errno == errno.EIO:
                break
            raise
        if not chunk:
            break
        output += chunk
    assert p.wait(timeout=10) == 0 and b"\x1b[" in output
finally:
    os.close(master)
    if p.poll() is None:
        p.kill(); p.wait()
# A finished run is shown once; the viewer exits on its own instead of hanging.
done = subprocess.run(["bash", appdev, "logs", "--lines", "1", "--follow", "--color", "never"], capture_output=True, timeout=10, env=env)
assert done.returncode == 0 and done.stdout.count(b"\n") == 1, done
assert b"Stopped following" in done.stderr and b"\x1b" not in done.stdout
raw_done = subprocess.run(["bash", appdev, "logs", "--raw", "--lines", "1", "--follow"], capture_output=True, timeout=10, env=env)
assert raw_done.returncode == 0 and raw_done.stdout.endswith(b"\n") and b"Stopped following" not in raw_done.stdout
import contextlib, fcntl, pathlib
run = pathlib.Path(logfile).parent
state = run.parent

@contextlib.contextmanager
def active_run():
    # A held run lock without an exit record makes the selected run look active.
    (run / "exit-code").rename(run / "exit-code.hidden")
    lock = open(state / "run.lock", "a")
    fcntl.flock(lock, fcntl.LOCK_EX)
    try:
        yield lock
    finally:
        with contextlib.suppress(ValueError, OSError):
            fcntl.flock(lock, fcntl.LOCK_UN)
        lock.close()
        (run / "exit-code.hidden").rename(run / "exit-code")

with active_run() as lock, subprocess.Popen(["bash", appdev, "logs", "--lines", "0", "--follow", "--color", "never"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True, env=env) as p:
    try:
        # Repeated appends tolerate startup timing.
        for _ in range(10):
            with open(logfile, "a") as f:
                f.write("[12:00:00] [BRAIN] follow fixture\n")
            if select.select([p.stdout], [], [], 0.3)[0]:
                assert b"follow fixture" in p.stdout.readline()
                break
        else:
            raise AssertionError("follow viewer did not emit new activity")
        time.sleep(1)
        assert p.poll() is None, "viewer stopped while the run was active"
        # Releasing the lock ends the run; the viewer must then stop by itself.
        fcntl.flock(lock, fcntl.LOCK_UN)
        assert p.wait(timeout=10) == 0
        assert b"Stopped following" in p.stderr.read()
    finally:
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGKILL); p.wait()
with active_run(), subprocess.Popen(["bash", appdev, "logs", "--lines", "0", "--follow"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True, env=env) as p:
    try:
        time.sleep(1)
        # Status must not wait on the viewer; Ctrl+C stops only the viewer.
        status = subprocess.check_output(["bash", appdev, "status"], timeout=10)
        assert not status.startswith(b"NOT_RUNNING"), status[:80]
        assert p.poll() is None
        os.killpg(p.pid, signal.SIGINT)
        assert p.wait(timeout=10) == 130
    finally:
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGKILL); p.wait()
PYTEST
printf 'PASS log line bounds, legacy logs, color policy, TTY auto, run-aware follow and interruption\n'

# Read-only agent lifecycle, exact correlation and historical viewer regressions.
PYTHONDONTWRITEBYTECODE=1 python3 "$base/tests/test_appdev_agents.py"

# Routing mismatch warnings are emitted once, without changing raw events.
mkdir "$work/routing"
cat > "$work/routing-input" <<'EVENTS'
{"type":"assistant","message":{"model":"sonnet","content":[{"type":"tool_use","id":"route-a","name":"Agent","input":{"description":"routine: documentation fix","model":"haiku"}}]}}
{"type":"assistant","parent_tool_use_id":"route-a","message":{"model":"claude-sonnet-5-5","content":[]}}
{"type":"assistant","parent_tool_use_id":"route-a","message":{"model":"claude-sonnet-5-5","content":[]}}
{"type":"assistant","parent_tool_use_id":"route-a","message":{"model":"claude-haiku-5-5","content":[]}}
EVENTS
APPDEV_COLOR=never python3 "$monitor" stream "$work/routing" < "$work/routing-input" > "$work/routing-view"
cmp "$work/routing-input" "$work/routing/events.jsonl"
[[ $(grep -c '\[ROUTING WARN\]' "$work/routing-view") == 1 ]]
PYTHONPATH="$base/bin" python3 - "$work/routing" <<'PYTEST'
import json, pathlib, sys
from appdev_routing import comparison
p = pathlib.Path(sys.argv[1])
r = json.loads((p / "progress.json").read_text())["agent_registry"]
assert comparison(r["calls"]["route-a"]) == "MISMATCH"
PYTEST
printf 'PASS requested/observed mismatch warning and sticky model-family evidence\n'

# A startup inventory may be slow. The operator must be able to request
# drain before Claude is launched, without waiting for that inspection.
startup_target="$work/startup-target"
mkdir "$startup_target"
git -C "$startup_target" init -q
git -C "$startup_target" -c user.name=Test -c user.email=test@example.invalid commit -q --allow-empty -m initial
git -C "$startup_target" remote add origin https://github.com/example/test-app.git
startup_gate="$work/startup-gate"
mkdir "$startup_gate"
startup_install="$work/startup-install"
mkdir -p "$startup_install/bin"
cp "$base"/bin/appdev* "$startup_install/bin/"
cp "$base/AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md" "$startup_install/"
python3 - "$startup_install/bin/appdev_guard.py" <<'PYTEST'
import pathlib, sys
p = pathlib.Path(sys.argv[1])
s = p.read_text()
anchor = "def inventory(root):\n"
assert s.count(anchor) == 1
p.write_text(s.replace(anchor, anchor + '''    gate = os.environ.get("APPDEV_FIXTURE_INVENTORY_GATE")
    if gate:
        gate = Path(gate)
        (gate / "entered").touch()
        deadline = time.monotonic() + 10
        while not (gate / "release").exists():
            if time.monotonic() > deadline:
                raise ValueError("fixture inventory timed out")
            time.sleep(0.02)
'''))
PYTEST
(cd "$startup_target"; APPDEV_FIXTURE_INVENTORY_GATE="$startup_gate" bash "$startup_install/bin/appdev" start 1) > "$work/startup.log" 2>&1 & pid=$!
for ((i=0;i<200;i++)); do
  [[ ! -e "$startup_gate/entered" ]] || break
  sleep 0.05
done
[[ -e "$startup_gate/entered" ]]
startup_state="$startup_target/.git/appdev"
startup_run="$startup_state/$(cat "$startup_state/current")"
[[ $(timeout 4s bash "$appdev" --repo "$startup_target" status) == STARTING* ]]
(cd "$startup_target"; timeout 4s bash "$appdev" stop) >/dev/null
[[ -e "$startup_run/drain.request" ]]
touch "$startup_gate/release"
rc=0; wait "$pid" || rc=$?; pid=''
[[ $rc != 0 && ! -e "$startup_run/drain.request.ready" ]]
[[ $(bash "$appdev" --repo "$startup_target" status) == NOT_RUNNING*'Claude was not launched.'* ]]
printf 'PASS stop during slow startup inventory cancels before Claude admission\n'
# ship is a publish run over prepared work; --clean runs only after verification.
ship_target="$work/ship-target"
git init -q -b main "$ship_target"
git -C "$ship_target" -c user.name=Test -c user.email=test@example.invalid commit -q --allow-empty -m initial
git -C "$ship_target" remote add origin https://github.com/example/test-app.git
git -C "$ship_target" branch prepared
for bad in 'ship --issues=1' 'ship --branches=a;b' 'start --clean' 'start --publish --branches=prepared' 'clean --force'; do
  read -r -a words <<< "$bad"
  if (cd "$ship_target"; bash "$appdev" "${words[@]}") > "$work/bad.log" 2>&1; then echo "accepted: $bad" >&2; exit 1; fi
done
if (cd "$ship_target"; bash "$appdev" ship --branches=missing) > "$work/bad.log" 2>&1; then exit 1; fi
grep -q 'no local branch named missing' "$work/bad.log"
(cd "$ship_target"; bash "$appdev" ship 1 --branches=prepared --clean) > "$work/ship.log" 2>&1 & pid=$!
state="$ship_target/.git/appdev"
ship_run=$(wait_ready)
grep -Fq -- '/goal Completion condition (publish publication mode): every listed branch (prepared) is merged with main verified' "$ship_run/drain.request.args"
grep -Fq -- 'start no new backlog branches' "$ship_run/drain.request.args"
if grep -Fq -- 'recorded as delivered' "$ship_run/drain.request.args"; then exit 1; fi
if grep -Fq -- '- Earlier verified run:' "$ship_run/brain-prompt.md"; then exit 1; fi  # no earlier run
grep -Fq -- '- Ship run: publish work that is already prepared' "$ship_run/brain-prompt.md"
grep -Fq -- 'Ship scope: only the local branches prepared' "$ship_run/brain-prompt.md"
[[ -s "$ship_run/runtime/bin/appdev_clean.py" && -s "$ship_run/runtime/bin/appdev_evidence.py" ]]
scratch=$(cat "$ship_run/scratch")
[[ -d $scratch && $(stat -c %a "$scratch") == 700 && $scratch/ != "$ship_target"/* ]]
python3 - "$ship_run/settings.json" "$scratch" <<'PY'
import json, sys
allow = json.load(open(sys.argv[1]))["permissions"]["allow"]
assert allow == [f"{tool}(/{sys.argv[2]}/**)" for tool in ("Read", "Write", "Edit")], allow
PY
grep -Fq -- "- Scratch directory: $scratch" "$ship_run/brain-prompt.md"
grep -Fq -- "private scratch directory $scratch" "$ship_run/drain.request.args"
if (cd "$ship_target"; bash "$appdev" clean --yes) > "$work/bad.log" 2>&1; then exit 1; fi
grep -q 'a run is active' "$work/bad.log"
(cd "$ship_target"; bash "$appdev" stop) >/dev/null
wait "$pid" || true; pid=''
grep -q 'Cleanup skipped' "$work/ship.log"  # the operator stopped this run
if grep -q 'Scratch files kept' "$work/ship.log"; then [[ -d $scratch ]]; rm -rf -- "$scratch"; else [[ ! -e $scratch ]]; fi
git -C "$ship_target" show-ref --verify --quiet refs/heads/prepared
printf 'PASS ship scope, option checks and cleanup gating\n'
for bad in 'queue add' 'queue add --until 23:00 --hours=2' 'queue add --until 23:00 --recover' 'queue add --until 23:00 --clean' 'queue add --until nonsense' 'queue frob'; do
  read -r -a words <<< "$bad"
  if (cd "$ship_target"; bash "$appdev" "${words[@]}") > "$work/bad.log" 2>&1; then echo "accepted: $bad" >&2; exit 1; fi
done
later=$(date -d '+3 hours' '+%Y-%m-%d %H:%M')
(cd "$ship_target"; bash "$appdev" queue add --until "$later" ship --branches=prepared) > "$work/queue.log"
(cd "$ship_target"; bash "$appdev" queue status) > "$work/queue.log"
grep -q 'Command: ship --branches=prepared' "$work/queue.log"
(cd "$ship_target"; bash "$appdev" stop) > "$work/queue.log"
grep -q 'Queue stop requested' "$work/queue.log"
(cd "$ship_target"; bash "$appdev" queue run) > "$work/queue.log"
grep -q 'Queue stopped: operator stop' "$work/queue.log"
if (cd "$ship_target"; APPDEV_QUEUED=1 bash "$appdev" start --recover) > "$work/bad.log" 2>&1; then exit 1; fi
grep -q 'queue stop requested' "$work/bad.log"
(cd "$ship_target"; bash "$appdev" queue unit) > "$work/queue.log"
grep -q '^ExecStart=".*appdev" queue run$' "$work/queue.log"
(cd "$ship_target"; bash "$appdev" queue cancel) >/dev/null
printf 'PASS queue options, stop and unit\n'
# A separate fake-CLI pilot verifies the opt-in launch configuration; it
# deliberately does not pretend to exercise bubblewrap or a real OTLP exporter.
pilot_target="$work/native-pilot"
mkdir -p "$pilot_target"
git -C "$pilot_target" init -q
git -C "$pilot_target" -c user.name=Test -c user.email=test@example.invalid commit -q --allow-empty -m initial
git -C "$pilot_target" remote add origin https://github.com/example/test-app.git
for executable in bwrap socat; do
  printf '%s\n' '#!/usr/bin/env bash' 'exit 0' > "$work/fake/$executable"
  chmod +x "$work/fake/$executable"
done
# A keyring-only gh token cannot be read by sandboxed commands: refuse early.
(cd "$pilot_target"; FAKE_GH_TOKEN_SOURCE=keyring expect_fail bash "$appdev" start 1 --native-sandbox)
(cd "$pilot_target"; FAKE_GH_TOKEN_SOURCE=keyring bash "$appdev" start 1 --native-sandbox 2>&1 || true) | grep -Fq 'export a scoped GH_TOKEN'
[[ ! -e "$pilot_target/.git/appdev/current" ]]
(cd "$pilot_target"; bash "$appdev" start 1 --review-specialist=pr-test-analyzer --native-sandbox --native-metrics) > "$work/native-pilot.log" 2>&1 & pid=$!
state="$pilot_target/.git/appdev"
pilot_run=$(wait_ready)
python3 - "$pilot_run/settings.json" "$pilot_run/config.json" <<'PY'
import json
import sys
settings = json.load(open(sys.argv[1]))
config = json.load(open(sys.argv[2]))
assert config["native_pilots"] == {"review_specialist": "pr-test-analyzer", "sandbox": True, "metrics": True}
assert settings["sandbox"]["failIfUnavailable"] is True
assert settings["sandbox"]["allowUnsandboxedCommands"] is False
assert settings["env"]["OTEL_METRICS_EXPORTER"] == "otlp"
assert settings["env"]["OTEL_EXPORTER_OTLP_METRICS_ENDPOINT"] == "http://127.0.0.1:4318/v1/metrics"
assert settings["env"]["OTEL_LOGS_EXPORTER"] == "none"
assert "enabledPlugins" not in settings
PY
grep -Fq 'pr-review-toolkit:pr-test-analyzer' "$pilot_run/brain-prompt.md"
grep -Fq 'A language server (LSP) is rooted at the shared checkout' "$pilot_run/drain.request.args"
[[ $(bash "$appdev" --repo "$pilot_target" status) == *'Native pilot requests (not verified): review=pr-test-analyzer; sandbox=on; metrics=on'* ]]
(cd "$pilot_target"; bash "$appdev" stop) >/dev/null
wait "$pid"; pid=''
[[ $(bash "$appdev" --repo "$pilot_target" status) == *'Outcome: CHECKPOINT_RECORDED'* ]]
printf 'PASS local native pilot configuration and cooperative fake-CLI drain\n'
# The lock holder is named while it holds the lock, and a stale record is not.
git init -q -b main "$work/holder"
(
  cd "$work/holder"
  unset APPDEV_DRAIN_FILE
  bash "$appdev" test -- bash -c ': > ready; for ((i=0;i<400;i++)); do [[ -f release ]] && exit 0; sleep 0.05; done' &
  holder=$!
  for ((i=0;i<200;i++)); do [[ -f ready ]] && break; sleep 0.05; done
  rc=0; message=$(APPDEV_TEST_LOCK_WAIT=0 bash "$appdev" test -- true 2>&1) || rc=$?
  [[ $rc == 75 && $message == *"Test lock held by process $holder "*'started outside a run'*"worktree: $work/holder"*'command: bash -c'* ]]
  [[ $(stat -c %a .git/appdev/test.holder) == 600 ]]
  [[ $(bash "$appdev" status) == *"Test lock held by process $holder "* ]]
  : > release; wait "$holder"
  [[ ! -e .git/appdev/test.holder ]]
  printf '%s\n' 999999999 1 old /old stale-command > .git/appdev/test.holder
  exec 6>>.git/appdev/test.lock; flock 6
  message=$(APPDEV_TEST_LOCK_WAIT=0 bash "$appdev" test -- true 2>&1) || true
  [[ $message == *'No current holder record'* && $message != *stale-command* ]]
)
printf 'PASS test lock holder is named and stale records are ignored\n'
(
  cd "$work/holder"
  unset APPDEV_DRAIN_FILE
  rm -f .git/appdev/test.holder
  rc=0; out=$(bash "$appdev" test --tail 2 -- bash -c 'printf "one\ntwo\nthree\n"; exit 7' 2>"$work/tail.err") || rc=$?
  [[ $rc == 7 && $out == $'two\nthree' ]]
  log=$(sed -n 's/.*full test output: //p' "$work/tail.err")
  [[ $(head -n 1 "$log") == one && $(stat -c %a "$log") == 600 ]]
  rc=0; bash "$appdev" test --tail 0 -- true 2>/dev/null || rc=$?
  [[ $rc == 1 ]]
)
printf 'PASS tail output keeps the full private log and the exit status\n'
