#!/usr/bin/env bash
# Capture only our generated, silent demo on an isolated wlroots output.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ${1:-} != --inside ]]; then
    tools/build.sh
    mkdir -p qa .cache/video
    exec tools/with-stage.sh tools/record-preview.sh --inside
fi
[[ -n ${SILVERFACE_PRIVATE_STAGE:-} && $SILVERFACE_PRIVATE_STAGE == "$XDG_RUNTIME_DIR" ]]
export DBUS_SESSION_BUS_ADDRESS="unix:path=$XDG_RUNTIME_DIR/no-media-bus"
export QSG_INFO=1
work=$(mktemp -d .cache/video/capture.XXXXXX)
app=''
rec=''
stop_capture() {
    if [[ -n $rec ]]; then
        kill -INT "$rec" 2>/dev/null || true
        wait "$rec" || true
        rec=
    fi
    if [[ -n $app ]]; then
        kill -TERM "$app" 2>/dev/null || true
        wait "$app" || true
        app=
    fi
}
trap 'stop_capture; rm -rf -- "$work"' EXIT
for attempt in {1..4}; do
    echo "wf-recorder take $attempt"
    trace="$work/$attempt.jsonl"
    build/silverface-hifi-rack --output HEADLESS-1 --demo --fixed-step \
        --diagnostics "$trace" >"$work/demo.log" 2>&1 &
    app=$!
    for _ in {1..160}; do
        if [[ -s $trace ]]; then break; fi
        sleep .02
    done
    [[ -s $trace ]] || { cat "$work/demo.log"; exit 1; }
    sleep .18
    wf-recorder -y -o HEADLESS-1 -c libx264rgb -p preset=ultrafast -p crf=0 \
        -x bgr0 -f "$work/raw.mkv" >"$work/rec.log" 2>&1 &
    rec=$!
    sleep 11.4
    kill -INT "$rec" || { cat "$work/rec.log"; exit 1; }
    wait "$rec"
    rec=
    stop_capture
    if grep -Ei 'qrc:/src/|failed to (compile|link|create|load)|shader error|invalid shader|binding loop|ReferenceError' "$work/demo.log"; then
        echo "Rendering failure during capture" >&2
        exit 1
    fi
    # Some wlroots headless versions schedule 60 Hz at 16 ms intervals.
    # The demo advances exactly 1/60 s per frame. Preserve the sequence of
    # original frames and assign one presentation tick to each, with no
    # frame interpolation, dropping or duplication for rate conversion.
    ffmpeg -loglevel error -y -i "$work/raw.mkv" \
        -vf 'settb=1/60,setpts=N,scale=in_range=full:out_range=tv:out_color_matrix=bt709:flags=lanczos+accurate_rnd,format=yuv420p' \
        -colorspace bt709 -color_primaries bt709 -color_trc bt709 \
        -fps_mode cfr -r 60 -c:v libx264 -preset veryfast -crf 16 \
        -frames:v 660 -movflags +faststart "$work/preview.mp4"
    if python3 tools/check-video.py "$work/preview.mp4" --report "$work/video.json"; then
        mv "$work/preview.mp4" qa/preview_60fps.mp4
        mv "$work/video.json" qa/video.json
        echo 'Verified qa/preview_60fps.mp4'
        exit 0
    fi
    echo "Discarding take $attempt after failed video checks" >&2
done
exit 1
