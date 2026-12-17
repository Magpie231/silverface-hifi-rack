#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
stage="${1:-all}"
case "$stage" in
    all|idle|playing_audacious|playing_mpv|paused|seeking_ff|peak_clip) ;;
    *) echo "Expected all or a cue name in assets/cues.json" >&2; exit 2;;
esac
if [[ ${2:-} != --inside ]]; then
    if [[ ! -x build/silverface-hifi-rack ]]; then tools/build.sh; fi
    cmake --build build --parallel 6
    exec tools/with-stage.sh tools/snap-stage.sh "$stage" --inside
fi
[[ "$WAYLAND_DISPLAY" == wayland-* && -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY" ]]
export DBUS_SESSION_BUS_ADDRESS="unix:path=$XDG_RUNTIME_DIR/no-media-bus"
export QSG_INFO=1
mkdir -p qa .cache/capture
names=("$stage")
if [[ $stage == all ]]; then
    names=(idle playing_audacious playing_mpv paused seeking_ff peak_clip)
fi
for name in "${names[@]}"; do
    png=".cache/capture/$name.png"
    log=".cache/capture/$name.log"
    rm -f "$png"
    if ! timeout -k 3 18 build/silverface-hifi-rack --output HEADLESS-1 --cue "$name" --snapshot "$png" >"$log" 2>&1; then
        cat "$log" >&2; exit 1
    fi
    if grep -Ei 'qrc:/src/|failed to (compile|link|create|load)|shader error|invalid shader|binding loop|is not a function|undefined|ReferenceError' "$log"; then
        echo "QML or rendering failure for $name" >&2; exit 1
    fi
    python3 - "$png" <<'PY'
import sys
from PIL import Image
i=Image.open(sys.argv[1])
assert i.format=='PNG' and i.size==(1920,1080),i.size
i.verify()
PY
    mv "$png" "qa/$name.png"
    echo "Rendered $name at 1920 × 1080"
done
python3 tools/check-stills.py "$stage"
