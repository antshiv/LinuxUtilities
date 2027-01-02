#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -r -- "$tmp"' EXIT
cc tests/device_panels_test.c $(pkg-config --cflags --libs gtk4 xrandr x11) -lm -o "$tmp/check"
export HOME="$tmp" XDG_CONFIG_HOME="$tmp/config" XDG_DATA_HOME="$tmp/data" XDG_CACHE_HOME="$tmp/cache"
export GTK_A11Y=none GSK_RENDERER=cairo GIO_USE_VFS=local
export LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe
mkdir -p "$XDG_CONFIG_HOME" "$XDG_DATA_HOME/applications"
export LU_DEVICE_TEST="$tmp" PATH="$tmp:$PATH"
mkdir -p "$tmp/scripts"
cat > "$tmp/scripts/printer_panel.py" <<'PY'
print("Office\tIdle   ·   Jobs  0   ·   Tray  A4\t1")
PY
cat > "$tmp/scanimage" <<'SH'
#!/bin/sh
printf 'test:flatbed\tExample Flatbed\tflatbed scanner\ntest:second\tExample Sheet Feeder\tscanner\n'
SH
chmod +x "$tmp/scanimage"
dbus-run-session -- xvfb-run -a "$tmp/check"
