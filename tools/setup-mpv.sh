#!/usr/bin/env bash
# Opt-in integration for ordinary mpv launches on Debian.
set -euo pipefail
cd "$(dirname "$0")/.."
bin="$HOME/.local/bin/mpv"
dir="$HOME/.local/lib/silverface-mpv"
marker='# Managed by Magpie231/silverface-hifi-rack (optional mpv launcher)'
action=${1:-install}
if (( $# > 1 || EUID == 0 )) || [[ $HOME != /* || ( $action != install && $action != --rollback ) ]]; then
    echo "Usage as desktop user: tools/setup-mpv.sh [--rollback]" >&2
    exit 2
fi
owned_link() {
    [[ -L "$bin" && $(readlink "$bin") == "$dir/mpv" ]]
}
owned_dir() {
    local file
    [[ -d $dir && ! -L $dir ]] || return 1
    for file in mpv mpris.so copyright manifest; do
        [[ -f $dir/$file && ! -L $dir/$file ]] || return 1
    done
    grep -Fxq "$marker" "$dir/mpv" &&
        (cd "$dir" && sha256sum mpv mpris.so copyright | cmp -s - manifest)
}
if [[ $action == --rollback ]]; then
    if owned_link; then rm -- "$bin"; fi
    if owned_dir; then
        rm -f -- "$dir/mpv" "$dir/mpris.so" "$dir/copyright" "$dir/manifest"
        rmdir -- "$dir" 2>/dev/null || true
    elif [[ -e $dir ]]; then
        echo "Preserved unrecognized or modified files in $dir" >&2
    fi
    exit 0
fi
[[ -x /usr/bin/mpv ]] || { echo 'Expected the Debian mpv binary in /usr/bin.' >&2; exit 1; }
if [[ -L $bin || -e $bin ]] && ! owned_link; then
    echo "Preserving your existing $bin" >&2
    exit 1
fi
if [[ -L $dir || -e $dir ]] && ! owned_dir; then
    echo "Preserving your existing $dir" >&2
    exit 1
fi
mkdir -p "$HOME/.local/lib" "$HOME/.local/bin"
stage=$(mktemp -d "$HOME/.local/lib/.silverface-mpv.XXXXXX")
trap 'rm -rf -- "$stage"' EXIT
# Only the auxiliary copy for concurrent windows is needed here. Keep it
# outside mpv's automatic script search path and never replace system files.
if [[ -f /usr/lib/mpv-mpris/mpris.so ]]; then
    source_dir=/usr
else
    (cd "$stage" && apt-get download mpv-mpris && dpkg-deb -x mpv-mpris_*.deb unpacked)
    source_dir=$stage/unpacked/usr
fi
install -m755 tools/mpv-launcher.sh "$stage/mpv"
install -m644 "$source_dir/lib/mpv-mpris/mpris.so" "$stage/mpris.so"
install -m644 "$source_dir/share/doc/mpv-mpris/copyright" "$stage/copyright"
(cd "$stage" && sha256sum mpv mpris.so copyright >manifest)
mkdir -p "$dir"
for file in mpv mpris.so copyright manifest; do
    mv -fT "$stage/$file" "$dir/$file"
done
if ! owned_link; then ln -s "$dir/mpv" "$bin"; fi
echo "Installed $bin. The current mpv session is unchanged."
