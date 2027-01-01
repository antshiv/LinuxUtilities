#!/usr/bin/env bash
# Exercise the libc-only client and private listener with an isolated fake mouse.
set -euo pipefail
cd "$(dirname "$(realpath "$0")")/.."
work=$(mktemp -d)
pid=
cleanup() {
    if [[ -n $pid ]]; then kill "$pid" 2>/dev/null || true; wait "$pid" || true; fi
    rm -r -- "$work"
}
trap cleanup EXIT
unset DISPLAY WAYLAND_DISPLAY DBUS_SESSION_BUS_ADDRESS
export HOME="$work" XDG_RUNTIME_DIR="$work"
socket="$work/linuxutilities.sock"
api="$work/api"
dir="$work/sys/class/input/mouse2/device"
mkdir -p "$dir"/{id,event6,capabilities}
printf 'Test Mouse\n' >"$dir/name"
printf '0005\n' >"$dir/id/bustype"
printf '1943\n' >"$dir/capabilities/rel"
printf 'ff0000' >"$dir/capabilities/key"
for ((i=0;i<272/$(getconf LONG_BIT);i++)); do printf ' 0' >>"$dir/capabilities/key"; done
printf '\n' >>"$dir/capabilities/key"
cc -Wall -Wextra -Werror -std=c11 -DSYSROOT="\"$work/sys\"" src/agent/api.c -o "$api"
env -i PATH=/nonexistent "$api" get /v1/health | grep -q '"ok":true'
"$api" get /v1/mice | grep -q '"buttons":\[275,276,277,278,279\]'
"$api" get /v1/clock/Asia/Kolkata | grep -q '+0530'
if "$api" get /v1/clock/../../etc/passwd >/dev/null; then exit 1; fi
start() {
    "$api" serve "$@" &
    pid=$!
    for _ in {1..60}; do [[ -S $socket ]] && break; sleep .05; done
    [[ $(stat -c %a "$socket") == 600 ]]
}
status() {
    curl --max-time 4 --unix-socket "$socket" -sS -o "$work/output" -w '%{http_code}' "http://localhost/v1/$1" "${@:2}"
}
start
[[ $(status capabilities) == 200 ]]
! grep -q '/save' "$work/output"
[[ $(status mice/event6/preview -d '275=copy&276=paste') == 200 ]]
grep -q '"saved":false' "$work/output"
[[ $(status mice/event6/save -d '275=copy') == 403 ]]
[[ ! -e $HOME/.config ]]
kill "$pid"; wait "$pid"; pid=
start --allow-save
for invalid in '272=copy' '275=copy&275=mute' '275=custom' '275=copy&' 'hello'; do
    [[ $(status mice/event6/save -d "$invalid") == 400 ]]
done
[[ $(status mice/event9/save -d '275=copy') == 404 ]]
[[ $(status mice/event6/save -d '275=copy&276=paste') == 201 ]]
file="$HOME/.config/input-remapper-2/presets/Test Mouse/LinuxUtilities.json"
[[ $(stat -c %a "$file") == 600 ]]
[[ $(status mice/event6/save -d '275=mute') == 409 ]]
grep -q KEY_C "$file"
grep -q KEY_V "$file"
printf 'Mouse Two\n' >"$dir/name"
ln -s "$HOME" "$HOME/.config/input-remapper-2/presets/Mouse Two"
[[ $(status mice/event6/save -d '275=copy') == 500 ]]
[[ ! -e "$HOME/LinuxUtilities.json" ]]
echo "Native agent API passed."
