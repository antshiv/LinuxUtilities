# Voice note CLI

For the desktop waveform, keyboard controls and package setup, see [Antshiv Voice](voice-overlay/README.md).

Use `scripts/voice_note.py` for a local voice-to-text note. It records
16 kHz mono WAV through PipeWire, transcribes with CKE Whisper Base, and saves
the WAV, transcript, and Whisper report under `~/VoiceNotes/`. Enter keeps audio local. Only M, C and P send audio to Ryzen over SSH.

From `~/Workspace/LinuxUtilities`:

```bash
python3 scripts/voice_note.py
```

Connect the Sony headset; leave it in normal music mode. The recorder switches
to the microphone profile when capture starts and restores music mode when it
ends. Press Enter to start, speak, then press Enter to stop. Saying "stop"
does not yet end a recording; that needs live speech recognition. If Sony is
unavailable, the command stops rather than silently using the laptop mic.
Use `--allow-default-mic` to choose the current PipeWire default microphone
instead, or `--mic-target ID` for a specific source.

Keyboard capture runs until you press Enter. For a timed take, add
`--max-seconds 120` to display a two-minute countdown and stop automatically.
For batch recordings longer than 30 seconds, CKE uses Whisper's timestamps to choose
where to resume listening after each decoded passage. For a long blog draft,
choose N at the Super+V prompt to save the transcript locally and avoid the
terminal pane’s message-size limit. The original audio stays in `recording.wav`
beside the transcript if you need to check a passage.

## Live terminal dictation

With the overlay enabled, **Super+V** starts each local agent request with **TTS OFF**.
Press **F3** while recording or in Tab review to toggle readback for that request.
With TTS off, the agent receives no summary instructions and no playback starts.
**Super+Shift+V** still requests a spoken update directly. Shell paste and text
insertion never request readback.

In the classic terminal pane (F2), the TTS question defaults to no before delivery.
Use ↑ and ↓ or Tab to highlight a
model, then Enter to record. Enter on its own still starts local Whisper.
Type / to search by model or location. Try /nano, /para, /2b, /local
or /ryzen. Backspace edits the search. Esc clears the search, then Esc
again cancels. You can still press a shortcut letter followed by Enter.
The highlighted row shows where audio goes. Browsing never starts the mic
or connects to Ryzen. The plain menu remains available on basic terminals. The pane starts
a local CKE Whisper Base encoder and decoder once per note. Draft lines show
the newest words and can change as more audio arrives. Segment lines mark a
pause where the recognizer committed a chunk. Enter stops recording and
finishes the last phrase. Review the full text before submitting it. No draft
is sent to the target pane. Spoken replies still use the existing summary
and TTS workflow.

### Optional Ryzen transcription

At the prompt type **M** for Cohere Transcribe 2 Nano, **C** for Cohere
Transcribe 2 (2B), or **P** for Parakeet, then Enter. Only these choices
send microphone audio to the SSH host ryzen. The choice resets on every
note. Windows are sent as you speak, including before cancellation. The
remote runner uses a private temporary directory in /dev/shm and cleans it
up on normal exit. The original WAV and final report remain on the laptop.
If the worker fails the pane announces a full local Whisper retry.

M and P try drafts every two seconds of new speech. C and local Whisper
normally start after four seconds and refresh after five more seconds or
a pause. Each inference must finish before the next starts. In whisper.json
check model and each segment's encoder.seconds for Ryzen round-trip times.

Ryzen uses the verified engine revision in ~/.local/share/voice-cke,
the extracted Ubuntu libsleef3 package there, the existing CKE venv,
and generated runtimes under /data/cke. See scripts/voice_ryzen.py for
the exact installation paths. Original Cohere Transcribe is separate
from Transcribe 2 and is not in this menu.

### Updating the voice engine

Run `bash scripts/voice_build_cke.sh` from LinuxUtilities on this laptop.
It fetches main on the laptop and Ryzen, builds matching CKE libraries
outside both working checkouts, and tests all four live paths plus Whisper
batch with the fixed Zaya sample. A failed check leaves the current link
untouched. The existing model weights and generated C sources are reused.
Parakeet retains its generated libmodel.so with a rebuilt runner and engine.
The menu shows the active engine revision. Opening Super+V never runs
a network update. Set NO_COLOR to disable styling.

This setup requires the prepared model paths in the build script,
Ryzen's oneDNN and SLEEF installations, the CKE virtual environments
and ~/.local/share/voice-cke/zaya-sample.wav on this laptop.
Each note's asr.json records the engine revision, requested and actual
model, fallback and time from stop to transcript. No transcript is sent
to the test harness. Compare the same fixture across revisions using
the preview and final timings in ~/.local/share/voice-cke/current/verified.json.

### Local options

Type **B** at the initial prompt for the original whole-file transcription.
**N** keeps the long narration path with timestamp seeking. To try the live
mode without a destination, run `python3 scripts/voice_note.py --live`.
Use `--no-live` or set `VOICE_LIVE=0` in the launcher environment to turn
off live pane transcription. Existing WAV inputs always use the batch runner.

The default is local repeated decoding of growing PCM windows. Expect several
seconds between drafts. The worker looks for quiet boundaries after 12
seconds and never queues a backlog of partial hypotheses. It preserves
the entire recording. Independent windows can change wording near pauses.
If the worker fails, cannot find a safe cut by 28 seconds, or cannot finish
within 18 seconds after stop, the original Whisper command processes the
saved WAV. Live reports in `whisper.json` use `linuxutilities.cke.live.v1`
and include sample ranges and the CKE reports for every completed segment.
Live mode needs the CKE v8 persistent worker interface and the existing
prepared Whisper Base cache.

## Sending a transcript

To send the transcription to a Terminator agent after reviewing it:

```bash
python3 scripts/voice_note.py --list-windows
python3 scripts/voice_note.py --send-file ~/VoiceNotes/NAME/transcript.txt --window 0xWINDOW
```

The second command asks for `SEND`, then types a draft into the last-focused
pane without Enter. Add `--submit` only when you want the script to press
Enter too. The target is a window, not a guaranteed shell or agent pane;
check the last-focused pane before confirming. To record and optionally send
in one command, add `--window 0xWINDOW` (and optionally `--submit`) to the
recording command. In all cases the audio and transcript are saved first.

For an existing recording:

```bash
python3 scripts/voice_note.py --audio-file /path/to/recording.wav
```

Each note has its own private directory. The transcript is plain UTF-8 text,
so any agent can read that file when you give it the path.

### Super+V delivery on X11

Stop recording, wait for the review prompt, then press Enter once to submit, type DRAFT to paste without Return, or CANCEL to keep the file. Keys queued before review are discarded. The recorder waits briefly for rapid confirmations to settle.

The sender targets the original Terminator UUID and X window, checks the selected agent or SSH session, then offers one UTF-8 transfer via the temporary PRIMARY selection and Shift+Insert. This replaces the middle-click selection. The regular Ctrl+C clipboard is left alone. Requires GTK 3 with PyGObject and XRes. Keep Terminator broadcasting off and Shift+Insert mapped to primary paste. The existing single-line 4096-byte limit remains.

A selection request indicates that the terminal fetched data. It does not prove the application processed it. If focus changes or the transfer times out, inspect the target before retrying. No automatic second paste occurs. The recording and transcript remain available.

### Cross-application design proposal

1. Capture the focused window and editable accessibility element on Super+V. Preserve UUID and agent/session verification for Terminator. For Firefox bind to the active document and focused field. Avoid password inputs.
2. Present a floating panel with destination, microphone level, transcript, cancel and paste draft. Keep microphone recording and CKE transcription independent of the destination.
3. Restore and verify the same target. Default to draft in new applications. Require explicit send for chat, never submit arbitrary forms. Offer copy if identity is ambiguous, the tab navigated or a field disappeared.
4. Exercise tab changes, rapid key repeats, lost focus, clipboard contention, Unicode, closed windows and recovery in isolated X11 fixtures before enabling each adapter.
