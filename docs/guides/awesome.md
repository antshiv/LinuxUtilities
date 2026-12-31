# AwesomeWM setup and key bindings

[All guides](../README.md) · [LinuxUtilities](../../README.md)

## Example setup

![My awesomeWM setup](../../assets/awesomeWMTerminal.png)

My current setup is simple and focused on efficiency:

*   **OS:** Linux Mint
*   **Window Manager:** awesomeWM
*   **Terminal:** Terminator
*   **Tooling:** AI CLI tools

## AwesomeWM rc.lua Make Targets

Use these shortcuts to back up and deploy the AwesomeWM config:

```bash
# Copy the active Awesome rc.lua into local rc.dupe.lua
make rc-backup

# Backup current system rc.lua (timestamped) + install local rc.lua into /etc/xdg/awesome/rc.lua
make awesome-update

# Optional: install into ~/.config/awesome/rc.lua instead of the system path
make awesome-user-update
```

`make awesome-update` performs:
- local backup: active Awesome rc.lua -> `./rc.dupe.lua`
- system backup: `/etc/xdg/awesome/rc.lua` -> `/etc/xdg/awesome/rc.lua.bak.<timestamp>`
- install: `./rc.lua` -> `/etc/xdg/awesome/rc.lua`

`make awesome-user-update` performs:
- local backup: active Awesome rc.lua -> `./rc.dupe.lua`
- user backup: `~/.config/awesome/rc.lua` (or `/etc/xdg/awesome/rc.lua` on first run) -> `~/.config/awesome/rc.lua.bak.<timestamp>`
- install: `./rc.lua` -> `~/.config/awesome/rc.lua`

AwesomeWM config tree notes:
- `rc.lua` is now the entry point, with reusable Lua modules under `linuxutils/`.
- The AwesomeWM update targets install both `rc.lua` and `linuxutils/*.lua`.
- Current module split:
  - `linuxutils/common.lua` shared helpers
  - `linuxutils/brightness.lua` brightness backends and notifications
- `linuxutils/icons.lua` palette-aware icon markup helpers for the wibar
- `linuxutils/audio.lua` volume/media control and audio widget state
- `linuxutils/presenter.lua` spotlight, Gromit, and presenter dash actions
- `linuxutils/launchers.lua` flameshot, rofi/program launcher, control-center, AppImage scanning/launching, folder helpers, and notes launchers
- `linuxutils/calendar.lua` large calendar/agenda popup with note preview and font controls
- `linuxutils/widgets.lua` audio/battery/network/Bluetooth/system/mail/clock widget builders
- `linuxutils/bindings.lua` root mouse bindings, global hotkeys, client keys, and client mouse bindings
- `icons/LinuxUtilitiesStatus/` custom tray icon theme for `nm-applet` and `blueman-applet`
- Local backup targets copy `rc.lua` into `rc.dupe.lua` and mirror any installed `linuxutils/` modules into `linuxutils.dupe/` when present.
- The custom AwesomeWM Bluetooth/network widgets are the default status indicators. `nm-applet` and `blueman-applet` are now opt-in; set `LINUXUTILS_AUTOSTART_STATUS_APPLETS=1` before starting AwesomeWM if you explicitly want those tray duplicates as well.
- Notes integration defaults to `~/Workspace/ShivasNotes`. Override with `LINUXUTILS_NOTES_DIR=/path/to/notes`. The launcher now targets the vault explicitly for Obsidian, and it maintains a managed markdown mirror under `ShivasNotes/linked/LinuxUtilities` so repo `.md` files are visible in the notes vault without copying them. If Obsidian is unavailable it falls back to Joplin, then `vi` via `x-terminal-emulator`. If you want to force a specific app, set `LINUXUTILS_NOTES_APP=obsidian` or `LINUXUTILS_NOTES_APP=joplin`.
- Reminders are generic and agent-safe. `LinuxUtilities -> notes -> reminders` opens `${LINUXUTILS_REMINDERS_FILE:-~/Workspace/ShivasNotes/reminders.md}`. Agents can append reminders with `scripts/linuxutilities_reminders.sh add "Writing: draft the next ShivasNotes post" "2026-05-20 09:00"`, and cron can call `scripts/linuxutilities_reminders.sh notify`.
- Media helpers are local-first. `scripts/video_clean_audio.sh input.mp4` applies a conservative ffmpeg voice cleanup chain, and `scripts/video_detect_claps.py input.mp4` emits JSON timestamps for clap/spike markers. Whisper can be added later for word-level filler detection, but the first workflow is deterministic: record cleanly, clap before bad takes, then use the marker JSON as edit hints.
- The [CKE Kokoro summary reader](../CKE_KOKORO_READER.md) preflights complete text through CKE's checked planner and provides stop, replace, pause and resume controls for local playback.
- The calendar popup now includes visible `Daily Note`, `Tasks`, `Notes App`, and `Close` actions. Days are clickable: left click selects a date and updates the note preview, right click opens that date's note.
- A compact system widget now shows CPU/RAM usage and opens `btop`, then `htop`, then `top` on click. The keyboard shortcut is `Mod4+Shift+h`.
- A folder utility widget now lives in the top bar. Left click opens home, middle click opens the LinuxUtilities repo folder, right click opens `~/Screenshots`, wheel-up opens the notes folder, and wheel-down opens the AppImage library. It prefers `yazi`, then `ranger`, then `lf`, and falls back to `xdg-open`/`gio`.
- `Mod4+/` opens the translucent fuzzy folder navigator. Enter opens the selected directory graphically, `Ctrl+O` opens a terminal there, and `Alt+C` copies its path. Candidates combine pinned folders, recent selections, optional `zoxide` history, and shallow workspace/document scans; an absolute path can also be typed directly.
- `Mod4+Alt+Space` opens the universal LinuxUtilities surface. One search covers LinuxUtilities actions, folders, desktop applications, open windows, and shell commands. `Mod4+r` remains an alias, while the standard `Mod4+Space` and `Mod4+Shift+Space` layout controls remain unchanged.
- An applications widget now lives in the top bar. Left click opens an AppImage launcher sourced from `~/Programs/AppImage` (or `LINUXUTILS_APPIMAGE_DIR`), middle click opens the full LinuxUtilities program palette, and right click opens the AppImage library folder.
- The network widget now has a direct TUI path: middle click opens `nmtui-connect` inside your terminal emulator so you can browse nearby Wi-Fi networks, and wheel-up opens a quick `nmcli` Wi-Fi scan when available.
- The clock widget now shows local time plus compact Vancouver (`YVR`) and Mumbai (`BOM`) world clocks. Middle click opens a world-clock popup, and `Mod4+Ctrl+i` / `Mod4+Ctrl+v` attempt to switch the system timezone to Mumbai or Vancouver.
- The Awesome right-click menu is built from freedesktop `.desktop` entries when available, so installed applications appear there automatically. It now also includes a custom `LinuxUtilities` submenu for notes, files, AppImages, system monitor, network access, world clock, and timezone actions. Use `LinuxUtilities -> network -> Wi-Fi picker (nmtui)` if you want a browsable Wi-Fi list without remembering widget mouse buttons.
- Each screen now gets its own launcher, host label, and keyboard widget instances, and the bar shortens only text-heavy labels on narrower screens instead of dropping whole widgets. The systray remains on the primary screen because AwesomeWM exposes it as a singleton widget.

## AwesomeWM shortcut help

Press **Super+S** for the [zoomable shortcut guide](../control-center/shortcuts.png).
Use **Ctrl+F** to search and **Ctrl+wheel** to resize. **Super+Shift+S** opens the native Awesome popup. **Super+V** starts dictation
with TTS off. Press **F3** in the voice overlay to request a spoken reply for
this message. **Super+Shift+V** requests a fresh spoken status update.

## AwesomeWM HDMI workspace sync

Press **Super+Shift+W** after an HDMI cable change. **Super+W** opens the main menu.

Run `make monitor-sync-install` once, then run `monitor-sync` after plugging or
unplugging HDMI. You can also use `make monitor-sync` or right-click the desktop
and choose **LinuxUtilities → sync HDMI workspaces** after loading this config.

On unplug, run it before another display tool disables HDMI-1. The command moves
windows to matching numbered tags on eDP-1, then disables HDMI. If HDMI is already
off, the old assignments cannot be inferred. On reconnect, HDMI extends to the
right and only marked windows return, using their current tag numbers. The last
selected HDMI tag reopens. Closing a window discards its marker. Requires X11,
AwesomeWM, awesome-client, xrandr and flock.

## Local Overrides

Machine-specific defaults no longer need to live in the shared `Makefile`.

Optional override files:
- `config/local.mk`
- `config/host/<hostname>.mk`

Starter template:

```bash
cp config/local.mk.example config/local.mk
```

Good candidates for overrides:
- `WACOM_OUTPUT`
- `REVEAL_URL`
- `PRESENT_WACOM_MODE`
- `MANIM_DIR`
- `SMB_530_HOST`, `SMB_530_SHARE`, `SMB_530_MOUNT`
- `AUDIO_OUTPUT_SINK`
- `BT_CARD`
- `BT_DEVICE`

AwesomeWM validation:

```bash
make awesome-test   # rc.lua syntax, module-tree staging, binding/deploy checks
make test-fast      # pre-commit fast checks including AwesomeWM + docs build
```

The AwesomeWM test path now covers:
- `rc.lua` syntax in-repo
- runtime smoke wrappers for `tests/awesomewm_module_smoke_rc.lua` and `tests/awesomewm_bindings_smoke_rc.lua` via `tests/awesomewm_runtime_smoke.sh`
- a staged `$XDG_CONFIG_HOME/awesome` tree using the installed module layout
- Make deploy dry-runs so `linuxutils/*.lua` stays part of the install contract
- the calendar/notes popup controller and clock wiring smoke path

The runtime smoke wrapper will explicitly skip when this environment cannot provide a usable virtual X11 display.
