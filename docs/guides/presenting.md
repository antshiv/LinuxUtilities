# Presenting and recording

[All guides](../README.md) · [LinuxUtilities](../../README.md)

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
- `Presenter Canvas` (opens `webapps/presenter_canvas.html` via `launch_presenter_canvas.sh`)
- `Storyboard DSL` (opens `webapps/presenter_storyboard.html` via `launch_presenter_storyboard.sh`)
- `Teleprompter` (opens `webapps/teleprompter.html` via `launch_teleprompter.sh`)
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

## Prompter in Control Center

Run `linuxutilities prompter`. Paste a script, then click a marker to select a paragraph and jump to its position. Shift-click a second marker to extend the selection. Drag a marker to move the selection. Enable **Move sections** to move paragraphs together between blank lines.

Use **+ Paragraph** or **+ Section** to insert a break. **Delete** removes the selected text and **Undo** restores the previous edit. The blue marker follows the reader.

![Prompter with two selected paragraphs](../control-center/screenshots/prompter.png)

## Browser teleprompter (ATEM friendly)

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
- `webapps/assets/js/presenter-canvas/state.js`: constants, state creation, artboard/state helpers
- `webapps/assets/js/presenter-canvas/selection.js`: selection + marquee behavior
- `webapps/assets/js/presenter-canvas/handles.js`: point/corner handle editing
- `webapps/assets/js/presenter-canvas/pathfinder.js`: pathfinder operations
- `webapps/assets/js/presenter-canvas/history.js`: undo/redo history stack
- `webapps/assets/js/presenter-canvas/render.js`: frame rendering
- `webapps/assets/js/presenter-canvas/main.js`: wiring and app orchestration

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

![Presenter Canvas UI](../../assets/images/presenter-canvas-wacom-workflow.png)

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
