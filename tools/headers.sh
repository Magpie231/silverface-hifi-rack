#!/usr/bin/env bash
# Optional build-only Debian fallback. Never run apt install or touch /usr.
set -euo pipefail
cd "$(dirname "$0")/.."
if pkg-config --exists "libpipewire-0.3 >= 1.2"; then exit 0; fi
cache="$PWD/.cache/headers"
version=$(dpkg-query -W -f='${Version}' "libpipewire-0.3-0t64:$(dpkg --print-architecture)")
mkdir -p "$cache"
cd "$cache"
if [[ -f usr/include/pipewire-0.3/pipewire/filter.h &&
      -f usr/include/spa-0.2/spa/param/audio/format-utils.h &&
      $(cat .version 2>/dev/null || true) == "$version" ]]; then exit 0; fi
tmp=$(mktemp -d "$cache/unpack.XXXXXX")
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
apt-get download "libpipewire-0.3-dev=$version" "libspa-0.2-dev=$version"
for archive in *.deb; do dpkg-deb -x "$archive" "$cache"; done
printf '%s\n' "$version" > "$cache/.version"
