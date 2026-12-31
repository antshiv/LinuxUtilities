# Make targets and utility scripts

[All guides](../README.md) · [LinuxUtilities](../../README.md)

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

![Samba setup flow](../assets/svg/samba-setup-flow.svg)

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

## Scripts

- `import_screenshots.sh`: A utility to manage screenshots and phone photos, moving them to designated directories and generating prompts for AI CLI tools.
- `rc.lua`: AwesomeWM configuration and module loading.
- `redshift.sh`: Adjust screen color temperature manually or on a schedule.
- `scripts/maintenance/remove_duplicate_assets.sh`: A script to identify and remove duplicate files, helping to keep the system clean and organized.
- `rescue-windows.sh`: Recover windows after docking or undocking.
- `src/cursor-spotlight/cursor_spotlight.c`: Lightweight X11 cursor spotlight overlay utility.
- `build_cursor_spotlight.sh`: Build helper for `cursor_spotlight`.
- `launch_present_live.sh`: Opens reveal.js + Presenter Canvas (+ optional code URL) for live presentation flow.
- `scripts/audio_bt_profile.sh`: Switch Bluetooth headset between mic mode (`HFP/HSP`) and music mode (`A2DP`), show status/help, and recover playback after PipeWire/Bluetooth desync.
- [Microphone guide](MICROPHONE_HELP.md): Quick operational guide for Bluetooth mic profile behavior and sink/source routing.
- `scripts/presentation_mode.sh`: One-click presentation profile (`prep` / `live`).
- `scripts/awesome_program_launcher.sh`: Custom rofi launcher mode (favorites + recents + grouped actions).
- `scripts/install_desktop_entries.sh`: Installs LinuxUtilities `.desktop` entries for launcher integration.
- `manim_tools.sh`: Manim helper launcher (version/smoke/scene/shell, terminal modes included).
- `mount_530.sh`: Samba mount helper for `//10.0.0.119/shared`.
- `umount_530.sh`: Samba unmount helper for `/mnt/w530`.
