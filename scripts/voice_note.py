#!/usr/bin/env python3
"""Record one voice note, transcribe with CKE Whisper, and save both locally."""

from __future__ import annotations

import argparse
import dbus
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import wave
from datetime import datetime

from voice_agent import DEFAULT_CKE, DEFAULT_MODEL, DEFAULT_RUN_DIR, VoiceError, record_audio, sony_audio_status, transcribe
from agent_reply_ledger import new_request, register_request, summary_instruction, update_request
from voice_send_pane import DeliveryError, resolve_pane_id, resolve_target, send_to_pane
from voice_terminator_targets import discover_terminals, foreground_ssh_panes, local_agent_panes, local_agent_workspace, terminal_rows

SEND_SCRIPT = Path(__file__).with_name("test_terminator_send.sh")


def sony_source() -> str | None:
    return sony_audio_status()[1]


def safe_name(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", value):
        raise ValueError("--name must use letters, numbers, hyphens, or underscores")
    return value


def confirm_delivery(legacy_submit: bool) -> bool | None:
    if legacy_submit:
        prompt = "Press Enter or type SEND to submit, or CANCEL to stop: "
    else:
        prompt = "Press Enter to submit, type SEND for a draft without Enter, or CANCEL: "
    answer = input(prompt).strip()
    if answer == "":
        return True
    if answer == "SEND":
        return legacy_submit
    return None


def send_to_window(transcript: str, window: str, submit: bool) -> None:
    if not re.fullmatch(r"0x[0-9a-fA-F]+", window):
        raise ValueError("--window must be a hexadecimal ID from --list-windows")
    message = " ".join(transcript.split())
    if not message:
        raise ValueError("Transcript is empty")
    print(f"\nTarget window: {window}")
    print(f"Message: {message}")
    confirmed_submit = confirm_delivery(submit)
    if confirmed_submit is None:
        print("Not sent. The transcript remains saved.")
        return
    command = ["bash", str(SEND_SCRIPT), "--window", window, "--text", message]
    if confirmed_submit:
        command.append("--submit")
    subprocess.run(command, check=True)


def send_to_shell(transcript: str, window: int | None, shell: int | None, submit: bool,
                  summary_return: bool = False, pane_id: str | None = None, read_reply: bool = False,
                  *, review=None, verify_agent=None, keep_latest=False, ssh_session=None) -> None:
    message = transcript.rstrip("\r\n")
    if not message or any(char in message for char in "\r\n\x00"):
        raise DeliveryError("Pane message must be a single line; edit the saved transcript first")
    target = resolve_pane_id(pane_id) if pane_id else resolve_target(window, shell)
    if ssh_session is not None:
        if read_reply or summary_return:
            raise DeliveryError("Spoken reply files currently require a local agent workspace.")
        if any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in message):
            raise DeliveryError("The SSH transcript contains terminal control characters.")
        def verify_ssh():
            if foreground_ssh_panes().get(target[1]) != ssh_session:
                raise DeliveryError("The selected SSH session changed or ended. Open dictation again.")
        verify_ssh()
        verify_agent = verify_ssh
    record = None
    if summary_return or read_reply:
        workspace = local_agent_workspace(target[1], foreground=True)
        if workspace is None:
            raise DeliveryError("Summary return path requires one verified local agent workspace")
        if verify_agent is None:
            def verify_agent():
                if local_agent_workspace(target[1], foreground=True) != workspace:
                    raise DeliveryError("The foreground agent changed. Your transcript remains saved.")
        record = new_request(target, workspace)
        if keep_latest:
            record["keep_latest"] = True
        message = f"[User request] {message} [End user request] [Accessibility response instruction] {summary_instruction(record)}"
        if len(message.encode("utf-8")) > 4096:
            raise DeliveryError("Request and summary instruction exceed pane delivery limit")
    print(f"\nTarget: {target[2]}, {target[3]} [{target[1]}]")
    print(f"Your words:\n{transcript.strip()}\n")
    if record:
        print(f"Summary return instruction:\n{summary_instruction(record)}\n")
        print("The pane receives marked sections on one line to prevent accidental submission.")
    if review:
        confirmed_submit = review(target, transcript)
    elif ssh_session is not None:
        print("SSH destination. Check the remote prompt before submitting.")
        choice = input("Press Enter to place a draft, type SEND to submit, or CANCEL: ").strip()
        confirmed_submit = {"": False, "SEND": True}.get(choice)
    else:
        confirmed_submit = confirm_delivery(submit)
    if confirmed_submit is None:
        print("Not sent. The transcript remains saved.")
        return
    if record:
        register_request(record)
    try:
        checks = {"verify_agent": verify_agent} if verify_agent else {}
        print(send_to_pane(target, message, submit=confirmed_submit, **checks))
    except Exception:
        if record:
            update_request(record["id"], delivery="unknown_inspect_target_before_retry")
        raise
    if record:
        update_request(record["id"], delivery="enter_sent" if confirmed_submit else "draft_typed")
        print(f"Summary request ID: {record['id']}")
        print(f"Expected summary: {record['summary_path']}")
        if not confirmed_submit:
            print("Draft only: press Enter in the agent pane after reviewing it.")
        if read_reply:
            print(f"Replay this reply with agent_summary_inbox.py --id {record['id']} --play", flush=True)
            if confirmed_submit:
                print("Waiting up to one hour for this agent’s summary. Ctrl+C stops listening.", flush=True)
                command = [sys.executable, str(Path(__file__).with_name("agent_summary_inbox.py")),
                           "--id", record["id"], "--wait", "3600", "--play"]
                if keep_latest:
                    command.append("--buffered")
                try:
                    subprocess.run(command, check=True)
                except (OSError, subprocess.CalledProcessError, KeyboardInterrupt) as exc:
                    raise VoiceError(f"Already submitted {record['id']}. Readback stopped. "
                                     "Use the inbox to retry playback.") from exc


def narration_coverage(audio: Path, report: Path) -> str:
    """Account for source audio independently of the number of decoded words."""
    try:
        with wave.open(str(audio), "rb") as wav:
            frames, rate = wav.getnframes(), wav.getframerate()
        data = json.loads(report.read_text(encoding="utf-8"))
        if data["status"] != "ok":
            raise VoiceError("Whisper did not report a successful run.")
        end = 0
        capped = []
        segments = data["segments"]
        for index, segment in enumerate(segments, start=1):
            start = segment["source_frame_start"]
            stop = segment["source_frame_consumed_end"]
            if start != end or stop <= start:
                raise VoiceError(f"Whisper coverage is discontinuous at window {index}.")
            end = stop
            if segment["decoder"]["stop"] == "max_tokens":
                capped.append(str(index))
        if not segments or end != frames:
            raise VoiceError(f"Whisper accounted for {end} of {frames} source frames.")
    except (EOFError, wave.Error, KeyError, TypeError, ValueError) as exc:
        raise VoiceError("Could not verify narration coverage against the WAV and Whisper report.") from exc
    result = f"Covered {frames / rate:.1f} seconds across {len(segments)} Whisper windows."
    if capped:
        result += " Review token-limited windows " + ", ".join(capped) + "."
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", help="Short name for this note (default: timestamp)")
    parser.add_argument("--out-dir", type=Path, default=Path.home() / "VoiceNotes")
    parser.add_argument("--mic-target", help="PipeWire source ID/name; overrides Sony auto-detection")
    parser.add_argument("--allow-default-mic", action="store_true", help="Use the system default microphone if Sony is absent")
    parser.add_argument("--audio-file", type=Path, help="Transcribe an existing WAV instead of recording")
    parser.add_argument("--send-file", type=Path, help="Send an existing transcript; skip recording and Whisper")
    parser.add_argument("--list-windows", action="store_true", help="List Terminator window IDs and exit")
    parser.add_argument("--list-panes", action="store_true", help="List discovered Terminator window/shell labels and exit")
    parser.add_argument("--window", help="Optionally type the transcript into this Terminator window")
    parser.add_argument("--pane-window", type=int, help="Discovered Terminator window number")
    parser.add_argument("--pane-shell", type=int, help="Shell number in --pane-window")
    parser.add_argument("--ssh-session", help=argparse.SUPPRESS)
    parser.add_argument("--pane-id", help="Stable Terminator pane UUID from --list-panes")
    parser.add_argument("--read-reply", action="store_true", help="Request a summary and read it aloud with CKE Kokoro after submission")
    parser.add_argument("--summary-return", action="store_true",
                        help="Ask the selected local agent for a request-matched summary file")
    parser.add_argument("--submit", action="store_true", help="Legacy behavior: SEND also submits; Enter always submits")
    parser.add_argument("--verbatim", action="store_true", help="Use the original Whisper wording without Git vocabulary corrections")
    parser.add_argument("--narrate", action="store_true", help="Save a long narration locally until you press Enter")
    parser.add_argument("--max-seconds", type=int, help="Microphone recording limit, positive seconds (default: until Enter)")
    parser.add_argument("--cke", type=Path, default=DEFAULT_CKE)
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN_DIR)
    args = parser.parse_args()

    if args.list_windows:
        return subprocess.run(["bash", str(SEND_SCRIPT), "--list"], check=False).returncode
    if args.list_panes:
        try:
            current = os.environ.get("TERMINATOR_UUID")
            agents = local_agent_panes()
            agents.update(dict.fromkeys(foreground_ssh_panes(), "SSH"))
            rows = terminal_rows(discover_terminals())
            if not any(row[1] == current for row in rows):
                print("This command has no current Terminator pane ID. [Codex], [Qwen], and [Copilot] mark local agents.")
            for row in rows:
                markers = []
                if row[1] == current:
                    markers.append("YOU ARE HERE")
                if row[1] in agents:
                    markers.append(agents[row[1]])
                prefix = "".join(f"[{marker}] " for marker in markers)
                print(f"{prefix}{row[2]}, {row[3]} [{row[1]}]")
            return 0
        except (dbus.DBusException, OSError) as exc:
            print(f"Pane discovery failed: {exc}", file=sys.stderr)
            return 1
    if args.window and (args.pane_window or args.pane_shell or args.pane_id):
        parser.error("Use either --window, --pane-id, or --pane-window/--pane-shell")
    if args.pane_id and (args.pane_window is not None or args.pane_shell is not None):
        parser.error("Use either --pane-id or --pane-window/--pane-shell")
    if (args.pane_window is None) != (args.pane_shell is None):
        parser.error("--pane-window and --pane-shell must be used together")
    if args.pane_window is not None and (args.pane_window < 1 or args.pane_shell < 1):
        parser.error("Pane window and shell numbers must be positive")
    if args.submit and not (args.window or args.pane_window or args.pane_id):
        parser.error("--submit requires a target")
    if (args.summary_return or args.read_reply) and not (args.pane_window is not None or args.pane_id):
        parser.error("--summary-return or --read-reply requires --pane-id or --pane-window/--pane-shell")
    if args.ssh_session and (not args.pane_id or args.summary_return or args.read_reply):
        parser.error("--ssh-session requires a pane ID and uses remote text delivery")
    if args.send_file and args.audio_file:
        parser.error("--send-file and --audio-file cannot be combined")
    if args.send_file and not (args.window or args.pane_window or args.pane_id):
        parser.error("--send-file requires a target")
    if args.narrate and args.send_file:
        parser.error("--narrate records or transcribes audio; --send-file sends existing text")
    if args.max_seconds is not None and args.max_seconds < 1:
        parser.error("--max-seconds must be positive")
    if args.audio_file and not args.audio_file.is_file():
        parser.error("--audio-file must point to an existing WAV")
    if args.send_file and not args.send_file.is_file():
        parser.error("--send-file must point to an existing transcript")
    if not args.audio_file and not args.send_file and not sys.stdin.isatty():
        parser.error("recording needs an interactive terminal; use --audio-file for a saved WAV")

    try:
        if args.send_file:
            text = args.send_file.read_text(encoding="utf-8")
            if args.pane_window or args.pane_id:
                send_to_shell(text, args.pane_window, args.pane_shell, args.submit,
                              args.summary_return, args.pane_id, args.read_reply, ssh_session=args.ssh_session)
            else:
                send_to_window(text, args.window, args.submit)
            return 0
        mic = args.mic_target
        if not args.audio_file:
            if args.narrate:
                input("Narration. Press Enter to start recording to a local file. ")
            else:
                mode = input("Press Enter for a voice note, or type N and press Enter for a long local narration: ")
                args.narrate = mode.strip().lower() == "n"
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
        transcript = transcribe(audio, report, args.cke, DEFAULT_MODEL, args.run_dir, verbatim=args.verbatim)
        transcript_path.write_text(transcript + "\n", encoding="utf-8")
        raw = json.loads(report.read_text(encoding="utf-8"))["decoder"]["transcript_text"].strip()
        if raw != transcript:
            raw_path = note_dir / "transcript.raw.txt"
            raw_path.write_text(raw + "\n", encoding="utf-8")
            print(f"Git vocabulary adjusted. Original wording: {raw_path}", flush=True)
        if not args.narrate:
            print(f"\nTranscript:\n{transcript}\n", flush=True)
        print(f"Saved transcript: {transcript_path}")
        print(f"Whisper report:   {report}")
        if args.narrate:
            print(narration_coverage(audio, report), flush=True)
            return 0
        if args.window:
            send_to_window(transcript, args.window, args.submit)
        elif args.pane_window or args.pane_id:
            send_to_shell(transcript, args.pane_window, args.pane_shell, args.submit,
                          args.summary_return, args.pane_id, args.read_reply, ssh_session=args.ssh_session)
        return 0
    except (VoiceError, DeliveryError, dbus.DBusException, OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"Voice note failed: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nVoice note cancelled; any saved recording and transcript remain available.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
