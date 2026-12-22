#!/usr/bin/env bash
set -euo pipefail

NOTES_DIR="${LINUXUTILS_NOTES_DIR:-$HOME/Workspace/ShivasNotes}"
REMINDERS_FILE="${LINUXUTILS_REMINDERS_FILE:-$NOTES_DIR/reminders.md}"
LOG_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/linuxutilities"
LOG="$LOG_DIR/reminders.log"

mkdir -p "$LOG_DIR"

ensure_file() {
  local dir
  dir="$(dirname "$REMINDERS_FILE")"
  mkdir -p "$dir"
  if [[ ! -f "$REMINDERS_FILE" ]]; then
    cat > "$REMINDERS_FILE" <<'EOF'
# Reminders

Agent-safe format. Only actual reminders should use unchecked task syntax.

Example: YYYY-MM-DD HH:MM Category: reminder text
Example: Category: reminder text without a scheduled time

## Inbox
- [ ] Write the next useful note.
EOF
  fi
}

open_file() {
  if command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$REMINDERS_FILE" >/dev/null 2>&1 &
  elif command -v gio >/dev/null 2>&1; then
    gio open "$REMINDERS_FILE" >/dev/null 2>&1 &
  elif command -v x-terminal-emulator >/dev/null 2>&1; then
    x-terminal-emulator -e sh -lc '${EDITOR:-vi} "$1"' sh "$REMINDERS_FILE" >/dev/null 2>&1 &
  fi
}

notify_desktop() {
  local title="$1"
  local body="$2"
  if command -v notify-send >/dev/null 2>&1; then
    notify-send "$title" "$body" >/dev/null 2>&1 || true
  fi
}

next_reminder() {
  awk '
    /^- \[ \]/ {
      line=$0
      sub(/^- \[ \][[:space:]]*/, "", line)
      print line
      exit
    }
  ' "$REMINDERS_FILE"
}

add_reminder() {
  local text="${1:-}"
  local when="${2:-}"
  if [[ -z "$text" ]]; then
    printf 'Reminder text is required.\n' >&2
    exit 2
  fi
  ensure_file
  if [[ -n "$when" ]]; then
    printf -- '- [ ] %s %s\n' "$when" "$text" >> "$REMINDERS_FILE"
  else
    printf -- '- [ ] %s\n' "$text" >> "$REMINDERS_FILE"
  fi
}

usage() {
  cat <<EOF
Usage:
  $0 next
  $0 notify
  $0 open
  $0 add "Category: reminder text" ["YYYY-MM-DD HH:MM"]
  $0 file

File:
  $REMINDERS_FILE
EOF
}

cmd="${1:-notify}"
case "$cmd" in
  next)
    ensure_file
    reminder="$(next_reminder)"
    printf '%s\n' "${reminder:-No pending reminders.}"
    ;;
  notify)
    ensure_file
    reminder="$(next_reminder)"
    reminder="${reminder:-No pending reminders.}"
    printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$reminder" >> "$LOG"
    notify_desktop "LinuxUtilities Reminder" "$reminder"
    printf 'LinuxUtilities Reminder: %s\nFile: %s\nLog: %s\n' "$reminder" "$REMINDERS_FILE" "$LOG"
    ;;
  open)
    ensure_file
    open_file
    reminder="$(next_reminder)"
    reminder="${reminder:-No pending reminders.}"
    notify_desktop "LinuxUtilities Reminders" "$reminder"
    printf 'Opened: %s\nNext: %s\n' "$REMINDERS_FILE" "$reminder"
    ;;
  add)
    shift
    add_reminder "${1:-}" "${2:-}"
    printf 'Added reminder to %s\n' "$REMINDERS_FILE"
    ;;
  file)
    printf '%s\n' "$REMINDERS_FILE"
    ;;
  help|--help|-h)
    usage
    ;;
  *)
    usage >&2
    exit 2
    ;;
esac
