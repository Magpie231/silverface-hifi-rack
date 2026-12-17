#!/bin/sh
# Managed by Magpie231/silverface-hifi-rack (optional mpv launcher)
# Pass through batch jobs, custom IPC clients and explicitly isolated launches.
for option do
    case "$option" in
        --) break ;;
        --no-config|--config=no|--config-dir=*|--input-ipc-*|--no-input-ipc-*|\
        --no-load-scripts|--load-scripts=no|--no-video|--video=no|--vid=no|--vo=null|\
        --o=*|--help|--help=*|--version|-V|--list-*|--show-profile=*)
            exec /usr/bin/mpv "$@" ;;
    esac
done

# Apply presentation options at launch only. User arguments come afterwards
# so explicit preferences still win. Never start the rack from this script.
if /usr/bin/systemctl --user --quiet is-active silverface-hifi-rack.service 2>/dev/null; then
    set -- --idle=yes --force-window=immediate --screen-name=DP-1 "$@"
fi

# Leave a private control channel for a rack opened later. An active socket
# belongs to an existing window. A stale socket may be reclaimed by mpv.
runtime=${XDG_RUNTIME_DIR:-}
if [ -n "$runtime" ] && [ -d "$runtime" ] &&
   [ "$(stat -Lc '%u:%a' "$runtime" 2>/dev/null)" = "$(id -u):700" ]; then
    socket="$runtime/mpv.sock"
    # Hold the lock across exec to serialize simultaneous desktop launches.
    # Check the kernel table as well for an mpv started outside this launcher.
    if [ ! -L "$socket" ] && { [ ! -e "$socket" ] || [ -S "$socket" ]; } &&
       [ -r /proc/net/unix ] && [ -w "$runtime" ]; then
        exec 9>>"$runtime/silverface-mpv.lock"
        if flock -n 9 && ! grep -Fq -e " $socket" /proc/net/unix; then
            exec /usr/bin/mpv --input-ipc-server="$socket" "$@"
        fi
        exec 9>&-
    fi
fi

# Each additional player can register its own MPRIS instance on the bus.
# Load the plugin only once when mpv-mpris is already installed.
config=${MPV_HOME:-${XDG_CONFIG_HOME:-$HOME/.config}/mpv}
plugin="$HOME/.local/lib/silverface-mpv/mpris.so"
if [ -f "$plugin" ] && [ ! -f /etc/mpv/scripts/mpris.so ] &&
   [ ! -f "$config/scripts/mpris.so" ] && [ ! -f "$config/scripts/mpv-mpris.so" ]; then
    set -- --script="$plugin" "$@"
fi
exec /usr/bin/mpv "$@"
