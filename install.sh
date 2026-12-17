#!/usr/bin/env bash
# User installation only. No writes to /usr, player settings or KWin.
set -euo pipefail
cd "$(dirname "$0")"
app=silverface-hifi-rack
prefix="$HOME/.local"
payload="$prefix/lib/$app"
bin="$prefix/bin/$app"
unit="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/$app.service"
entry="${XDG_DATA_HOME:-$prefix/share}/applications/io.github.Magpie231.Silverface.desktop"
tag='# Managed by Magpie231/silverface-hifi-rack'
action=${1:-install}

usage() {
    printf '%s\n' 'Usage: ./install.sh [--start | --enable | --rollback]' \
        '  Default      Install or update for the current user' \
        '  --start      Also start on HDMI-A-1 now' \
        '  --enable     Also start now and on future graphical logins' \
        '  --rollback   Stop and remove only the managed installation'
}
fail() { printf '%s\n' "$*" >&2; exit 1; }
if (( $# > 1 )); then usage; exit 2; fi
case "$action" in
    install|--start|--enable|--rollback) ;;
    -h|--help) usage; exit 0;;
    *) usage; exit 2;;
esac
((EUID!=0)) || fail 'Run as your desktop user.'
[[ $HOME == /* && $unit == /* && $entry == /* ]] || fail 'Expected absolute home and XDG paths.'
systemctl --user show-environment >/dev/null || fail 'The user service manager is unavailable.'

# Verify every managed path before the first change, including the manifest
# of the old payload. Unexpected files must survive both updates and removal.
manifest() (
    cd "$1"
    find . -type f ! -path './.silverface-manifest' -print0 |
        LC_ALL=C sort -z | xargs -0 -r sha256sum
)
for path in "$unit" "$entry"; do
    if [[ -e $path || -L $path ]]; then
        [[ -f $path && ! -L $path && $(head -n1 "$path") == "$tag" ]] ||
            fail "Preserving unrelated file $path"
    fi
done
fragment=$(systemctl --user show -p FragmentPath --value "$app.service" || true)
[[ -z $fragment || $fragment == "$unit" ]] || fail "Another unit owns $app.service at $fragment"
if [[ -L $bin || -e $bin ]]; then
    [[ -L $bin && $(readlink "$bin") == "$payload/bin/$app" ]] ||
        fail "Preserving unrelated launcher $bin"
fi
if [[ -e $payload || -L $payload ]]; then
    [[ -d $payload && ! -L $payload && -f $payload/.silverface-manifest &&
       -s $payload/.silverface-manifest && -x $payload/bin/$app &&
       -z $(find "$payload" ! -type d ! -type f -print -quit) ]] ||
        fail "Preserving unrelated directory $payload"
    manifest "$payload" | cmp -s - "$payload/.silverface-manifest" ||
        fail "Preserving modified installation in $payload"
fi

if [[ $action == --rollback ]]; then
    if [[ -f $unit ]]; then
        systemctl --user disable --now "$app.service"
    fi
    tools/setup-mpv.sh --rollback
    rm -f -- "$entry" "$unit" "$bin"
    rm -rf -- "$payload"
    systemctl --user daemon-reload
    echo 'Silverface user installation removed.'
    exit 0
fi

tools/build.sh
ctest --test-dir build --output-on-failure
mkdir -p "$prefix/lib" "$prefix/bin" "$(dirname "$unit")" "$(dirname "$entry")"
stage=$(mktemp -d "$prefix/lib/.$app.XXXXXX")
cleanup() {
    if [[ -d $stage/old && ! -e $payload ]]; then mv -T "$stage/old" "$payload"; fi
    rm -rf -- "$stage"
}
trap cleanup EXIT
cmake --install build --prefix "$stage/new" >"$stage/install.log"
manifest "$stage/new" >"$stage/new/.silverface-manifest"
cat >"$stage/$app.desktop" <<EOF
$tag
[Desktop Entry]
Type=Application
Name=Hi-Fi Rack
Comment=Show the reel deck and stereo meters on HDMI-A-1
Icon=$payload/share/$app/silverface.png
Exec=systemctl --user start $app.service
Terminal=false
StartupNotify=false
Categories=AudioVideo;Audio;
Actions=Stop;

[Desktop Action Stop]
Name=Close Hi-Fi Rack
Exec=systemctl --user stop $app.service
EOF
if command -v desktop-file-validate >/dev/null; then
    desktop-file-validate "$stage/$app.desktop"
fi
active=0
if [[ -f $unit ]] && systemctl --user is-active --quiet "$app.service"; then active=1; fi
if [[ -d $payload ]]; then mv -T "$payload" "$stage/old"; fi
mv -T "$stage/new" "$payload"
ln -sfnT "$payload/bin/$app" "$bin"
install -m644 "tools/$app.service" "$unit"
install -m644 "$stage/$app.desktop" "$entry"
systemctl --user daemon-reload
if [[ $action == --enable ]]; then systemctl --user enable "$app.service"; fi
if ((active)) || [[ $action == --start || $action == --enable ]]; then
    systemctl --user restart "$app.service"
    sleep .8
    systemctl --user is-active --quiet "$app.service" ||
        fail "Launch failed. Check journalctl --user -u $app.service -n 20"
    echo 'Silverface is running on HDMI-A-1.'
fi
echo "Installed $bin"
