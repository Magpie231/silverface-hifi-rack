#!/usr/bin/env bash
# Use a system sway when available. Debian already ships the wlroots
# dependencies with wf-recorder on this host, so only the CLI is needed.
set -euo pipefail
cd "$(dirname "$0")/.."
if command -v sway >/dev/null && command -v swaymsg >/dev/null; then exit 0; fi
mkdir -p .cache/sway
cd .cache/sway
if [[ ! -x usr/bin/sway || ! -x usr/bin/swaymsg ]]; then
    apt-get download sway
    dpkg-deb -x sway_*.deb .
fi
usr/bin/sway --version
