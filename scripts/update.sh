#!/usr/bin/env bash
# Move an installed AppDev to the newest release or to main.
# Usage: update.sh INSTALL_DIR [--check] [--main|--release]
set -euo pipefail
# Everything runs inside main so replacing this file mid-update is harmless.
main() {
  die() { printf 'appdev update: %s\n' "$*" >&2; exit 1; }
  local home=$1 check=0 channel='' target label old new option
  shift
  for option in "$@"; do
    case $option in
      --check) check=1 ;;
      --main) channel=main ;;
      --release) channel=release ;;
      *) die 'usage: appdev update [--check] [--main|--release]' ;;
    esac
  done
  [[ $(git -C "$home" config --local --get appdev.installed 2>/dev/null || true) == true ]] ||
    die "this is a development checkout, not an installation; use git pull in $home"
  [[ -z $(git -C "$home" status --porcelain) ]] || die "local changes in $home; nothing was updated"
  local saved
  saved=$(git -C "$home" config --local --get appdev.channel || printf release)
  channel=${channel:-$saved}
  git -C "$home" fetch --quiet --tags --force origin '+refs/heads/main:refs/remotes/origin/main' || die 'fetch failed; nothing was updated'
  label=''
  if [[ $channel == release ]]; then
    label=$(git -C "$home" -c versionsort.suffix=-alpha -c versionsort.suffix=-beta -c versionsort.suffix=-rc \
      tag --list 'v[0-9]*' --sort=-v:refname --merged refs/remotes/origin/main | sed -n 1p)
    # A release without the updater would strand the installation.
    if [[ -z $label ]] || ! git -C "$home" cat-file -e "refs/tags/$label:scripts/update.sh" 2>/dev/null; then
      printf 'No release with update support yet; using main.\n'
      label=''
    fi
  fi
  if [[ -n $label ]]; then target="refs/tags/$label^{commit}"; else target='refs/remotes/origin/main^{commit}'; label=main; fi
  old=$(git -C "$home" describe --tags --always HEAD)
  new=$(git -C "$home" describe --tags --always "$target")
  if (( check )); then
    if [[ $(git -C "$home" rev-parse HEAD) == $(git -C "$home" rev-parse "$target") ]]; then
      printf 'Up to date: %s (%s channel).\n' "$old" "$channel"
    else
      printf 'Update available: %s -> %s (%s). Run: appdev update\n' "$old" "$new" "$label"
    fi
    return 0
  fi
  git -C "$home" checkout --quiet --detach "$target" || die 'checkout failed'
  git -C "$home" config appdev.channel "$channel"
  if [[ $old == "$new" ]]; then printf 'Up to date: %s (%s channel).\n' "$new" "$channel"
  else printf 'Updated: %s -> %s (%s). Changes: %s/CHANGELOG.md\nRuns already started keep their own pinned copy.\n' "$old" "$new" "$label" "$home"; fi
}
main "$@"; exit
