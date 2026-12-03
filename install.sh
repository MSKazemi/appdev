#!/usr/bin/env bash
# Install AppDev for the current user, or update an existing installation.
# Usage: install.sh [--main]   (default: follow the latest release)
set -euo pipefail
die() { printf 'appdev install: %s\n' "$*" >&2; exit 1; }
channel=''
case "${1:-}" in
  '') ;;
  --main) channel=main ;;
  --release) channel=release ;;
  -h|--help) printf 'Usage: install.sh [--main|--release]\n'; exit 0 ;;
  *) die 'unknown option' ;;
esac
[[ $# -le 1 ]] || die 'unexpected arguments'
url=${APPDEV_REPO_URL:-https://github.com/MSKazemi/appdev.git}
home=${APPDEV_HOME:-${XDG_DATA_HOME:-$HOME/.local/share}/appdev}
bindir=${APPDEV_BIN_DIR:-$HOME/.local/bin}
[[ $home == /* && $bindir == /* ]] || die 'APPDEV_HOME and APPDEV_BIN_DIR must be absolute paths'
for cmd in git bash python3 flock readlink; do command -v "$cmd" >/dev/null || die "$cmd is required"; done
link="$bindir/appdev"
if [[ -e $link || -L $link ]]; then
  [[ -L $link && $(readlink -- "$link") == "$home/bin/appdev" ]] || die "$link already exists and is not this installation; move it first"
fi
if [[ -e $home ]]; then
  [[ $(git -C "$home" config --local --get appdev.installed 2>/dev/null || true) == true ]] ||
    die "$home exists and was not created by this installer"
else
  mkdir -p -- "$(dirname -- "$home")"
  git clone --quiet -- "$url" "$home" || die 'clone failed'
  git -C "$home" config appdev.installed true
  git -C "$home" config appdev.channel release
fi
[[ -z $channel ]] || git -C "$home" config appdev.channel "$channel"
# The updater from the fetched main branch also handles releases that predate it.
git -C "$home" fetch --quiet origin main || die 'fetch failed'
updater=$(mktemp)
trap 'rm -f -- "$updater"' EXIT
git -C "$home" show FETCH_HEAD:scripts/update.sh > "$updater" || die 'main has no updater'
bash "$updater" "$home"
mkdir -p -- "$bindir"
ln -sfn -- "$home/bin/appdev" "$link"
printf 'Installed: %s -> %s\n' "$link" "$home/bin/appdev"
case ":$PATH:" in *":$bindir:"*) ;; *) printf 'Add %s to PATH to run appdev by name.\n' "$bindir" ;; esac
