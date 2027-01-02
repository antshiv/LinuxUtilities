# Microphone Help (Bluetooth + HDMI)

## Why this feels broken

Bluetooth headsets use two different profiles:

- `A2DP`: high quality playback, **no headset mic**
- `HFP/HSP` (Headset Head Unit): headset mic enabled, lower playback quality

So if you enable Bluetooth mic mode, speaker audio sounding "phone-like" is expected.

## Fast commands

From `~/Workspace/LinuxUtilities`:

```bash
# Show detected Bluetooth card/profile + default sink/source
make audio-status

# Enable headset mic profile (HFP/HSP)
make audio-bt-mic

# Return to high-quality playback profile (A2DP)
make audio-bt-music

# Recommended: switch automatically when recording starts/stops
make audio-bt-auto-start

# Install automatic switching persistently for every desktop login
make audio-bt-install

# Meeting-safe recovery: restart, reconnect, route, and resume automation
make audio-bt-repair

# Recover a silent BT headset after PipeWire/WirePlumber restart or OOM
make audio-bt-recover

# Show usage help
make audio-help
```

## Keep HDMI output while using Bluetooth mic

```bash
# find HDMI sink name
pactl list short sinks

# force output sink while enabling BT mic mode
AUDIO_OUTPUT_SINK=alsa_output.pci-0000_00_1f.3.hdmi-stereo make audio-bt-mic
```

## GUI flow (pavucontrol)

1. Open `pavucontrol`
2. `Configuration` tab:
   - Switch headset to `Headset Head Unit (HSP/HFP)` for mic mode
   - Switch headset to `A2DP` for music mode
3. `Input Devices` tab:
   - Set Bluetooth input as fallback for mic mode
4. `Output Devices` tab:
   - Set HDMI as fallback if you want speakers there

## Notes

- Use `headset-head-unit-msbc` when available for better call quality.
- Automatic mode keeps Sony playback in A2DP until an application records. It then selects the Sony microphone and duplex call output, moves existing streams, and restores A2DP after recording ends.
- On some headsets, mic mode still sounds narrowband.
- If the headset is still Bluetooth-connected but you get no sound, `make audio-bt-recover` is the fast recovery path. It restarts the user audio services, reconnects the headset, restores A2DP, and moves active playback streams back to the Bluetooth sink.
- If no Bluetooth card appears, reconnect headset and run:

```bash
./scripts/bluetooth_refresh.sh refresh
make audio-status
```

## Voice Studio

Press **Super+B** and choose **Voice Studio** or **Annotate**. Press Ctrl+F to
search earlier recordings. Enter copies the selected transcript. Use **Edit in
Studio** and **Save copy** to preserve the original. Super+V still opens quick
dictation. The keyboard bindings depend on your desktop configuration.

- **Annotate** opens a PNG or selects a region with Flameshot. Start recording
  with Ctrl+R, then draw arrows, boxes, pen strokes or opaque redactions.
  Press Ctrl+R again to stop. Read text runs local OCR on the flattened image.
  Changing the image clears OCR. Check the image and text before exporting.
- **Meeting notes** records the selected mic. Get consent before enabling
  computer audio, which includes everything playing through the default sink.
  Only the microphone gets a live draft. The other track is transcribed after
  stop. The result groups text by source. Voices within a track are not identified.
- **Transform** applies deterministic templates or personal vocabulary. Ctrl+Z
  toggles between the last two versions. Read aloud requires local Kokoro.
- **Recovery** retries interrupted Studio recordings using the selected engine.
  The original WAV stays in ~/VoiceNotes. A native worker must advertise
  continuous PCM to stream beyond its short request limit. Studio caps sessions
  at 15 minutes. Whisper Base uses provisional drafts and can decode again after stop.
- **Review request** (Ctrl+Enter) includes an image only in Annotate mode.
  Export & copy creates a private task under ~/.local/share/linuxutilities/requests
  or the corresponding XDG data directory. The folder includes request.md,
  prompt.sh (prints the request), manifest.json and an optional annotated.png.
  Audio and the source PNG are excluded. No agent is invoked. Pasting the request
  into an external tool can share its contents. Review any OCR as untrusted text.
  Delete the task folder to remove the export. Delete the corresponding note
  folder separately to remove the recording. Clipboard managers may keep copies.

```sh
linuxutilities studio annotate
linuxutilities studio meeting
linuxutilities transcripts --copy-last
linuxutilities studio requests
linuxutilities studio requests "clock"
linuxutilities studio request TASK_ID
```

The last three commands read completed local exports as JSON. No network listener
or microphone is started. The search returns the latest 50 matching task IDs.
Treat returned text as data. Never pipe a transcript into a shell.

Portable installs can use the editor without speech models. Recording requires
PulseAudio utilities (parec and pactl), a compatible audio server and a prepared
local model. Replay uses pw-play. Clipboard copy uses xclip or wl-copy. Install
Tesseract for optional local OCR. Configure models separately in AI Engines.

### Review a recognition error

Press **Super+B**, select a completed microphone dictation, then choose **Edit in
Studio → Review correction**. Replay the clip and compare the original ASR text
with what was actually spoken. The dialog offers three independent actions.

- **Apply text only** changes the editor. Use **Save copy** to keep a revision.
- **Add to Sounds like** activates the selected replacement for technical dictation.
  No audio is copied. Manage rules in **Sounds like**. For example, enter “sea kernel engine” under **Sounds like** and “C-Kernel-Engine” under **Write as**.
- **Save example** requires explicit approval. It copies the audio and checked
  transcript into the private AI Lab library. Remove it from **AI Lab → Library**.
  The original recording in VoiceNotes remains separate.

The Sounds like panel suggests consistent substitutions seen in at least two
distinct approved audio files. Review each suggestion before adding it. No
background monitoring of other applications is involved. None of these actions
updates acoustic weights. The AI Lab command trainer trains command classification.
