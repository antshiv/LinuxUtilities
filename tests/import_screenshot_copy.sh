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
touch -d "2020-01-01" "$tmp/Downloads/Screenshot one.png"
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

printf E > "$tmp/Downloads/screenshot New.PNG"
touch -d '2022-01-01' "$tmp/Downloads/Screenshot one.png"
touch -d '2033-01-01' "$tmp/Downloads/screenshot New.PNG"
touch "$tmp/Downloads/Screenshot pending.png"
ln -s "$tmp/Downloads/screenshot New.PNG" "Screenshots/screenshot New.PNG"
"$root/scripts/i" --downloads </dev/null > "$tmp/repeat"
grep -Fq "Already copied: $PWD/Screenshots/Screenshot one.png" "$tmp/repeat"
test ! -e "Screenshots/Screenshot pending.png"
test -L "Screenshots/screenshot New.PNG"
cmp "Screenshots/screenshot New_1.PNG" "$tmp/Downloads/screenshot New.PNG"
test "$(stat -c %Y "Screenshots/screenshot New_1.PNG")" = "$(stat -c %Y "$tmp/Downloads/screenshot New.PNG")"
"$root/scripts/i" --downloads </dev/null
grep -Fq "@$PWD/Screenshots/Screenshot one.png" "$tmp/clipboard"
grep -Fq "@$PWD/Screenshots/screenshot New_1.PNG" "$tmp/clipboard"
test "$(grep -c '^ @' "$tmp/clipboard")" = 2
test "$(sed -n '3p' "$tmp/clipboard")" = " @$PWD/Screenshots/screenshot New_1.PNG"
test ! -e "Screenshots/screenshot New_2.PNG"
printf 'n\n' | script -qec "'$root/scripts/i'" /dev/null > "$tmp/session"
grep -Fq 'Already copied:' "$tmp/session"

# A file in the last source must precede a newer Downloads file.
printf F > "$tmp/Screenshots/Screenshot older.png"
printf G > "$tmp/Downloads/Screenshot newer.png"
touch -d '2021-01-01' "$tmp/Screenshots/Screenshot older.png"
touch -d '2022-01-01' "$tmp/Downloads/Screenshot newer.png"
"$root/scripts/i" </dev/null > "$tmp/ordered"
test "$(sed -n '2p' "$tmp/clipboard")" = " @$PWD/Screenshots/Screenshot older.png"
test "$(sed -n '3p' "$tmp/clipboard")" = " @$PWD/Screenshots/Screenshot newer.png"

# Old copies have misleading mtimes. Both picker and history use capture order.
mkdir -p picker/Screenshots
cd picker
latest='Screenshot 2026-12-31 at 11-05-36 Calendar.png'
touch -d 2020-01-01 "Screenshots/$latest"
touch -d 2022-01-01 'Screenshots/Screenshot-2026-12-31_11-00-21.png'
touch -d 2024-01-01 'Screenshots/Screenshot 2026-12-30 at 22-07-27 Camera.png'
touch -d 2021-01-01 'Screenshots/other.png'
"$root/scripts/i" --history > "$tmp/history"
grep -Fxq "1) $latest" "$tmp/history"
grep -Fxq '2) Screenshot-2026-12-31_11-00-21.png' "$tmp/history"
grep -Fxq '4) other.png' "$tmp/history"
