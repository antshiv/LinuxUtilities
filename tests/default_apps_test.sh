#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -r -- "$tmp"' EXIT
cc tests/default_apps_test.c $(pkg-config --cflags --libs gtk4 xrandr x11) -lm -o "$tmp/check"
export HOME="$tmp" XDG_CONFIG_HOME="$tmp/config" XDG_DATA_HOME="$tmp/data" XDG_CACHE_HOME="$tmp/cache"
export LU_TEST_DEFAULTS_DIR="$XDG_CONFIG_HOME" GTK_A11Y=none GSK_RENDERER=cairo GIO_USE_VFS=local
export LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe
mkdir -p "$XDG_CONFIG_HOME" "$XDG_DATA_HOME/applications"
dbus-run-session -- xvfb-run -a "$tmp/check"
