#!/usr/bin/env python3
"""Record one voice note, transcribe with CKE Whisper, and save both locally."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from datetime import datetime

from voice_agent import DEFAULT_CKE, DEFAULT_MODEL, VoiceError, record_audio, sony_audio_status, transcribe

SEND_SCRIPT = Path(__file__).with_name("test_terminator_send.sh")


def sony_source() -> str | None:
    return sony_audio_status()[1]


def safe_name(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", value):
        raise ValueError("--name must use letters, numbers, hyphens, or underscores")
    return value


def send_to_window(transcript: str, window: str, submit: bool) -> None:
    if not re.fullmatch(r"0x[0-9a-fA-F]+", window):
        raise ValueError("--window must be a hexadecimal ID from --list-windows")
    message = " ".join(transcript.split())
    if not message:
        raise ValueError("Transcript is empty")
    print(f"\nTarget window: {window}")
    print(f"Message: {message}")
    action = "type and press Enter" if submit else "type a draft without Enter"
    if input(f"Type SEND to {action}: ").strip() != "SEND":
        print("Not sent. The transcript remains saved.")
        return
    command = ["bash", str(SEND_SCRIPT), "--window", window, "--text", message]
    if submit:
        command.append("--submit")
    subprocess.run(command, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", help="Short name for this note (default: timestamp)")
    parser.add_argument("--out-dir", type=Path, default=Path.home() / "VoiceNotes")
    parser.add_argument("--mic-target", help="PipeWire source ID/name; overrides Sony auto-detection")
    parser.add_argument("--allow-default-mic", action="store_true", help="Use the system default microphone if Sony is absent")
    parser.add_argument("--audio-file", type=Path, help="Transcribe an existing WAV instead of recording")
    parser.add_argument("--send-file", type=Path, help="Send an existing transcript; skip recording and Whisper")
    parser.add_argument("--list-windows", action="store_true", help="List Terminator window IDs and exit")
    parser.add_argument("--window", help="Optionally type the transcript into this Terminator window")
    parser.add_argument("--submit", action="store_true", help="Press Enter after typing into --window")
    parser.add_argument("--max-seconds", type=int, default=180)
    parser.add_argument("--cke", type=Path, default=DEFAULT_CKE)
    parser.add_argument("--run-dir", type=Path, default=Path.home() / ".cache/ck-engine-v8/models/whisper-base-local")
    args = parser.parse_args()

    if args.list_windows:
        return subprocess.run(["bash", str(SEND_SCRIPT), "--list"], check=False).returncode
    if args.submit and not args.window:
        parser.error("--submit requires --window")
    if args.send_file and args.audio_file:
        parser.error("--send-file and --audio-file cannot be combined")
    if args.send_file and not args.window:
        parser.error("--send-file requires --window")
    if args.max_seconds < 1 or args.max_seconds > 1800:
        parser.error("--max-seconds must be between 1 and 1800")
    if args.audio_file and not args.audio_file.is_file():
        parser.error("--audio-file must point to an existing WAV")
    if args.send_file and not args.send_file.is_file():
        parser.error("--send-file must point to an existing transcript")
    if not args.audio_file and not args.send_file and not sys.stdin.isatty():
        parser.error("recording needs an interactive terminal; use --audio-file for a saved WAV")

    try:
        if args.send_file:
            send_to_window(args.send_file.read_text(encoding="utf-8"), args.window, args.submit)
            return 0
        mic = args.mic_target
        if not args.audio_file:
            input("Press Enter to start recording. ")
        stem = safe_name(args.name) if args.name else datetime.now().strftime("%Y%m%d_%H%M%S")
        os.umask(0o077)
        note_dir = args.out_dir.expanduser().resolve() / f"{stem}_{os.getpid()}"
        note_dir.mkdir(parents=True, mode=0o700, exist_ok=False)
        audio = note_dir / "recording.wav"
        report = note_dir / "whisper.json"
        transcript_path = note_dir / "transcript.txt"

        if args.audio_file:
            shutil.copyfile(args.audio_file, audio)
        else:
            record_audio(audio, mic, max_seconds=args.max_seconds,
                         require_sony=not args.allow_default_mic)
        print(f"Saved audio: {audio}", flush=True)
        print("Transcribing with CKE Whisper. No agent is contacted.", flush=True)
        transcript = transcribe(audio, report, args.cke, DEFAULT_MODEL, args.run_dir)
        transcript_path.write_text(transcript + "\n", encoding="utf-8")
        print(f"\nTranscript:\n{transcript}\n", flush=True)
        print(f"Saved transcript: {transcript_path}")
        print(f"Whisper report:   {report}")
        if args.window:
            send_to_window(transcript, args.window, args.submit)
        return 0
    except (VoiceError, OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"Voice note failed: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nRecording cancelled.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
