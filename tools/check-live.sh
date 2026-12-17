#!/usr/bin/env bash
# Exercise actual clients and actual mouse delivery, with no desktop output,
# audio device, session bus or player configuration shared with the user.
set -euo pipefail
cd "$(dirname "$0")/.."
tools/build.sh
tools/build-pointer.sh
if [[ -f /usr/lib/mpv-mpris/mpris.so ]]; then
    plugin=/usr/lib/mpv-mpris/mpris.so
else
    plugin="$PWD/.cache/mpris/usr/lib/mpv-mpris/mpris.so"
    if [[ ! -f $plugin ]]; then
        mkdir -p .cache/mpris
        (cd .cache/mpris && apt-get download mpv-mpris && dpkg-deb -x mpv-mpris*.deb .)
    fi
fi
tools/private-audio.sh tools/with-stage.sh python3 tools/check-live.py "$plugin"
