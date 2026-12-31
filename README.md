# Linux Utilities

[Linux Utilities manual](https://linuxutilities.antshiv.com/) · [Dictate a request](https://linuxutilities.antshiv.com/guides/record-a-voice-note) · [Hear the reply](https://linuxutilities.antshiv.com/guides/hear-an-agent-reply)

## Set up a new AwesomeWM laptop

On Ubuntu 24.04 or Linux Mint 22 with Git, sudo, PipeWire and a systemd user session, run this once as your regular user from a folder that can hold a permanent checkout.

```bash
mkdir -p "$HOME/Workspace" &&
git clone https://github.com/antshiv/LinuxUtilities.git "$HOME/Workspace/LinuxUtilities" &&
"$HOME/Workspace/LinuxUtilities/install-desktop" --install
```

This installs system packages, builds Control Center, installs local Whisper and Kokoro (several GB), enables the speech service at login and backs up and replaces your user Awesome configuration. Choose **Awesome** at login or press **Start+Ctrl+R** inside Awesome. **Start+S** opens shortcuts. **Start+R** finds Printers, Calendar, Day Notes and Awesome Layout.

For the desktop without models, append `--without-voice`. Full speech needs AVX2, FMA and Python 3.11–3.13. Keep the checkout in place. For updates use `~/.local/bin/linuxutilities update`. [Installation, package builds and rollback](docs/desktop-install.md).

Setup creates `~/Workspace` for projects, `~/Software` for third-party source and `~/Programs` for local installs. Open **Folders** with `linuxutilities folders`. Existing users can run `linuxutilities folders init` independently. [Building software locally](docs/desktop-install.md#building-software-locally).

![Linux Terminal](assets/linuxterminal.png)

This repository is best understood as three connected pieces rather than a generic utilities dump:
- AwesomeWM configuration and desktop automation
- Presentation tooling (canvas, spotlight, launch flows, Wacom/audio helpers)
- Linux control-center and workflow helpers

The primary objective is to streamline daily tasks, automate repetitive actions, and keep those workflows documented and reproducible.

## Copy screenshots into a project

After desktop setup or `make linuxutils-install`, open a new Bash terminal in a project and run `i`. It copies new `Screenshot*.png` files from Downloads, Pictures, Pictures/Screenshots, ~/Screenshots and the Flameshot save directory into the project's `Screenshots/`. Originals stay in place. Identical imports are skipped and conflicting names get a suffix. The command prints an analysis prompt with absolute paths and copies it to the clipboard. Nothing is submitted.

Use `i --history` to list the five most recent copies or `linuxutilities i` if you already have a different `i` alias. The original `./import_screenshots.sh` still moves files by default.

## Default applications

Press **Start+R** and search for **Default Apps**, or run `linuxutilities --panel defaults`. Select a row such as **Folders**, choose an installed application and confirm **Set default**. This changes your account's association for that type. HTTPS, HTTP and saved HTML files have separate rows.

For other formats, select **Choose by file…** and pick a sample. The panel identifies the file type without launching the file. Confirm to change the default for every file of that type. **Advanced settings** opens Xfce’s `xfce4-mime-settings` when installed. Applications with their own preferences may override desktop defaults.

## Check time zone rules

Open **Calendar → Time zone**. LinuxUtilities checks the configured region offline when Calendar opens. **Check clock** indicates a discrepancy or a failed check. If your clock is wrong, **Update rules…** opens a terminal for confirmation and administrator authentication.

```bash
linuxutilities timezone
linuxutilities timezone check --zone America/Vancouver
linuxutilities timezone update
```

The check uses the system's IANA region. It compares hourly UTC offsets over 366 days when the installed rules predate the bundled reference. Newer system rules take precedence. The reference is a snapshot, so a matching result cannot rule out later government changes. To update the snapshot, copy the public-domain `/usr/share/zoneinfo/tzdata.zi` from a verified newer distribution package into `scripts/timezones/` and rerun the time zone tests.

The updater refreshes APT indexes and requests only the tzdata upgrade and its dependencies. It preserves your region and network time settings. If the distribution still lacks a correction, the check shows the expected offset and leaves system files untouched. Reopen Calendar to check again. Applications that cache time zones may need restarting. Check exit codes are 0 for agreement, 1 for a difference and 2 for an error.

## Accessible voice workspace

### Talk to your terminal

On **Linux Mint, Ubuntu or Debian** with Git, sudo and a working PipeWire desktop, start in a directory without an existing LinuxUtilities checkout.

```bash
git clone --depth 1 https://github.com/antshiv/LinuxUtilities.git && LinuxUtilities/install-voice --desktop
```

On X11, this installs Terminator and Pavucontrol, prepares Whisper Base and opens a practice note once the local CKE server is ready. From an extracted Debian bundle, simply run `bash start.sh` instead. For Parakeet use `bash start.sh parakeet`.

Press **Enter**, speak, then press **Enter** again. Audio and text stay in `~/VoiceNotes`. Type **COPY** and press Enter, then paste with **Ctrl+Shift+V** in your editor or agent. Nothing is submitted automatically.

Keep the server terminal open. **Super+V** opens a fresh note in the focused Terminator window. If AwesomeWM already owns the shortcut, use `cke-voice note`. Ctrl+C in the server terminal ends the session. Restart with `cke-voice desktop`.

For listening and speaking together, run `./install-voice --model parakeet --full` in the checkout. This installs the package and starts both services. From a second terminal, try `cke-voice demo` for a synthetic speech round trip without a microphone. Then use `cke-voice connect` to dictate. The model downloads and native build happen under your account. An existing managed CKE checkout without the resident server is fast-forwarded from the official repository.

Kokoro uses a separate environment with Python 3.11–3.13 and the pinned CKE source revisions for Kokoro and Misaki. The tested CPU configuration is x86-64 with AVX2 and FMA. Install the matching Python venv package if your distro ships another Python version. Allow several GB for models, conversion tools and build output.

For the standalone recorder, run `./install-voice`. APT installs the desktop and build dependencies after you approve the transaction. The installer then runs as your regular user, fetches C-Kernel-Engine and Whisper Base, compiles the CPU runtime, checks it and opens the picker. Allow several minutes and several GB on first use. Press Enter to record and Enter again to stop.

To start with a different model, run `./install-voice --model parakeet`. Choose `cohere-nano` or `cohere-2` for Cohere Transcribe 2 on an AVX-512 BF16 host. Original `cohere` uses the [cstr community GGUF](https://huggingface.co/cstr/cohere-transcribe-03-2026-GGUF). Check the model terms before downloading. The installer fetches just the requested model. Allow extra build time for oneDNN with Transcribe 2.

Next time, open **CKE Voice** from the applications menu or run `cke-voice` from any folder. The standalone recorder saves a file without submitting text to an agent. For an existing speech server, use `./install-voice --client` followed by `cke-voice connect studio` with your SSH alias.

[Package download, removal and manual setup](docs/_pages/voice-workspace.html#quickstart). The commands below also work from a checkout with the prerequisites installed. After package installation, replace `./voice` with `cke-voice`.

| Command | What it does |
| --- | --- |
| `./voice setup` | Prepare Whisper Base without opening the microphone |
| `./voice models` | List models and local installation status |
| `./voice setup --model cohere-nano` | Add a verified local option to the picker |
| `./voice --model parakeet` | Prepare Parakeet if needed and record locally |
| `./voice serve --model cohere-2` | Serve installed models on loopback with Cohere 2 as the default |
| `./voice connect` | Record using the server on this computer |
| `./voice serve --tts` | Start CKE ASR on 8110 and Kokoro speech on 8111 |
| `./voice demo --output sample.wav` | Synthesize a sentence and transcribe it back without using a microphone |
| `./voice speak --text "Hello there."` | Stream Kokoro to PipeWire. Use `--output hello.wav` to save instead |
| `./voice connect studio --model parakeet` | Select an installed model per request through SSH |
| `./voice connect studio` | Use the server on your SSH host named studio |
| `./voice pane` | Open dictation beside a supported Terminator prompt |
| `./voice pane studio` | Use that SSH speech host for pane dictation |
| `./voice recover` | Review and copy a recent saved transcript |

Press **Super+V** in a supported Terminator pane. Choose a speech model, speak, then press **Enter** to stop and review the transcript. You can use your own speech recognition even when your terminal agent has no voice mode.

![Super+V demo. Search for Parakeet, watch live drafts appear and review the completed transcript.](docs/assets/voice/super-v.gif)

*Recorded with sample speech in an isolated terminal. The demo uses Parakeet on a second computer over SSH and stops before sending anything to an agent.*

- **Keep audio on your laptop.** Press Enter on Whisper Base for local transcription with [C-Kernel-Engine](https://github.com/C-Kernel-Engine/C-Kernel-Engine).
- **Use a second computer.** With the optional Ryzen setup, type `/para` for Parakeet or `/nano` for Cohere Transcribe 2 Nano. The picker shows the destination before recording.
- **Bring your own model.** For a self-hosted assistant, run `python3 scripts/voice_note.py --live --allow-default-mic` and use the saved text as input. Automatic pane delivery requires a supported target. The agent you choose determines where submitted text goes.

[Setup, keyboard controls and screenshots](docs/_pages/voice-workspace.html#live-dictation) · [Download MP4](docs/assets/voice/super-v.mp4) · [Static preview](docs/assets/voice/picker.png)

Press **Super+Shift+V** to hear a fresh status update. You can also dictate a long note to disk or navigate by controller. Start by checking the microphone.

```bash
/usr/bin/python3 scripts/voice_microphone_check.py
```

The [voice workspace guide](https://antshiv.github.io/LinuxUtilities/voice-workspace.html) covers setup, local CKE Whisper, optional Kokoro speech, shortcuts and recovering a take. The [guide source](docs/_pages/voice-workspace.html) travels with this checkout. Recordings and transcripts are saved under `~/VoiceNotes/`.

## My Setup

![My awesomeWM setup](assets/awesomeWMTerminal.png)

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
- The [CKE Kokoro summary reader](docs/CKE_KOKORO_READER.md) preflights complete text through CKE's checked planner and provides stop, replace, pause and resume controls for local playback.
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

Press **Super+S** for the [zoomable shortcut guide](docs/control-center/shortcuts.png).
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

## LinuxUtilities Make Targets

Use these to check dependencies, warn about missing runtime tools, and build everything:

```bash
# full dependency pass + build all binaries into build/bin
make linuxutils

# same, but also install binaries into ~/Programs/bin
make linuxutils-install
```

Dependency-only helpers:

```bash
make apt-check           # warns if apt metadata looks stale
make deps-check-build    # required build deps (fails if missing)
make deps-check-runtime  # optional runtime deps (warn-only)
```

Wacom mapping helper:

```bash
make wacom
make wacom-list-outputs
make wacom-list-devices
make wacom-set-screen OUTPUT=HDMI-1
make wacom-switch

# shortcuts (easier to remember)
make wacom-hdmi
make wacom-external
make wacom-help
```

`make wacom-switch` cycles across currently connected outputs. If only one
display is connected, it will map to the same output each time.

Override default HDMI output name if needed:

```bash
make wacom WACOM_OUTPUT=HDMI-A-1
```

Samba mount helper (`10.0.0.119` / `shared`):

```bash
# probe host + list shares
make samba-530-probe

# mount //10.0.0.119/shared -> /mnt/w530
make mount-530

# unmount later
make umount-530

# storage summary + USB drive helpers
make drives-status
make drives-mount-external
make drives-open-external
make drives-unmount-external
make drives-eject-external
make drives-auto-start
make drives-auto-stop
make drives-samba-status
make drives-samba-guide
```

![Samba setup flow](docs/assets/svg/samba-setup-flow.svg)

If guest access is disabled, create `~/.smbcredentials-530`:

```ini
username=YOUR_USER
password=YOUR_PASSWORD
domain=WORKGROUP
```

Then lock it down:

```bash
chmod 600 ~/.smbcredentials-530
```

Live presentation launcher (reveal.js + canvas + optional code tab):

```bash
# reveal + presenter canvas
make present-live REVEAL_URL=http://127.0.0.1:8000

# also open a code/doc window and auto-map tablet to first external display
make present-live REVEAL_URL=http://127.0.0.1:8000 CODE_URL=https://github.com/your/repo PRESENT_WACOM_MODE=external

# one-click prep profile (audio + bluetooth + wacom + support apps)
make present-profile PRESENT_WACOM_MODE=external

# prep profile + launch reveal/canvas live workflow
make present-profile-live REVEAL_URL=http://127.0.0.1:8000

# list available profile names (from config/presentation_profiles.json)
make present-profile-list

# bluetooth headset profile helpers (mic mode vs music mode)
make audio-help
make audio-status
make audio-bt-mic
make audio-bt-music
make audio-bt-recover
```

Optional overrides for Bluetooth profile helpers:

- `AUDIO_OUTPUT_SINK=<sink_name>` to force output (useful to keep HDMI output in mic mode)
- `BT_CARD=<bluez_card...>` to target a specific headset card
- `BT_DEVICE=<MAC>` to target a specific headset by Bluetooth address

`make audio-bt-recover` is the recovery path for the failure we just hit: headset still shows as Bluetooth-connected, but PipeWire lost the `bluez_output.*` sink after an OOM, restart, or stale transport. It restarts the user audio services, reconnects the headset, restores A2DP playback, and moves active streams back to the Bluetooth sink.

Device status is event-driven rather than dependent on rapid desktop polling. Install the user service once:

```bash
make device-events-install
make device-events-status
```

The bridge listens to `pactl subscribe`, `nmcli monitor`, and `bluetoothctl --monitor`, then emits a small session D-Bus signal consumed by AwesomeWM. The bar refreshes immediately when audio, network, or Bluetooth state changes and retains a 60-second fallback refresh.

Focused controls are available from the bar or keyboard:

- `Mod4+Ctrl+A`: Audio
- `Mod4+Ctrl+B`: Bluetooth
- `Mod4+Ctrl+W`: Network and connectivity

The control center accepts `--panel audio`, `--panel bluetooth`, and `--panel network` for direct launches.

`PRESENT_WACOM_MODE` options:
- `none` (default): do not change mapping
- `default`: run `make wacom`
- `external`: run `make wacom-external`
- `switch`: run `make wacom-switch`
- `<output>`: map directly to that output, e.g. `PRESENT_WACOM_MODE=HDMI-1`

AwesomeWM launcher upgrades:

```bash
# install LinuxUtilities app entries (shows up in rofi drun / app menus)
make desktop-install
```

- `Mod4+Alt+Space` (or its `Mod4+r` alias) now opens a richer launcher path:
  - grouped LinuxUtilities actions with icons
  - pinned favorites + recent command history
  - folders from pinned locations, recents, optional `zoxide`, workspaces, data, and mounted storage
  - one-click Presentation Prep / Presentation Live profile actions
  - regular desktop apps (`drun`)
  - raw command mode (`run`)
- `Mod4+r` uses `config/rofi_linuxutilities.rasi` when present.
- `Mod4+Shift+r` keeps the classic Awesome run prompt.

Optional dependency for media play/pause keys and launcher polish:

```bash
sudo apt install playerctl rofi
```

Profile tuning:

- Edit `config/presentation_profiles.json` for `work`, `present`, `record`.
- Per run override:
  - `PRESENT_PROFILE=<name> make present-profile`
  - `PRESENT_PROFILE=<name> make present-profile-live`

Manim helpers:

```bash
make manim-help
make manim-version
make manim-smoke
make manim-scene MANIM_FILE=smoke.py MANIM_SCENE=Smoke MANIM_QUALITY=ql
make manim-shell
```

## Scripts:

- `import_screenshots.sh`: A utility to manage screenshots and phone photos, moving them to designated directories and generating prompts for AI CLI tools.
- `rc.lua`: (AwesomeWM configuration file) - This file likely contains custom configurations for the Awesome Window Manager, tailoring its behavior and appearance to my specific needs.
- `redshift.sh`: A script likely related to Redshift, a program that adjusts the color temperature of the screen according to your surroundings, reducing eye strain.
- `remove_duplicate_assets.sh`: A script to identify and remove duplicate files, helping to keep the system clean and organized.
- `rescue-windows.sh`: A script potentially used for recovery or specific interactions with a Windows environment, possibly in a dual-boot or virtualized setup.
- `cursor_spotlight.c`: Lightweight X11 cursor spotlight overlay utility.
- `build_cursor_spotlight.sh`: Build helper for `cursor_spotlight`.
- `launch_present_live.sh`: Opens reveal.js + Presenter Canvas (+ optional code URL) for live presentation flow.
- `scripts/audio_bt_profile.sh`: Switch Bluetooth headset between mic mode (`HFP/HSP`) and music mode (`A2DP`), show status/help, and recover playback after PipeWire/Bluetooth desync.
- `MICROPHONE_HELP.md`: Quick operational guide for Bluetooth mic profile behavior and sink/source routing.
- `scripts/presentation_mode.sh`: One-click presentation profile (`prep` / `live`).
- `scripts/awesome_program_launcher.sh`: Custom rofi launcher mode (favorites + recents + grouped actions).
- `scripts/install_desktop_entries.sh`: Installs LinuxUtilities `.desktop` entries for launcher integration.
- `manim_tools.sh`: Manim helper launcher (version/smoke/scene/shell, terminal modes included).
- `mount_530.sh`: Samba mount helper for `//10.0.0.119/shared`.
- `umount_530.sh`: Samba unmount helper for `/mnt/w530`.

## Cursor Spotlight Utility

Build/run:

```bash
sudo apt install pkg-config libx11-dev libxext-dev libxfixes-dev libxrender-dev libcairo2-dev
./build_cursor_spotlight.sh
./build/bin/cursor_spotlight --radius 180 --dim 0.68 --fps 50
# optional install target for PATH-based launches
./build_cursor_spotlight.sh --install
# then run as:
~/Programs/bin/cursor_spotlight --radius 180 --dim 0.68 --fps 50
```

Controls:

- Press `Esc` to exit spotlight.
- AwesomeWM hotkeys in `rc.lua`:
  - `F7`: toggle spotlight
  - `F9` / `F10`: less/more dim
  - `Shift+F9` / `Shift+F10`: smaller/larger radius
  - `Mod4+g` and `Ctrl+Alt+g` fallback toggles

The `Utilities` tab now includes:
- `Cursor Spotlight` (toggle)
- `Build Spotlight` (compile helper)
- `Presenter Canvas` (live whiteboard with shape/icon tools + JSON save/load)
- `Storyboard DSL` (timeline parser/player for scripted animations)
- `Teleprompter` (local script reader window)
- `Manim Workspace` (open Manim project shell with venv)
- `Manim Version` (run `manim --version`)
- `Manim Smoke` (run `manim -pql smoke.py Smoke`)

GTK4 Control Center also includes a `Commands` tab:
- quick launcher buttons matching the Mod4+r palette favorites
- one-click `Presentation Prep` and `Presentation Live`
- raw command entry to run shell commands directly from the app

The `Audio` tab now includes direct Bluetooth headset helpers for `BT Mic Mode`, `BT Music Mode`, `BT Status`, `Mic Help`, and `Recover BT Audio` when a headset stays connected but goes silent. It also exposes microphone routing controls for `Use External Mic`, `Use Internal Mic`, `Route Audacity / Teams`, and `Auto Mic Route On/Off`, backed by `scripts/audio_source_route.sh`.

The `Drives` tab now includes:
- external USB drive detection with `Mount External`, `Open External`, `Unmount External`, and `Eject USB Disk`
- a background `Auto Mount On` watcher for newly attached USB drives
- a live status panel for external drives plus the Samba 530 mount state
- terminal-backed `Probe Samba 530`, `Mount Samba 530`, `Unmount Samba 530`, and `Open Samba 530`

The `Dependencies` tab now includes:
- the current `make deps-check-build` and `make deps-check-runtime` output in one place
- apt install guidance for common runtime tools like `pavucontrol`, `rofi`, `blueman`, and `redshift`
- a quick path back to the repo setup docs

AwesomeWM also now exposes the same storage actions under `LinuxUtilities -> storage`, so USB and Samba helpers are reachable from the desktop menu without remembering script names.

## Presenter Drawing (Epic Pen Style)

Install:

```bash
sudo apt install gromit-mpx xdotool
./install_gromit_profile.sh
```

AwesomeWM hotkeys in `rc.lua`:

- `F6`: toggle drawing mode
- `Shift+F6`: clear all strokes
- `Ctrl+F6`: undo stroke
- `Ctrl+Shift+F6`: redo stroke
- `Alt+F6`: toggle overlay visibility
- `Ctrl+Alt+F6`: quit overlay
- `Alt+F11`: set presenter-dash anchor at current cursor
- `F11`: draw animated dashed segment from anchor to cursor (anchor advances)
- `Shift+F11`: draw animated dotted segment
- `Ctrl+F11`: draw animated solid segment
- `Mod4+F11`: draw animated arrow segment
- `Ctrl+Alt+F11`: reset presenter-dash anchor

`Utilities` tab helpers:
- `Gromit Draw` (toggle draw mode)
- `Gromit Clear` (clear strokes)
- `Dash Anchor`, `Dash Segment`, `Dot Segment`, `Arrow Segment` (real-time flow overlays)
- `Install Gromit Profile` (installs `config/gromit-mpx.cfg` to `~/.config/gromit-mpx.cfg`)
- `Presenter Canvas` (opens `presenter_canvas.html` via `launch_presenter_canvas.sh`)
- `Storyboard DSL` (opens `presenter_storyboard.html` via `launch_presenter_storyboard.sh`)
- `Teleprompter` (opens `teleprompter.html` via `launch_teleprompter.sh`)
- `Shortcut Cheat Sheet` (open complete keyboard/mouse/shell mapping)
- `Manim Workspace` (opens terminal in `~/Workspace/manim` with venv)
- `Manim Version` (runs `manim --version` in terminal)
- `Manim Smoke` (runs default smoke render in terminal)

Gromit draw tools in draw mode (compat profile, default):
- hold `Shift`: marker
- hold `Ctrl`: arrow pen
- hold `Alt`: red pen
- hold middle button (`Button2`): fine pen
- hold right button (`Button3`): eraser

Advanced shape profile (rect/circle/smooth/orthogonal) is available for newer
Gromit builds:

```bash
GROMIT_PROFILE_MODE=advanced ./install_gromit_profile.sh
```

Presenter dash helper script:
- `presenter_dash.sh` supports: `anchor`, `dash`, `dot`, `solid`, `arrow`, `clear`, `undo`, `redo`, `reset`

## Teleprompter (ATEM Friendly)

Launch:

```bash
./launch_teleprompter.sh
```

Core controls inside the teleprompter:
- `Space`: play/pause scroll
- `R`: reset to top
- `F`: focus mode
- `M`: mirror mode (for glass teleprompter rigs)
- `Up` / `Down`: speed adjust
- `[` / `]`: font size adjust

ATEM dual-display setup:
- Keep teleprompter on the laptop panel.
- Put browser/terminal windows on the HDMI output that ATEM captures.
- Use extended display mode, not mirrored display mode.

## Presenter Canvas (Live Whiteboard)

Launch:

```bash
./launch_presenter_canvas.sh
```

Note:
- The launcher now serves the repo root on `http://127.0.0.1:${PRESENTER_CANVAS_PORT:-38947}` so ES module imports work reliably.
- You can override the port per run, e.g. `PRESENTER_CANVAS_PORT=39001 ./launch_presenter_canvas.sh`.

Code layout (ES modules):
- `assets/js/presenter-canvas/state.js`: constants, state creation, artboard/state helpers
- `assets/js/presenter-canvas/selection.js`: selection + marquee behavior
- `assets/js/presenter-canvas/handles.js`: point/corner handle editing
- `assets/js/presenter-canvas/pathfinder.js`: pathfinder operations
- `assets/js/presenter-canvas/history.js`: undo/redo history stack
- `assets/js/presenter-canvas/render.js`: frame rendering
- `assets/js/presenter-canvas/main.js`: wiring and app orchestration

Core controls inside the canvas:
- `1..9` and `0`: switch tools (select, pen, line, arrow, rect, ellipse, text, icon, eraser, pan)
- `Ctrl+S` / `Ctrl+O`: save/load canvas JSON
- `Ctrl+Shift+S`: export DSL starter JSON for storyboard timeline player
- `Ctrl+Z` / `Ctrl+Y`: undo/redo
- `Delete`: delete selected shape
- `K`: play/pause timeline transcript mode
- `X`: split selected timeline caption clip at playhead
- `I`: insert motion keyframe at playhead (`Shift+I` deletes nearest keyframe)
- `[` / `]`: jump to previous/next motion keyframe (selected shapes first)
- `S`: toggle snap (grid + shape center/edge guides)
- `F` / `H`: focus mode and show/hide controls
- Mouse wheel: zoom at cursor
- Middle mouse drag or `0` pan tool: move camera

Timeline + transcript mode:
- Open `Timeline / Transcript` in the left panel.
- `Load Transcript JSON`: load timed text segments.
- `Load Audio`: optional audio track for time sync.
- `Play` (or `K`) to scrub time and show live text overlay on canvas.
- Click any transcript row to jump to that segment start.
- Click transcript word chips to jump to exact word timing.
- `Add Caption At Time`: inserts current segment text as editable text object.
- Selected shape motion now supports keyframes:
  - `Apply Motion` creates start/end keyframes from control values.
  - `Insert KF` button (or `I`) inserts a keyframe at playhead.
  - Right-click in the `Shapes` timeline lane inserts keyframe at clicked time.
  - `Set KF From Controls` writes current control values into playhead keyframe.
  - `Delete KF @ Playhead` (or `Shift+I`) removes nearest keyframe.
  - `Trim Start/End %` controls animate stroke trim for line/arrow shapes.
- Caption template panel supports preset styles (`Typewriter`, `Karaoke`, `Impact`, etc.) and `Custom` style controls.
- Karaoke/current-word highlight follows active timeline/audio progress when enabled.
- Transcript segments support optional word-level timestamps for tighter karaoke sync.
- Template buttons now render as style cards (`name + meta`) for faster scanning.
- Sidebar sections are collapsible (layers/shapes/timeline/tools/style/canvas/align/pathfinder/save/notes) so the UI stays compact during longer sessions.
- Tool/action buttons use icon + label styling to reduce visual clutter.
- Bottom timeline editor supports phase-1 clip editing:
  - Drag clip body to move in time.
  - Drag clip edges to trim start/end.
  - `Shift+Click` for multi-select clips.
  - `Split` button (or `X`) at playhead.
  - `Delete Clip` button (or `Delete` when only clips are selected).
  - Snap (`Off/0.1/0.25/0.5/1.0s`) and zoom controls.

Transcript JSON format (supported):

```json
{
  "segments": [
    {
      "start": 0.0,
      "end": 1.6,
      "text": "How can I make all this work?",
      "words": [
        { "text": "How", "start": 0.0, "end": 0.2 },
        { "text": "can", "start": 0.2, "end": 0.4 },
        { "text": "I", "start": 0.4, "end": 0.5 }
      ]
    },
    { "start": 1.6, "end": 3.0, "text": "We animate ideas with timeline captions." }
  ]
}
```

You can also pass the same segment objects as a top-level JSON array.
Word entries accept `text`/`word` and `start`/`end` (or `start_time`/`end_time`, `t0`/`t1`).

Starter sample:
- `assets/examples/presenter-transcript.sample.json`

Presenter Canvas UI (captured on February 21, 2026):

![Presenter Canvas UI](assets/images/presenter-canvas-wacom-workflow.png)

For Wacom on X11, use the Make helpers:

```bash
make wacom                 # map to default HDMI output (HDMI-1)
make wacom-switch          # cycle to next connected monitor
make wacom-external        # auto-pick an external output (prefers HDMI)
make wacom-help
```

Wacom + Presenter Canvas quick flow:
1. Connect HDMI output used for recording.
2. Run `make wacom`.
3. Launch `./launch_presenter_canvas.sh`.
4. Use pen tool (`2`) or arrow tool (`4`) and draw live while recording.

Reveal.js + Presenter Canvas live flow:
1. Start your reveal.js deck (`npm start` in your reveal repo, usually at `http://127.0.0.1:8000`).
2. Run `make present-live REVEAL_URL=http://127.0.0.1:8000 PRESENT_WACOM_MODE=external`.
3. Keep reveal.js on the audience output and Presenter Canvas on the pen display.
4. Optional: add `CODE_URL=<url>` to open code/docs in a third window.

## Shorts Studio (Transcript -> MP4)

Goal: record voice, transcribe it, style captions via JSON, and export short-form video.

```bash
# 1) Record microphone audio (PulseAudio/PipeWire default source)
make shorts-record SHORTS_RECORD_OUTPUT=/tmp/voice.wav SHORTS_RECORD_DURATION=60

# 2) Transcribe to timestamped JSON
make shorts-transcribe SHORTS_AUDIO=/tmp/voice.wav SHORTS_TRANSCRIPT=/tmp/voice.json

# 3) Render captions onto a source video using style template
make shorts-render SHORTS_VIDEO=input.mp4 SHORTS_TRANSCRIPT=/tmp/voice.json SHORTS_STYLE=config/shorts_style_default.json SHORTS_OUTPUT=/tmp/short.mp4
```

Notes:
- Style controls live in `config/shorts_style_default.json` (font, colors, background box, alignment, margins, clip window, aspect).
- Rendering uses `ffmpeg` and outputs H.264/AAC MP4.
- Transcription uses `faster-whisper` or `openai-whisper` if installed.

Install transcription backend (one option):

```bash
pip install faster-whisper
```

Tool entrypoint:
- `scripts/shorts_studio.py` (`transcribe` and `render` subcommands)

## Storyboard DSL Player (Timeline + Parser)

Launch:

```bash
./launch_presenter_storyboard.sh
```

Workflow:
1. Draw scene in Presenter Canvas.
2. Export with `Ctrl+Shift+S` (or `Export DSL Starter` button).
3. Open Storyboard DSL Player and load/edit the generated DSL.
4. Press play and record voiceover.

Built-in presets for your core content:
- `CKE Train Preset`: data -> tokenizer/batch -> forward -> loss -> backprop -> optimizer -> checkpoint
- `CKE Infer Preset`: prompt -> embed/KV -> CKE kernels -> sampler -> next-token loop

Core controls inside the storyboard player:
- `Space`: play/pause
- `R`: reset timeline to 0s
- `Ctrl+Enter`: validate DSL + play
- `Ctrl+S`: save DSL JSON
- `F` / `H`: focus mode / toggle side panel
- `.` / `,`: playback speed up/down

Supported timeline actions:
- `show`, `hide`, `draw`, `move`, `pulse`, `zoom`, `pan`
- targets can be exact id, `*`, or selectors like `type:edge`, `type:icon`
- plus `morph` for scene transition (`from` + `to` ids)

## Shortcut Cheat Sheet

For the full list of shortcuts (AwesomeWM keys, gromit/presenter controls, mouse side buttons, widget clicks, shell navigation, and interactive browse controls), use:

- File: `SHORTCUTS_CHEATSHEET.md`
- Utility tab button: `Shortcut Cheat Sheet`

## Desktop GUI Control Center

For a new AwesomeWM desktop on Debian or Ubuntu, run `./install-desktop --check`
to simulate package installation. The optional `./install-desktop --install`
downloads several GB, installs CKE with Whisper and Kokoro, enables a user speech
service and backs up and replaces the Awesome configuration. Read the
[setup notes](docs/control-center/README.md#installation) first.

See the [Control Center tour and calendar concept](docs/control-center/README.md).

Mouse button 9 opens **Night Light** by default. You can also run
`~/Programs/bin/linux_control_center --panel night-light`.

![Night Light with Reading selected](docs/night-light-reading.png)

Use the three sliders together. The brightness slider dims the image on top of
the hardware backlight, so 100% leaves your brightness keys in control. Contrast
changes midtones while keeping black and white fixed. Check the grayscale strip
to see how much detail you can distinguish.

| Preset | Temperature | Software brightness | Contrast |
| --- | ---: | ---: | ---: |
| [Daylight · Reset](docs/night-light-daylight.png) | 6500 K | 100% | 100% |
| Evening | 4200 K | 80% | 100% |
| Reading | 3200 K | 60% | 90% |
| [Late night](docs/night-light-late-night.png) | 2200 K | 40% | 85% |

Manual changes replace the XRandR color curves on all active displays. Reset
restores a neutral curve. Automatic warmth hands control to Redshift and uses
its own brightness and contrast. Moving any slider pauses automatic warmth.
Screenshots show the controls before the display applies the color curve.
Run `make night-display-test` to verify the curves under Xvfb.

### Control Center features

- `linux_control_center.c`: GTK4 desktop app with:
  - Screenshot browser (multi-select thumbnails, search, open folder, delete selected)
  - Event-controller annotation canvas (Select/Arrow/Line/Rect/Callout/Text/Step tools)
  - Top tool row + quick-style ribbon with horizontal scrolling
  - Right dock per-tool properties and save/export actions
  - Keyboard shortcuts: `Ctrl+A` select all, `Delete`, `Esc`, `Ctrl+Scroll` zoom
- `build_linux_control_center.sh`: Build helper for the GTK4 app.
- GTK4 migration notes: `docs/GTK4_MIGRATION_NOTES.md`

Build/run:

```bash
sudo apt install libgtk-4-dev libxrandr-dev pkg-config
./build_linux_control_center.sh
./build/bin/linux_control_center
# optional install target for AwesomeWM/global launchers
./build_linux_control_center.sh --install
~/Programs/bin/linux_control_center
# recommended explicit root argument
~/Programs/bin/linux_control_center ~/Workspace/LinuxUtilities
```

If screenshot icons/styles look missing after an update, restart using one explicit binary and reset UI state once:

```bash
pkill -f linux_control_center || true
~/Programs/bin/linux_control_center ~/Workspace/LinuxUtilities
mv ~/.config/linuxutilities/control_center_gtk4.ini \
   ~/.config/linuxutilities/control_center_gtk4.ini.bak.$(date +%s)
```

## GTK DSL Starter (Box/Grid Mapping)

- `gtk_dsl_demo.c`: A small declarative GTK4 runtime that reads a `.gdsl` file and maps:
  - `type=box` -> `GtkBox`
  - `type=grid` -> `GtkGrid`
  - `type=label|button|switch|scale|separator` -> matching GTK widgets
- `dsl/workbench.gdsl`: Example layout file you can edit for your own launcher/panels.
- `build_gtk_dsl_demo.sh`: Build helper.

Build/run:

```bash
sudo apt install libgtk-4-dev libxrandr-dev pkg-config
./build_gtk_dsl_demo.sh
./build/bin/gtk_dsl_demo dsl/workbench.gdsl
# optional install target
./build_gtk_dsl_demo.sh --install
~/Programs/bin/gtk_dsl_demo dsl/workbench.gdsl
```

DSL quick notes:

- Parenting/layout:
  - `parent=<id>` to attach under another widget.
  - Inside `box`: use `expand`, `fill`, `padding`.
  - Inside `grid`: use `left`, `top`, `width`, `height`.
- Styling and sizing:
  - `class=<css_class>`
  - `margin`, `margin_top`, `margin_bottom`, `margin_start`, `margin_end`
  - `hexpand`, `vexpand`, `halign`, `valign`
- Actions:
  - For buttons: `on_click=<shell command>`
  - For switches: `on_toggle_on=<cmd>`, `on_toggle_off=<cmd>`
