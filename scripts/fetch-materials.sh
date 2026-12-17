#!/usr/bin/env bash
# Download CC0 source maps only for offline re-rendering. See README for credits.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .cache/pbr
cd .cache/pbr
while read -r digest file; do
    case "$file" in
        *.zip) url="https://ambientcg.com/get?file=$file" ;;
        *.hdr) url="https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/2k/$file" ;;
        *.jpg) url="https://dl.polyhaven.org/file/ph-assets/Textures/jpg/4k/smoked_walnut_veneer/$file" ;;
    esac
    if [[ ! -s $file ]]; then
        curl -fsSL --retry 3 --user-agent 'Silverface-hifi-rack/1.0 (github.com/Magpie231/silverface-hifi-rack)' "$url" -o "$file.part"
        echo "$digest  $file.part" | sha256sum -c -
        mv "$file.part" "$file"
    fi
    echo "$digest  $file" | sha256sum -c -
    if [[ $file == *.zip ]]; then unzip -oq "$file" '*.jpg'; fi
done < ../../scripts/materials.sha256
