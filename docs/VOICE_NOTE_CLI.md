# Voice note CLI

Use `scripts/voice_note.py` for a short, local voice-to-text note. It records
16 kHz mono WAV through PipeWire, transcribes with CKE Whisper Base, and saves
the WAV, transcript, and Whisper report under `~/VoiceNotes/`. It does not
start an agent or send the recording to a server.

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
