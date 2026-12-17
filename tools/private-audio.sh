#!/usr/bin/env bash
# Standalone graph and D-Bus bus, with a policy manager and no hardware modules.
set -euo pipefail
if [[ ${1:-} != --inside ]]; then
    exec dbus-run-session --config-file="$(dirname "$0")/isolated-bus.conf" -- "$0" --inside "$@"
fi
shift
root=$(mktemp -d)
export HOME="$root" XDG_RUNTIME_DIR="$root" XDG_CONFIG_HOME="$root/config"
export XDG_DATA_HOME="$root/data" XDG_STATE_HOME="$root/state" XDG_CACHE_HOME="$root/cache"
export PIPEWIRE_RUNTIME_DIR="$root" PIPEWIRE_REMOTE=pipewire-0
export PULSE_SERVER="unix:$root/pulse/native" QT_QPA_PLATFORM=offscreen
unset DISPLAY WAYLAND_DISPLAY SWAYSOCK
pids=()
cleanup() {
    for p in "${pids[@]}"; do kill "$p" 2>/dev/null || true; done
    wait || true
    rm -rf "$root"
}
trap cleanup EXIT
mkdir -p "$XDG_CONFIG_HOME/pipewire/pipewire.conf.d"
cat > "$XDG_CONFIG_HOME/pipewire/pipewire.conf.d/rack.conf" <<'EOF'
context.properties = { module.x11.bell = false module.jackdbus-detect = false }
context.objects = [
    { factory = adapter args = {
        factory.name = support.null-audio-sink
        node.name = rack-null-sink
        node.description = RackNull
        media.class = Audio/Sink
        audio.position = [ FL FR ]
    } }
]
EOF
pipewire > "$root/server.log" 2>&1 & pids+=("$!")
for _ in {1..100}; do [[ -S "$root/pipewire-0" ]] && break; sleep .03; done
[[ -S "$root/pipewire-0" ]] || { cat "$root/server.log"; exit 1; }
wireplumber -p policy > "$root/policy.log" 2>&1 & pids+=("$!")
pipewire-pulse > "$root/pulse.log" 2>&1 & pids+=("$!")
for _ in {1..100}; do
    if pw-link -i | grep -q "rack-null-sink:playback_FR" && [[ -S "$root/pulse/native" ]]; then break; fi
    sleep .04
done
pw-link -i | grep -q 'rack-null-sink:playback_FR' || { cat "$root"/*.log; exit 1; }
"$@"
