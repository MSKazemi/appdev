#!/usr/bin/env bash
# Offline install and update tests against a local copy of this repository.
set -euo pipefail
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
base=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
w=$(mktemp -d)
trap 'rm -rf -- "$w"' EXIT
g() { git -C "$w/origin" -c user.name=Test -c user.email=test@example.invalid -c commit.gpgsign=false -c tag.gpgsign=false "$@"; }
mkdir -p "$w/origin"
cp -R "$base/bin" "$base/scripts" "$base/install.sh" "$base/AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md" "$w/origin/"
find "$w/origin" -name __pycache__ -prune -exec rm -rf -- {} +
git init -q -b main "$w/origin"
mv "$w/origin/scripts/update.sh" "$w/update.sh"
g add -A; g commit -qm old; g tag v0.3.2-alpha
mv "$w/update.sh" "$w/origin/scripts/update.sh"
g add -A; g commit -qm installable
export APPDEV_REPO_URL="$w/origin" APPDEV_HOME="$w/data dir/appdev" APPDEV_BIN_DIR="$w/bin"
out=$(bash "$base/install.sh")
[[ $out == *'No release with update support yet; using main.'*'Installed: '* ]]
[[ $("$w/bin/appdev" help) == *'appdev version | update'* ]]
[[ $("$w/bin/appdev" version) == *"Location: $APPDEV_HOME"* ]]
printf 'PASS install through a symlink, skipping a release without an updater\n'
g commit -q --allow-empty -m next; g tag v0.4.0-alpha
g commit -q --allow-empty -m release; g tag v0.4.0
g commit -q --allow-empty -m unreleased
[[ $("$w/bin/appdev" update --check) == *'Update available: '*'(v0.4.0)'* ]]
[[ $("$w/bin/appdev" update) == *'Updated: '*'-> v0.4.0 '* ]]
[[ $("$w/bin/appdev" version) == 'appdev v0.4.0'$'\n'* ]]
[[ $("$w/bin/appdev" update) == *'Up to date: v0.4.0 (release channel).'* ]]
[[ $("$w/bin/appdev" update --main) == *'(main)'* ]]
g commit -q --allow-empty -m more
[[ $("$w/bin/appdev" update) == *'Updated: '*'(main)'* ]]
[[ $("$w/bin/appdev" update --release) == *'-> v0.4.0 '* ]]
printf 'PASS release and main channels, version order and update check\n'
printf 'local\n' > "$APPDEV_HOME/local-file"
if "$w/bin/appdev" update > "$w/fail" 2>&1; then exit 1; fi
grep -q 'local changes' "$w/fail"; rm "$APPDEV_HOME/local-file"
if bash "$w/origin/bin/appdev" update > "$w/fail" 2>&1; then exit 1; fi
grep -q 'development checkout' "$w/fail"
bash "$base/install.sh" >/dev/null
mkdir -p "$w/other"; printf 'mine\n' > "$w/other/appdev"
if APPDEV_BIN_DIR="$w/other" bash "$base/install.sh" > "$w/fail" 2>&1; then exit 1; fi
[[ $(cat "$w/other/appdev") == mine ]]
if APPDEV_HOME="$w/other" APPDEV_BIN_DIR="$w/bin2" bash "$base/install.sh" > "$w/fail" 2>&1; then exit 1; fi
printf 'PASS local changes, development checkouts and unrelated files are left alone\n'
