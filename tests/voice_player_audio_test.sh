#!/bin/bash
# Desktop integration check. Requires the player dependencies and Xvfb.
set -eu
cd "$(dirname "$0")/.."
dir=$(mktemp -d /tmp/voice-test.XXXXXXXX)
trap 'rm -rf "$dir"' EXIT
status=0
XDG_RUNTIME_DIR="$dir" PULSE_SERVER="unix:$dir/no-server" GST_AUDIO_SINK=fakesink \
    timeout 15 xvfb-run -a /usr/bin/python3 scripts/voice_player.py --demo >"$dir/log" 2>&1 || status=$?
cat "$dir/log"
test "$status" = 1
grep -q 'Audio unavailable' "$dir/log"
