#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
cc tests/update_restart_test.c $(pkg-config --cflags --libs gtk4 xrandr x11) -lm -o "$tmp/check"
export LU_TEST_UPDATE_ROOT="$tmp/checkout with spaces"
export HOME="$tmp" XDG_CONFIG_HOME="$tmp/config" XDG_DATA_HOME="$tmp/data" XDG_CACHE_HOME="$tmp/cache"
export GTK_A11Y=none GSK_RENDERER=cairo GIO_USE_VFS=local
mkdir -p "$LU_TEST_UPDATE_ROOT"/{scripts,build/bin}
cat >"$LU_TEST_UPDATE_ROOT/scripts/desktop_update.py" <<'PY'
from pathlib import Path
import sys
log = Path.home()/"calls"
with log.open("a") as out:
    print(sys.argv[1], file=out)
if sys.argv[1] == "check":
    print("a"*40)
    print("Update available")
else:
    assert sys.argv[2] == "a"*40
    if log.read_text().count("install") == 1:
        sys.exit(1)
    print("Installed aaaaaaaa")
PY
cat >"$LU_TEST_UPDATE_ROOT/build/bin/linux_control_center" <<'SH'
#!/bin/sh
test "$1" = "$LU_TEST_UPDATE_ROOT" && test "$2" = "--panel" && test "$3" = defaults || exit 1
echo restart >> "$HOME/calls"
SH
chmod +x "$LU_TEST_UPDATE_ROOT/build/bin/linux_control_center"
timeout 20 dbus-run-session -- xvfb-run -a "$tmp/check"
diff -u <(printf '%s\n' check install check install restart) "$HOME/calls"
