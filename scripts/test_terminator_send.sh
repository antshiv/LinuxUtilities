#!/usr/bin/env bash
# Draft text in the last-focused pane of an explicitly selected Terminator window.
set -euo pipefail

usage() {
  printf 'Usage: %s --list | --window 0xID --text "message" [--submit]\n' "$0" >&2
}

if [[ "${1:-}" == "--list" && $# -eq 1 ]]; then
  wmctrl -lx | awk 'tolower($3) ~ /terminator/ { print }'
  exit 0
fi

if [[ ( $# -ne 4 && $# -ne 5 ) || "$1" != "--window" || "$3" != "--text" || ( $# -eq 5 && "$5" != "--submit" ) ]]; then
  usage
  exit 2
fi

window_id="$2"
message="$4"
if [[ ! "$window_id" =~ ^0x[0-9a-fA-F]+$ || -z "$message" || "$message" == *$'\n'* || "$message" == *$'\r'* ]]; then
  printf 'Use a listed hexadecimal window ID and a single-line, nonempty message.\n' >&2
  exit 2
fi

window_line="$(wmctrl -lx | awk -v id="$window_id" 'tolower($1) == tolower(id) && tolower($3) ~ /terminator/ { print; exit }')"
if [[ -z "$window_line" ]]; then
  printf 'That window is not a currently listed Terminator window.\n' >&2
  exit 1
fi

printf 'Target: %s\n' "$window_line"
if [[ $# -eq 5 ]]; then
  printf 'This will type and submit to the last-focused pane of that window.\n'
else
  printf 'This will type a draft into the last-focused pane of that window, without Enter.\n'
fi
wmctrl -ia "$window_id"
xdotool windowactivate --sync "$window_id"
xdotool windowfocus --sync "$window_id"
active_id="$(xdotool getactivewindow)"
if (( active_id != window_id )); then
  printf 'Focus changed before typing; nothing was sent.\n' >&2
  exit 1
fi
xdotool type --clearmodifiers --delay 90 -- "$message"
if [[ $# -eq 5 ]]; then
  if (( $(xdotool getactivewindow) != window_id )); then
    printf 'Focus changed after typing; Enter was not sent. Check the draft manually.\n' >&2
    exit 1
  fi
  xdotool key --clearmodifiers Return
  printf 'Message typed and Enter sent.\n'
else
  printf 'Draft typed. Check the target pane, then press Enter there if correct.\n'
fi
