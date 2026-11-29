#!/usr/bin/env bash
# Local, offline smoke tests. The fake Claude does not execute any real agent work.
set -euo pipefail
base=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
appdev="$base/bin/appdev"
work=$(mktemp -d)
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
printf '%s\n' '{"type":"system","subtype":"init","model":"claude-sonnet-test"}' '{"type":"assistant","message":{"model":"claude-sonnet-test","content":[{"type":"tool_use","name":"Agent","input":{"description":"Implement issue 1","model":"haiku","prompt":"SECRET_PROMPT"}}]}}' '{"type":"system","subtype":"task_started","task_id":"worker1","task_type":"local_agent","description":"Implement issue 1"}' '{"type":"assistant","parent_tool_use_id":"agent1","message":{"model":"claude-haiku-test","content":[{"type":"tool_use","name":"Bash","input":{"description":"Run targeted tests","command":"SECRET_COMMAND"}}]}}' '{"type":"user","message":{"content":[{"type":"tool_result","content":"SECRET_RESULT"}]}}'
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
    printf '%s\n' '{"type":"system","subtype":"task_notification","task_id":"worker1","status":"completed"}' '{"type":"result","subtype":"success","result":"fake worker completed drain"}'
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
  'auth status') [[ ${FAKE_GH_AUTH_FAIL:-0} == 0 ]] ;;
  'repo view') [[ ${FAKE_REPO_FAIL:-0} == 0 ]] || exit 1
    printf '%s\t%s\t%s\n' "${FAKE_REPO:-example/test-app}" "${FAKE_BRANCH:-main}" "${FAKE_PERMISSION:-WRITE}" ;;
  'pr list') printf 'PR #123 OPEN\n' ;;
  'run list') printf 'CI #456 pending\n' ;;
  *) exit 99 ;;
esac
FAKE
chmod +x "$work/fake/claude" "$work/fake/gh"
export PATH="$work/fake:$PATH"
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
FAKE_CLAUDE_AUTH_FAIL=1 expect_fail bash "$appdev" start
FAKE_AUTH_METHOD=api_key expect_fail bash "$appdev" check
FAKE_PROVIDER=bedrock expect_fail bash "$appdev" check
FAKE_SUBSCRIPTION= expect_fail bash "$appdev" check
FAKE_AUTH_METHOD=oauth_token FAKE_SUBSCRIPTION= CLAUDE_CODE_OAUTH_TOKEN=fake bash "$appdev" check >/dev/null
FAKE_GH_AUTH_FAIL=1 expect_fail bash "$appdev" check
FAKE_REPO_FAIL=1 expect_fail bash "$appdev" check
FAKE_REPO=other/repo expect_fail bash "$appdev" check
FAKE_BRANCH=develop expect_fail bash "$appdev" check
FAKE_PERMISSION=READ expect_fail bash "$appdev" check
FAKE_VERSION=2.1.260 expect_fail bash "$appdev" check
ANTHROPIC_AUTH_TOKEN=fake expect_fail bash "$appdev" check
CLAUDE_CODE_USE_BEDROCK=1 expect_fail bash "$appdev" check
git remote set-url --push origin https://github.com/example/other.git
expect_fail bash "$appdev" check
git remote set-url --push origin https://github.com/example/test-app.git
git remote set-url --add --push origin https://github.com/example/other.git
expect_fail bash "$appdev" check
git remote set-url --delete --push origin https://github.com/example/other.git
git remote set-url origin https://user:secret@github.com/example/test-app.git
expect_fail bash "$appdev" check
git remote set-url origin https://github.com/example/test-app.git
[[ $(bash "$appdev" status) == NOT_RUNNING* ]]
expect_fail bash "$appdev" start 0
expect_fail bash "$appdev" start 7
expect_fail bash "$appdev" start 2 extra
ANTHROPIC_API_KEY=fake expect_fail bash "$appdev" start
[[ $(bash "$appdev" stop) == "No active appdev launcher; nothing to drain." ]]
printf 'PASS read-only preflight, auth/version/provider/target guards and argument validation\n'
bash "$appdev" start 3 > "$work/first.log" 2>&1 & pid=$!
run1=$(wait_ready)
[[ $(cat "$run1/drain.request.slots") == 3 ]]
grep -Fxq -- '--permission-mode' "$run1/drain.request.args"
grep -Fxq -- 'dontAsk' "$run1/drain.request.args"
grep -Fxq -- '--append-subagent-system-prompt' "$run1/drain.request.args"
grep -Fq -- '/goal Execute the existing eligible' "$run1/drain.request.args"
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
printf 'PASS readable logs, observed worker status, private raw stream and optional GitHub snapshot\n'
expect_fail bash "$appdev" start 2
(cd "$work/linked"; expect_fail bash "$appdev" start 1)
printf 'PASS launch contract and shared worktree lock\n'
[[ $(cd "$work/linked"; bash "$appdev" stop) == *"No process was killed"* ]]
[[ -f "$run1/drain.request" ]]
[[ $(bash "$appdev" status) == DRAIN_REQUESTED* ]]
bash "$appdev" stop >/dev/null
wait "$pid"; pid=''
[[ $(cat "$run1/exit-code") == 0 && $(cat "$run1/monitor-exit-code") == 0 ]]
[[ $(bash "$appdev" status) == NOT_RUNNING*'Outcome: CHECKPOINT_RECORDED'*'Reported non-terminal tasks: 0'* ]]
[[ $(bash "$appdev" logs) == *'fake worker completed drain'* ]]
printf 'PASS cooperative stop and exit recording\n'
FAKE_EXIT=17 bash "$appdev" start 1 > "$work/second.log" 2>&1 & pid=$!
for ((i=0;i<200;i++)); do
  if [[ $(cat "$state/current") != "${run1##*/}" ]]; then break; fi
  sleep 0.05
done
run2=$(wait_ready)
[[ $run1 != "$run2" && ! -f "$run2/drain.request" ]]
bash "$appdev" drain >/dev/null
rc=0; wait "$pid" || rc=$?; pid=''
[[ $rc == 17 && $(cat "$run2/exit-code") == 17 && $(cat "$run2/monitor-exit-code") == 0 ]]
printf 'PASS new run isolation and failure propagation\n'
# A process that exits zero after killing an active test is not a successful drain.
expect_fail bash "$appdev" start 1
FAKE_INTERRUPTED=1 bash "$appdev" start 1 --recover > "$work/interrupted.log" 2>&1 & pid=$!
for ((i=0;i<200;i++)); do
  if [[ $(cat "$state/current") != "${run2##*/}" ]]; then break; fi
  sleep 0.05
done
run3=$(wait_ready)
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
git remote set-url origin git@github.com:MSKazemi/aws-dev-pipeline.git
git remote set-url --push origin git@github.com:MSKazemi/aws-dev-pipeline.git
expect_fail bash "$appdev" start
printf 'PASS pipeline self-target guard\n' 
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
