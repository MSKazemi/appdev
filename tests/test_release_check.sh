#!/usr/bin/env bash
set -euo pipefail
# Fixture repositories must not inherit the developer's global Git config or
# hooks (for example init.templateDir or core.hooksPath identity guards).
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
base=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
w=$(mktemp -d)
trap 'rm -rf "$w"' EXIT
repo=$w/repo
mkdir -p "$repo"/{scripts,bin,tests} "$w/fake"
cp "$base/scripts/check-release.sh" "$repo/scripts/check-release.sh"
cat > "$repo/bin/appdev" <<'STUB'
#!/usr/bin/env bash
exit 0
STUB
printf 'pass\n' > "$repo/bin/appdev_guard.py"
printf 'pass\n' > "$repo/bin/appdev_monitor.py"
printf '#!/usr/bin/env bash\nexit "${FAKE_TEST_RC:-0}"\n' > "$repo/tests/test_appdev.sh"
printf 'pass\n' > "$repo/tests/test_appdev_guard.py"
printf 'pass\n' > "$repo/tests/test_appdev_dashboard.py"
printf 'pass\n' > "$repo/tests/test_appdev_clean.py"
printf 'pass\n' > "$repo/tests/test_appdev_report.py"
printf 'pass\n' > "$repo/tests/test_appdev_evidence.py"
printf 'pass\n' > "$repo/tests/test_appdev_queue.py"
printf 'exit 0\n' > "$repo/install.sh"
printf 'exit 0\n' > "$repo/tests/test_install.sh"
cat > "$w/fake/gitleaks" <<'STUB'
#!/usr/bin/env bash
set -euo pipefail
printf '%s\n' "$1" >> "$FAKE_SCANS"
case "$1" in
 version) echo 8.test ;;
 git|dir)
   found=0
   for a in "$@"; do [[ $a != --redact=100 ]] || found=1; done
   [[ $found == 1 ]]
   [[ ${FAKE_FAIL_SCAN:-none} != "$1" ]]
   ;;
 *) exit 99 ;;
esac
STUB
chmod +x "$w/fake/gitleaks"
export FAKE_SCANS="$w/scans"
export PATH="$w/fake:$PATH"
cd "$repo"
git init -q -b main
git add .
git -c user.name=Test -c user.email=test@example.invalid -c commit.gpgsign=false commit -qm fixture
git update-ref refs/remotes/origin/main HEAD
head=$(git rev-parse HEAD)
check() { bash scripts/check-release.sh "$@"; }
expect_fail() { if "$@" > "$w/fail.log" 2>&1; then echo 'unexpected success' >&2; exit 1; fi; }
[[ $(check --offline) == *"OFFLINE_CHECK_PASS: $head"* ]]
[[ ! -e $FAKE_SCANS ]]
[[ $(check --release) == *"LOCAL_RELEASE_CHECK_PASS: $head"* ]]
[[ $(cat "$FAKE_SCANS") == $'version\ngit\ndir' ]]
printf 'PASS offline and release invocation with redaction and both scan modes\n'
FAKE_FAIL_SCAN=git expect_fail check --release
FAKE_FAIL_SCAN=dir expect_fail check --release
FAKE_TEST_RC=7 expect_fail check --offline
expect_fail check --unknown
printf 'PASS scan failures and regression failures prevent success\n'
printf 'dirty\n' > untracked
expect_fail check --release
rm untracked
git update-ref -d refs/remotes/origin/main
expect_fail check --release
git update-ref refs/remotes/origin/main HEAD
git checkout -qb other
expect_fail check --release
git checkout -q main
git clone -q --depth 1 "file://$repo" "$w/shallow"
(cd "$w/shallow"; expect_fail check --release; grep -q "full Git history is required" "$w/fail.log")
printf 'PASS clean main, matching fetched remote and full-history checks\n'
