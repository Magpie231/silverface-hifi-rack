#!/usr/bin/env bash
# Isolated headless wlroots display. Never pick an existing Wayland socket.
set -euo pipefail
cd "$(dirname "$0")/.."
tools/stage-deps.sh
if ! command -v sway >/dev/null; then export PATH="$PWD/.cache/sway/usr/bin:$PATH"; fi
tmp=$(mktemp -d)
export XDG_RUNTIME_DIR="$tmp"
export SILVERFACE_PRIVATE_STAGE="$tmp"
unset DISPLAY WAYLAND_DISPLAY WAYLAND_SOCKET SWAYSOCK
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_LIBINPUT_NO_DEVICES=1
export XDG_CONFIG_HOME="$tmp/config" XDG_CACHE_HOME="$tmp/cache"
if [[ -z ${WLR_RENDER_DRM_DEVICE:-} ]]; then
    # Choose the AMD render node with the most VRAM, never a KMS card.
    max=0
    for node in /sys/class/drm/renderD*; do
        if [[ -r "$node/device/mem_info_vram_total" ]]; then
            read -r bytes < "$node/device/mem_info_vram_total"
            if ((bytes > max)); then
                max=$bytes
                export WLR_RENDER_DRM_DEVICE="/dev/dri/${node##*/}"
            fi
        fi
    done
fi
if [[ -n ${WLR_RENDER_DRM_DEVICE:-} ]]; then
    export WLR_RENDERER="${STAGE_RENDERER:-gles2}"
else
    export WLR_RENDERER="${STAGE_RENDERER:-pixman}"
fi
export QT_QPA_PLATFORM=wayland QSG_RHI_BACKEND=opengl
export QT_SCALE_FACTOR=1 QT_FONT_DPI=96 XDG_CURRENT_DESKTOP=sway
unset QT_SCREEN_SCALE_FACTORS QT_STYLE_OVERRIDE QT_QPA_PLATFORMTHEME
export QT_QUICK_CONTROLS_STYLE=Basic
cleanup() {
    if [[ -n ${compositor:-} ]]; then
        kill "$compositor" 2>/dev/null || true
        wait "$compositor" || true
    fi
    rm -rf "$tmp"
}
trap cleanup EXIT
cat > "$tmp/config.sway" <<'EOF'
output HEADLESS-1 mode 1920x1080@60Hz
default_border none
default_floating_border none
focus_follows_mouse no
seat * hide_cursor 1
xwayland disable
EOF
sway --unsupported-gpu -c "$tmp/config.sway" >"$tmp/stage.log" 2>&1 &
compositor=$!
for _ in {1..100}; do
    session=$(find "$tmp" -maxdepth 1 -type s -name 'wayland-*' -print -quit)
    ipc=$(find "$tmp" -maxdepth 1 -type s -name 'sway-ipc.*' -print -quit)
    if [[ -n $session && -n $ipc ]]; then break; fi
    if ! kill -0 "$compositor" 2>/dev/null; then break; fi
    sleep .04
done
[[ -S $session && -S $ipc ]] || { cat "$tmp/stage.log"; exit 1; }
export WAYLAND_DISPLAY="${session##*/}" SWAYSOCK="$ipc"
swaymsg -t get_outputs -r | python3 -c '
import json,sys
outputs=json.load(sys.stdin)
assert len(outputs)==1 and outputs[0]["name"]=="HEADLESS-1",outputs
m=outputs[0]["current_mode"]
assert (m["width"],m["height"],m["refresh"])==(1920,1080,60000),m'
"$@"
