# Accessible agent CLI foundation

These commands are the tested CLI layer, not a complete eyes-free desktop app.
Run them from the LinuxUtilities repository. CKE supplies Whisper transcription;
the first interactive agent loop uses system speech for replies. The pinned CKE
Kokoro adapter can synthesize short lexicon-supported text, but the current
technical agent summary does not pass its vocabulary check. Qwen TTS is not
connected to LinuxUtilities yet.

## Speak to a read-only Codex session

```bash
python3 scripts/voice_agent.py --repo ~/Workspace/C-Kernel-Engine
```

Press Enter to record and stop. Listen to and confirm the transcript before it
is sent. The script starts or continues its own Codex session; it does not
control an existing Terminator agent. Use `--typed` to test without a mic,
`--text 'question' --once` for one typed turn, or `--gamepad-probe` before
selecting a push-to-talk button. Agent work is read-only. Its final answer is
shortened for speech and printed in full in the terminal; that spoken summary
is not an exact reading of code, paths, or long logs.

## Hear a named summary file

Ask the agent to write its update to `server_summary.txt` using a temporary
file and atomic rename. Include its name, repository/revision, completed
checks, pending work, and the time. The file is an agent report, not proof of
tests passing.

```bash
python3 scripts/read_server_summary.py --host p3 --system-voice
python3 scripts/speak_server_summary_cke.py --host p3 --dry-run
python3 scripts/speak_server_summary_cke.py --host p3
```

Both readers reject files older than two hours by default. Use
`--max-age-minutes 0` only when intentionally reading an archive. The CKE
dry-run fails on unsupported words or characters instead of silently changing
the agent's claims. Do not use an old WAV as evidence of the latest update.

## Use an existing terminal deliberately

```bash
python3 scripts/voice_note.py --list-windows
python3 scripts/voice_note.py
bash scripts/test_terminator_send.sh --list
```

`voice_note.py` saves a private recording and CKE Whisper transcript. Its
optional `--window 0xID` types a confirmed draft into a Terminator window;
`--submit` also presses Enter. Window IDs are snapshots, and Terminator's
last-focused pane may be a shell rather than the intended agent. Verify the
target before submitting. `voice_pane_bridge.py listen` is safer for testing
exact pane delivery but only displays text: an acknowledgment does not mean
an agent accepted a task. `voice_agent_request.py` sends typed requests to a
new or saved Codex conversation, not a live TUI.

## Evidence and open gates

Run `python3 -m unittest discover -s tests -p 'voice_*test.py'` and the matching
`'*summary*test.py'` suite. The tests cover request confirmation, isolation,
failure handling, freshness, bounded speech, and audio-file replacement.
A live one-chunk Kokoro probe produced a 24 kHz mono WAV; intelligibility was
not judged by listening. Before calling this daily accessibility, test ten
headset turns, disconnected devices, speech interruption and replay, stale
updates, and recovery after an agent timeout. Named live-agent routing,
persistent answer replay, arbitrary-text CKE speech, and Qwen integration
remain open.
