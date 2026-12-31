#!/usr/bin/env bash
# Use a disposable home and a staged package. Never run sudo, reload Awesome or start speech.
set -euo pipefail
cd "$(dirname "$(realpath "$0")")/.."
tmp=$(mktemp -d)
trap 'rm -r -- "$tmp"' EXIT
export HOME="$tmp/demo user" XDG_CONFIG_HOME="$tmp/config" XDG_DATA_HOME="$tmp/data"
export XDG_CACHE_HOME="$tmp/cache" XDG_STATE_HOME="$tmp/state"
mkdir -p "$HOME" "$XDG_CONFIG_HOME/awesome" "$XDG_DATA_HOME/linuxutilities/notes"
printf 'original\n' > "$XDG_CONFIG_HOME/awesome/rc.lua"
echo 'private' > "$XDG_DATA_HOME/linuxutilities/notes/example.txt"
mkdir -p "$tmp/test path"
dpkg-deb -x "$1" "$tmp/test path"
app="$tmp/test path/usr/lib/linuxutilities"
cd "$app"
test -f "$tmp/test path/usr/share/applications/linuxutilities-android.desktop"
PYTHONPATH="$app/scripts" /usr/bin/python3 -c 'import android_release; assert android_release.bundled()'
./install-desktop --deploy
test -d "$HOME/Workspace"
test -d "$HOME/Software"
test -d "$HOME/Programs/bin"
echo keep > "$HOME/Workspace/project"
echo keep > "$HOME/Programs/bin/local-tool"
rmdir "$HOME/Software"
echo keep > "$HOME/Software"
if "$HOME/.local/bin/linuxutilities" folders init; then
    echo 'Folder initialization accepted a conflicting file' >&2
    exit 1
fi
grep -qx keep "$HOME/Software"
mv "$HOME/Software" "$HOME/example-source"
"$HOME/.local/bin/linuxutilities" folders init
test -d "$HOME/Software"
mv "$HOME/example-source" "$HOME/Software/source"
grep -qx original "$XDG_CONFIG_HOME"/awesome.backup-*/rc.lua
grep -Fq "$app" "$XDG_CONFIG_HOME/awesome/rc.lua"
test -x "$HOME/.local/bin/desk-start"
test -x "$HOME/.local/bin/i"
test -x "$app/import_screenshots.sh"
"$HOME/.local/bin/i" --help >/dev/null
test -x "$HOME/.local/bin/monitor-sync"
"$HOME/.local/bin/linuxutilities" --help
test -s "$app/scripts/timezones/tzdata.zi"
"$HOME/.local/bin/linuxutilities" timezone check --zone Etc/UTC
for script in voice_overlay voice_split printer_panel day_notes workday_profile workspace_live workspace_center workspace_breaks workspace_agents workspace_graph install_live_panes; do
    test -f "$app/scripts/$script.py"
done
test -f "$app/assets/notes/lagoon.xml"
test -s "$app/docs/guides/SHORTCUTS_CHEATSHEET.md"
test -s "$app/docs/guides/MICROPHONE_HELP.md"
test -s "$app/docs/workday.md"
test -f "$app/icons/LinuxUtilitiesStatus/index.theme"
test ! -e "$XDG_CONFIG_HOME/linuxutilities/workday.json"
echo 'second install' > "$XDG_CONFIG_HOME/awesome/local.txt"
./install-desktop --deploy
for file in Workspace/project Software/source Programs/bin/local-tool; do
    grep -qx keep "$HOME/$file"
done
test "$(grep -c '^alias i=' "$HOME/.bash_aliases")" = 1
test -f "$XDG_CONFIG_HOME/terminator/plugins/linuxutilities_live.py"
test "$(grep -o LinuxUtilitiesLive "$XDG_CONFIG_HOME/terminator/config" | wc -l)" = 1
grep -qx 'second install' "$XDG_CONFIG_HOME/awesome/local.txt"
grep -qx private "$XDG_DATA_HOME/linuxutilities/notes/example.txt"
awesome -k -c "$XDG_CONFIG_HOME/awesome/rc.lua"
test -x "$HOME/Programs/bin/linux_control_center"
./install-voice --build-only
dpkg-deb -x build/cke-voice_*.deb "$tmp/voice"
"$tmp/voice/usr/bin/cke-voice" --help >/dev/null
/usr/bin/python3 "$tmp/voice/usr/lib/cke-voice/scripts/voice_split.py" --help >/dev/null
echo 'Desktop deployment, repeat install, backup and voice package passed.'
