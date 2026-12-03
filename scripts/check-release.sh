#!/usr/bin/env bash
# Offline verification and opt-in, read-only release secret scan.
set -euo pipefail
umask 077
fail() { printf 'RELEASE_CHECK_FAILED: %s\n' "$*" >&2; exit 1; }
usage() { printf 'Usage: bash scripts/check-release.sh [--offline|--release]\n'; }
case "${1:---offline}" in
  --offline) mode=offline ;;
  --release) mode=release ;;
  -h|--help) usage; exit 0 ;;
  *) usage >&2; exit 2 ;;
esac
[[ $# -le 1 ]] || { usage >&2; exit 2; }
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd -- "$root"
for cmd in git python3 flock; do command -v "$cmd" >/dev/null || fail "$cmd is required"; done
[[ $(git rev-parse --show-toplevel) == "$root" ]] || fail 'run the script from a real AppDev checkout'
head=$(git rev-parse --verify HEAD)
printf 'Checking base commit: %s\n' "$head"
status=$(git status --porcelain=v1 --untracked-files=all) || fail 'cannot inspect working tree'
if [[ $mode == offline && -n $status ]]; then
  printf 'Note: offline results apply to the current working tree, not necessarily the committed snapshot.\n'
fi
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
if [[ $mode == release ]]; then
  command -v gitleaks >/dev/null || fail 'install a current trusted Gitleaks CLI; do not skip the scan'
  command -v tar >/dev/null || fail 'tar is required for the release-tree scan'
  [[ $(git rev-parse --is-shallow-repository) == false ]] || fail 'full Git history is required'
  [[ $(git symbolic-ref --quiet --short HEAD) == main ]] || fail 'release check requires main'
  [[ $(git rev-parse --verify refs/remotes/origin/main) == "$head" ]] || fail 'main must equal fetched origin/main; fetch and reconcile first'
  [[ -z $status ]] || fail 'release check requires a clean working tree'
  # Extend built-in rules without honoring repository suppression comments
  # or local .gitleaksignore files. No raw report is saved.
  printf '[extend]\nuseDefault = true\n' > "$tmp/gitleaks.toml"
  : > "$tmp/.gitleaksignore"
  scan_flags=(--config "$tmp/gitleaks.toml" --gitleaks-ignore-path "$tmp/.gitleaksignore" --ignore-gitleaks-allow --redact=100 --exit-code 1 --no-banner --max-decode-depth 2)
  printf 'Gitleaks version: '; gitleaks version
  printf 'Scanning all locally available refs and history (including merge diffs).\n'
  gitleaks git "${scan_flags[@]}" --log-opts='--all --full-history -m' "$root" || fail 'history scan found candidates or failed; review locally before release'
  printf 'Scanning an exported copy of the exact committed release tree.\n'
  mkdir "$tmp/tree"
  git archive --format=tar "$head" | tar -xf - -C "$tmp/tree"
  gitleaks dir "${scan_flags[@]}" "$tmp/tree" || fail 'release-tree scan found candidates or failed; review locally before release'
fi
printf 'Running offline regression checks (fake Claude/GitHub CLIs).\n'
bash -n bin/appdev
for script in tests/*.sh scripts/*.sh; do bash -n "$script"; done
PYTHONPYCACHEPREFIX="$tmp/pycache" python3 -m py_compile bin/*.py tests/*.py
PYTHONDONTWRITEBYTECODE=1 bash tests/test_appdev.sh
PYTHONDONTWRITEBYTECODE=1 python3 tests/test_appdev_guard.py
PYTHONDONTWRITEBYTECODE=1 python3 tests/test_appdev_dashboard.py
PYTHONDONTWRITEBYTECODE=1 python3 tests/test_appdev_clean.py
PYTHONDONTWRITEBYTECODE=1 python3 tests/test_appdev_report.py
PYTHONDONTWRITEBYTECODE=1 python3 tests/test_appdev_evidence.py
PYTHONDONTWRITEBYTECODE=1 python3 tests/test_appdev_queue.py
bash -n install.sh
PYTHONDONTWRITEBYTECODE=1 bash tests/test_install.sh
[[ $(git rev-parse HEAD) == "$head" ]] || fail 'HEAD changed during verification'
if [[ $mode == release ]]; then
  status=$(git status --porcelain=v1 --untracked-files=all) || fail 'cannot inspect final working tree'
  [[ -z $status ]] || fail 'working tree changed during verification'
  printf 'LOCAL_RELEASE_CHECK_PASS: %s\n' "$head"
  printf 'Still review remote refs, issues, attachments, author metadata, license rights, live acceptance and GitHub CI before publishing.\n'
else
  printf 'OFFLINE_CHECK_PASS: %s\n' "$head"
fi
