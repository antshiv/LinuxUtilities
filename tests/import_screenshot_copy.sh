#!/usr/bin/env bash
set -euo pipefail
root=$(dirname "$(dirname "$(realpath "$0")")")
tmp=$(mktemp -d)
trap 'rm -r -- "$tmp"' EXIT
export HOME=$tmp XDG_SESSION_TYPE=x11 PATH="$tmp/bin:$PATH"
mkdir -p "$tmp"/{Downloads,Pictures/Screenshots,Screenshots,bin,'project one'}
printf '#!/bin/sh\ncat > "$HOME/clipboard"\n' > "$tmp/bin/xclip"
chmod +x "$tmp/bin/xclip"
printf A > "$tmp/Downloads/Screenshot one.png"
printf B > "$tmp/Pictures/Screenshots/Screenshot one.png"
printf C > "$tmp/Screenshots/Screenshot-flame.png"
printf D > "$tmp/Downloads/photo.png"
touch "$HOME/.bashrc"
bash "$root/scripts/install_screenshot_alias.sh"
bash "$root/scripts/install_screenshot_alias.sh"
test "$(grep -c '^alias i=' "$HOME/.bash_aliases")" = 1
cd "$tmp/project one"
bash --noprofile --rcfile "$HOME/.bash_aliases" -ic 'i' </dev/null
grep -Fq "@$PWD/Screenshots/Screenshot one.png" "$tmp/clipboard"
cmp "$tmp/Downloads/Screenshot one.png" "Screenshots/Screenshot one.png"
cmp "$tmp/Pictures/Screenshots/Screenshot one.png" "Screenshots/Screenshot one_1.png"
cmp "$tmp/Screenshots/Screenshot-flame.png" "Screenshots/Screenshot-flame.png"
"$root/linuxutilities" i </dev/null
test "$(find Screenshots -type f |wc -l)" -eq 3
