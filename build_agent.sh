#!/usr/bin/env bash
set -euo pipefail
root=$(dirname "$(realpath "$0")")
out=${1:-"$root/build/bin/linuxutilities-api"}
mkdir -p "$(dirname "$out")"
tmp=$(mktemp "$out.XXXXXX")
trap 'unlink "$tmp" 2>/dev/null || true' EXIT
"${CC:-cc}" -std=c11 -O2 -Wall -Wextra -Wformat=2 -D_FORTIFY_SOURCE=2 -fstack-protector-strong -fPIE -pie -Wl,-z,relro,-z,now "$root/src/agent/api.c" -o "$tmp"
chmod 755 "$tmp"
mv -f "$tmp" "$out"
