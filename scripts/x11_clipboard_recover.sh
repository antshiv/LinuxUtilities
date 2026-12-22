#!/usr/bin/env bash
set -euo pipefail

echo "Stopping clipboard/UI helpers that commonly consume X11 clients..."
pkill -x flameshot >/dev/null 2>&1 || true
for _ in 1 2 3; do
  pkill -x xclip >/dev/null 2>&1 || true
  pkill -x xsel >/dev/null 2>&1 || true
  sleep 0.1
done
pkill -x linux_control_center >/dev/null 2>&1 || true
pkill -f '/linux_control_center([[:space:]]|$)' >/dev/null 2>&1 || true
pkill -x flameshot >/dev/null 2>&1 || true
for _ in 1 2 3; do
  pkill -x xclip >/dev/null 2>&1 || true
  pkill -x xsel >/dev/null 2>&1 || true
  sleep 0.1
done

if command -v thunar >/dev/null 2>&1; then
  thunar -q >/dev/null 2>&1 || true
fi

echo "X11 clipboard/client recovery complete."
echo "If xclip/xsel still say 'Maximum number of clients reached', close Firefox tabs or restart the X session."
