# Linux Utilities Shortcut Cheat Sheet

Reference for the current setup in this repo (`rc.lua`, `workspace_shortcuts.sh`, `workspace_browse.sh`, `presenter_dash.sh`).

## Voice shortcuts

- Super + V opens dictation.
- Highlight text and press Super + A to preview it in the reader. Press Space to listen. Super + Alt + V also works.
- If the selection is missing, copy it and press Use clipboard in the reader.
- Super + Alt + X stops all reader windows.

## Key Legend

- `Mod4` = Super/Windows key
- `Mod1` = Alt key
- `Ctrl` = Control key
- `Shift` = Shift key

## Presenter / Recording Shortcuts

### Gromit-MPX (draw over any app)

| Shortcut | Action |
| --- | --- |
| `F6` | Toggle draw mode on/off |
| `Shift+F6` | Clear all strokes |
| `Ctrl+F6` | Undo stroke |
| `Ctrl+Shift+F6` | Redo stroke |
| `Alt+F6` | Toggle overlay visibility |
| `Ctrl+Alt+F6` | Quit gromit overlay |

Tips:
- If mouse is stuck drawing, press `F6` to leave draw mode.
- `Esc` does not quit gromit. Use `Ctrl+Alt+F6` (or `gromit-mpx -q`).

Install profile once (auto-selects a compatible profile):

```bash
./install_gromit_profile.sh
```

Draw-mode map (compat profile, from `config/gromit-mpx.cfg`):

| Hold while dragging | Tool |
| --- | --- |
| none | Cyan pen |
| `Shift` | Yellow marker |
| `Ctrl` | Arrow pen |
| `Alt` | Red pen |
| `Mouse Button2` | Fine pen |
| `Mouse Button3` | Eraser |

Advanced shape map (for newer Gromit builds) can be installed with:

```bash
GROMIT_PROFILE_MODE=advanced ./install_gromit_profile.sh
```

### Presenter Dash (animated flow lines/arrows)

| Shortcut | Action |
| --- | --- |
| `Alt+F11` | Set anchor at current cursor |
| `F11` | Draw animated dashed segment (anchor -> cursor) |
| `Shift+F11` | Draw animated dotted segment |
| `Ctrl+F11` | Draw animated solid segment |
| `Mod4+F11` | Draw animated arrow segment |
| `Ctrl+Alt+F11` | Reset anchor |

CLI helper:

```bash
./presenter_dash.sh anchor
./presenter_dash.sh dash
./presenter_dash.sh dot
./presenter_dash.sh solid
./presenter_dash.sh arrow
./presenter_dash.sh clear
./presenter_dash.sh undo
./presenter_dash.sh redo
./presenter_dash.sh reset
```

Optional tuning:
- `PRESENTER_DASH_COLOR` (default `#00d4ff`)
- `PRESENTER_DASH_THICKNESS` (default `6`)
- `PRESENTER_DASH_FRAME_SLEEP` (default `0.012`)

Dependencies:
- `gromit-mpx`
- `xdotool`

### Cursor Spotlight

| Shortcut | Action |
| --- | --- |
| `F7` | Toggle spotlight |
| `F9` | Less dim |
| `F10` | More dim |
| `Shift+F9` | Smaller radius |
| `Shift+F10` | Larger radius |
| `Mod4+g` | Fallback toggle |
| `Mod4+[ / Mod4+]` | Fallback dim down/up |
| `Mod4+- / Mod4+=` | Fallback radius down/up |
| `Ctrl+Alt+g` | Alternate fallback toggle |
| `Ctrl+Alt+[ / Ctrl+Alt+]` | Alternate fallback dim down/up |
| `Ctrl+Alt+- / Ctrl+Alt+=` | Alternate fallback radius down/up |

Spotlight process:
- `Esc` exits spotlight.

### Screenshot Capture

| Shortcut | Action |
| --- | --- |
| `F8` | Open Flameshot capture |
| `Print` | Open Flameshot capture |

### Teleprompter (local window)

Launch:

```bash
./launch_teleprompter.sh
```

In-app keys:

| Key | Action |
| --- | --- |
| `Space` | Play / Pause |
| `R` | Reset to top |
| `F` | Toggle focus mode |
| `M` | Toggle mirror mode |
| `Up / Down` | Increase / decrease speed |
| `[` / `]` | Smaller / larger font |

ATEM tip:
- Use extended display mode.
- Keep teleprompter on laptop panel.
- Keep HDMI output for browser/terminal feed.

### Presenter Canvas (local live whiteboard)

Launch:

```bash
./launch_presenter_canvas.sh
```

Notes:
- Launcher serves the repo on `http://127.0.0.1:${PRESENTER_CANVAS_PORT:-38947}` for ES module loading.
- Override port with `PRESENTER_CANVAS_PORT=39001 ./launch_presenter_canvas.sh`.

In-app keys:

| Key | Action |
| --- | --- |
| `1..9` and `0` | Tool select (select/pen/line/arrow/rect/ellipse/text/icon/eraser/pan) |
| `Ctrl+S` / `Ctrl+O` | Save JSON / Load JSON |
| `Ctrl+Shift+S` | Export DSL starter JSON |
| `Ctrl+Z` / `Ctrl+Y` | Undo / Redo |
| `Delete` | Delete selected shape |
| `F` | Focus mode |
| `H` | Show/hide controls |
| `G` | Toggle grid |
| `Wheel` | Zoom |
| `Middle drag` or Pan tool | Move camera |

Wacom + Presenter Canvas quick map:

```bash
make wacom                 # default HDMI output
make wacom-switch          # cycle to next connected monitor
make wacom-external        # auto-detect external output (prefers HDMI)
make wacom-help
```

Reveal.js + Canvas launch (single command):

```bash
# reveal.js + presenter canvas
make present-live REVEAL_URL=http://127.0.0.1:8000

# optional third window (code/docs) + external tablet remap
make present-live REVEAL_URL=http://127.0.0.1:8000 CODE_URL=https://github.com/your/repo PRESENT_WACOM_MODE=external
```

`PRESENT_WACOM_MODE`:
- `none` (default), `default`, `external`, `switch`, or explicit output name like `HDMI-1`.

### Shorts Studio (transcript-driven captions)

```bash
# record audio
make shorts-record SHORTS_RECORD_OUTPUT=/tmp/voice.wav SHORTS_RECORD_DURATION=60

# transcribe audio/video into JSON
make shorts-transcribe SHORTS_AUDIO=/tmp/voice.wav SHORTS_TRANSCRIPT=/tmp/voice.json

# render MP4 with styled captions
make shorts-render SHORTS_VIDEO=input.mp4 SHORTS_TRANSCRIPT=/tmp/voice.json SHORTS_STYLE=config/shorts_style_default.json SHORTS_OUTPUT=/tmp/short.mp4
```

Main style file:
- `config/shorts_style_default.json`

Main tool:
- `scripts/shorts_studio.py`

### Storyboard DSL Player (timeline parser/player)

Launch:

```bash
./launch_presenter_storyboard.sh
```

In-app keys:

| Key | Action |
| --- | --- |
| `Space` | Play / Pause |
| `R` | Reset timeline |
| `Ctrl+Enter` | Validate DSL + Play |
| `Ctrl+S` | Save DSL JSON |
| `F` | Focus mode |
| `H` | Toggle side panel |
| `.` / `,` | Speed up / slow down |

Preset buttons:
- `CKE Train Preset` -> LLM training step storyboard template
- `CKE Infer Preset` -> decode/inference storyboard template

Common DSL actions:
- `show`, `hide`, `draw`, `move`, `pulse`, `zoom`, `pan`
- `morph` (scene transition by `from` + `to` ids)
- targets: exact id, `*`, `type:edge`, `type:icon`

## Mouse Shortcuts (AwesomeWM)

### Desktop/root

| Input | Action |
| --- | --- |
| `Right click` | Open main menu |
| `Wheel up/down` | Next/previous tag |
| `Button 8` | Flameshot capture |
| `Button 9` | Open Linux Control Center (client-aware cwd) |
| `Mod4 + Middle click` | Toggle mute |
| `Mod4 + Wheel up/down` | Volume up/down |

### Client window

| Input | Action |
| --- | --- |
| `Left click` | Focus/raise client |
| `Button 8` | Flameshot capture |
| `Button 9` | Open Linux Control Center for that client |
| `Mod4 + Left drag` | Move window |
| `Mod4 + Right drag` | Resize window |

### Wibar widgets

| Widget input | Action |
| --- | --- |
| `Audio left click` | Open `pavucontrol` |
| `Audio right click` | Toggle mute |
| `Audio wheel` | Volume up/down |
| `Battery left click` | Open power manager |
| `Battery right click` | Refresh battery status |
| `Network left click` | Open network manager |
| `Network middle click` | Open terminal Wi-Fi picker (`nmtui-connect`) |
| `Network right click` | Refresh network status |
| `Network wheel up` | Open Wi-Fi scan (`nmcli`/`nmtui`) |
| `Bluetooth left click` | Open bluetooth manager |
| `Bluetooth right click` | Refresh bluetooth status |
| `System left click` | Open `btop` / `htop` / `top` |
| `System right click` | Refresh CPU/RAM usage |
| `Folders left click` | Open home folder |
| `Folders middle click` | Open LinuxUtilities folder |
| `Folders right click` | Open `~/Screenshots` |
| `Folders wheel up` | Open notes folder |
| `Folders wheel down` | Open AppImage library |
| `Apps left click` | Open AppImage launcher |
| `Apps middle click` | Open full LinuxUtilities program palette |
| `Apps right click` | Open AppImage library folder |
| `Mail left click` | Open Thunderbird |
| `Mail right click` | Open Thunderbird calendar |
| `Clock left click` | Toggle large calendar popup |
| `Clock middle click` | Show world clock popup |
| `Clock right click` | Open time preferences |
| `Clock wheel up/down` | Previous/next month in popup |
| `Calendar day left click` | Select that date and update note preview |
| `Calendar day right click` | Open that date's note |
| `Calendar popup Daily Note` | Open the selected date note |
| `Calendar popup Tasks` | Open `tasks.md` in the notes vault |
| `Calendar popup Notes App` | Open the notes vault/app |
| `Calendar popup Close` | Hide the popup without returning to the clock |

## Core AwesomeWM Keyboard Shortcuts

### General

| Shortcut | Action |
| --- | --- |
| `Mod4+s` | Show hotkeys help |
| `Mod4+Return` | Open terminal |
| `Mod4+w` | Show main menu |
| `Mod4+p` | Show menubar |
| `Mod4+r` | Program launcher (rofi + custom LinuxUtilities commands) |
| `Mod4+Shift+h` | Open system monitor (`btop` -> `htop` -> `top`) |
| `Mod4+Ctrl+t` | Show world clock popup |
| `Mod4+Ctrl+i` | Set timezone to Mumbai (`Asia/Kolkata`) |
| `Mod4+Ctrl+v` | Set timezone to Vancouver (`America/Vancouver`) |
| `Mod4+Shift+r` | Run prompt (classic) |
| `Mod4+x` | Lua execute prompt |
| `Mod4+Ctrl+r` | Reload awesome |
| `Mod4+Shift+q` | Quit awesome |

### Menu shortcuts

| Menu path | Action |
| --- | --- |
| `Desktop right click -> LinuxUtilities -> network -> Wi-Fi picker (nmtui)` | Browse and connect to nearby Wi-Fi networks in a terminal UI |
| `Desktop right click -> LinuxUtilities -> network -> Wi-Fi scan (nmcli)` | Show a raw nearby-network scan in a terminal |
| `Desktop right click -> LinuxUtilities -> notes` | Open notes app, daily note, tasks note, or notes folder |

### Tags/workspaces

| Shortcut | Action |
| --- | --- |
| `Mod4+Left / Mod4+Right` | Previous/next tag |
| `Mod4+Escape` | Restore previous tag |
| `Mod4+1..9` | View tag 1..9 |
| `Mod4+Ctrl+1..9` | Toggle tag display |
| `Mod4+Shift+1..9` | Move focused client to tag |
| `Mod4+Ctrl+Shift+1..9` | Toggle focused client on tag |

### Client focus and movement

| Shortcut | Action |
| --- | --- |
| `Mod4+j / Mod4+k` | Focus next/previous client |
| `Mod4+Shift+j / Mod4+Shift+k` | Swap with next/previous client |
| `Mod4+Ctrl+j / Mod4+Ctrl+k` | Focus next/previous screen |
| `Mod4+u` | Jump to urgent client |
| `Mod4+Tab` | Switch back to previous client |
| `Mod4+Ctrl+n` | Restore minimized client |

### Layout

| Shortcut | Action |
| --- | --- |
| `Mod4+h / Mod4+l` | Decrease/increase master width |
| `Mod4+Shift+h / Mod4+Shift+l` | Increase/decrease master clients |
| `Mod4+Ctrl+h / Mod4+Ctrl+l` | Increase/decrease columns |
| `Mod4+Space / Mod4+Shift+Space` | Next/previous layout |

### Focused client state

| Shortcut | Action |
| --- | --- |
| `Mod4+f` | Toggle fullscreen |
| `Mod4+Shift+c` | Close client |
| `Mod4+Ctrl+Space` | Toggle floating |
| `Mod4+Ctrl+Return` | Move client to master |
| `Mod4+o` | Move client to another screen |
| `Mod4+t` | Toggle keep on top |
| `Mod4+n` | Minimize client |
| `Mod4+m` | Maximize/unmaximize |
| `Mod4+Ctrl+m` | Maximize vertically |
| `Mod4+Shift+m` | Maximize horizontally |

## Media Keys

| Key | Action |
| --- | --- |
| `XF86AudioRaiseVolume` | Volume up |
| `XF86AudioLowerVolume` | Volume down |
| `XF86AudioMute` | Toggle mute |
| `XF86MonBrightnessUp` | Brightness up |
| `XF86MonBrightnessDown` | Brightness down |
| `F12` | Fallback brightness up |
| `Shift+F12` | Fallback brightness down |
| `XF86AudioPlay` / `XF86AudioPause` | Play/pause active media |
| `XF86AudioNext` | Next track |
| `XF86AudioPrev` | Previous track |

Brightness key behavior:
- AwesomeWM brightness actions try `brightnessctl`, then `light`, then `xbacklight`, then writable `/sys/class/backlight/*`, then `xrandr` brightness on the current primary/internal display.
- On many laptops, `xrandr` is only a software-dimming fallback. Install `brightnessctl` for proper hardware backlight control when available.
- HDMI and other external monitors usually do not use the laptop backlight interface. They may ignore these keys unless they expose an `xrandr` brightness property; true external-monitor brightness control usually needs DDC/CI tools such as `ddcutil`.

## Workspace Shell Shortcuts

Install once:

```bash
./install_workspace_shortcuts.sh
source ~/.bashrc
```

Navigation commands:

| Command | Target |
| --- | --- |
| `ws` | `/home/antshiv/Workspace` |
| `aero` | `/home/antshiv/Workspace/AeroDynControlRig` |
| `aml` | `/home/antshiv/Workspace/AttitudeMathLib` |
| `ant` | `/home/antshiv/Workspace/antsand.com` |
| `ck` | `/home/antshiv/Workspace/C-Kernel-Engine` |
| `ct` | `/home/antshiv/Workspace/C-Transformer` |
| `dls` | `/home/antshiv/Workspace/DronelinuxSystem` |
| `dtr` | `/home/antshiv/Workspace/DroneTestRig` |
| `genai` | `/home/antshiv/Workspace/Generative-AI-with-LLMs` |
| `lu` | `/home/antshiv/Workspace/LinuxUtilities` |
| `sn` | `/home/antshiv/Workspace/ShivasNotes` |

Helper commands:
- `ws_help` -> print all shortcuts
- `ws_status` -> status summary
- `browse` -> interactive workspace browser
- `project_find <pattern>` -> quick directory search

`browse` controls:

| Key | Action |
| --- | --- |
| `Up / Down` | Move selection |
| `Enter` | Open directory/item |
| `Left / Backspace` | Go back one level |
| `h` or `?` | Help/details |
| `q` | Quit |

## Linux Control Center Utilities Tab

Buttons available:
- Pavucontrol
- CC Switch
- Flameshot
- Network
- Bluetooth
- Workspace
- Screenshots
- Terminator
- Cursor Spotlight
- Build Spotlight
- Gromit Draw
- Gromit Clear
- Dash Anchor
- Dash Segment
- Dot Segment
- Arrow Segment
- Install Gromit Profile
- Shortcut Cheat Sheet
- Teleprompter
- Presenter Canvas
- Storyboard DSL
- Manim Workspace
- Manim Version
- Manim Smoke
