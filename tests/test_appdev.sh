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
printf '%s\n' "$@" > "$APPDEV_DRAIN_FILE.args"
[[ "$CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS" == 0 && "$CLAUDE_CODE_DISABLE_ADVISOR_TOOL" == 1 ]]
printf '%s\n' "$APPDEV_MAX_DEVELOPERS" > "$APPDEV_DRAIN_FILE.slots"
: > "$APPDEV_DRAIN_FILE.ready"
for ((i=0;i<200;i++)); do
  if [[ -f "$APPDEV_DRAIN_FILE" ]]; then
    sleep 0.4
    printf 'fake worker completed drain\n'
    exit "${FAKE_EXIT:-0}"
  fi
  sleep 0.05
done
exit 124
FAKE
printf '#!/usr/bin/env bash\nexit 0\n' > "$work/fake/gh"
chmod +x "$work/fake/claude" "$work/fake/gh"
export PATH="$work/fake:$PATH"
unset ANTHROPIC_API_KEY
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
[[ $(bash "$appdev" status) == NOT_RUNNING* ]]
expect_fail bash "$appdev" start 0
expect_fail bash "$appdev" start 7
expect_fail bash "$appdev" start 2 extra
ANTHROPIC_API_KEY=fake expect_fail bash "$appdev" start
[[ $(bash "$appdev" stop) == "No active appdev launcher; nothing to drain." ]]
printf 'PASS preflight, argument validation and API key guard\n'
bash "$appdev" start 3 > "$work/first.log" 2>&1 & pid=$!
run1=$(wait_ready)
[[ $(cat "$run1/drain.request.slots") == 3 ]]
grep -Fxq -- '--permission-mode' "$run1/drain.request.args"
grep -Fxq -- 'dontAsk' "$run1/drain.request.args"
grep -Fq -- '/goal Execute the existing eligible' "$run1/drain.request.args"
[[ $(bash "$appdev" status) == RUNNING* ]]
expect_fail bash "$appdev" start 2
(cd "$work/linked"; expect_fail bash "$appdev" start 1)
printf 'PASS launch contract and shared worktree lock\n'
[[ $(cd "$work/linked"; bash "$appdev" stop) == *"No process was killed"* ]]
[[ -f "$run1/drain.request" ]]
[[ $(bash "$appdev" status) == DRAIN_REQUESTED* ]]
bash "$appdev" stop >/dev/null
wait "$pid"; pid=''
[[ $(cat "$run1/exit-code") == 0 ]]
[[ $(bash "$appdev" status) == NOT_RUNNING* ]]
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
[[ $rc == 17 && $(cat "$run2/exit-code") == 17 ]]
printf 'PASS new run isolation and failure propagation\n'
git remote set-url origin git@github.com:MSKazemi/aws-dev-pipeline.git
expect_fail bash "$appdev" start
printf 'PASS pipeline self-target guard\n'
