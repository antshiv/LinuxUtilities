#!/usr/bin/env bash
set -euo pipefail

echo "Stopping stale xclip/xsel clipboard owners..."
for _ in 1 2 3 4 5; do
  pkill -x xclip >/dev/null 2>&1 || true
  pkill -x xsel >/dev/null 2>&1 || true
  sleep 0.1
done
echo "xclip/xsel cleanup complete."
