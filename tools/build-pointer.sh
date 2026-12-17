#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
xml=tools/protocol/wlr-virtual-pointer-unstable-v1.xml
mkdir -p .cache/test-input
wayland-scanner client-header "$xml" .cache/test-input/virtual-pointer.h
wayland-scanner private-code "$xml" .cache/test-input/virtual-pointer.c
read -ra wayland_flags <<<"$(pkg-config --cflags --libs wayland-client)"
cc -Wall -Wextra -O2 -I.cache/test-input tools/qa-pointer.c .cache/test-input/virtual-pointer.c \
   "${wayland_flags[@]}" -o .cache/test-input/pointer
