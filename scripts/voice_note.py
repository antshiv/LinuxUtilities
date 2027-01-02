#!/usr/bin/env python3
"""Record one voice note, transcribe with CKE Whisper, and save both locally."""

from __future__ import annotations

import argparse
import dbus
import http.client
import json
import os
from pathlib import Path
import re
import select
import shutil
import termios
import subprocess
import sys
import wave
import time
from datetime import datetime

from voice_agent import local_final
from voice_agent import DEFAULT_CKE, DEFAULT_MODEL, DEFAULT_RUN_DIR, VoiceError, record_audio, sony_audio_status, technical_dictation, transcribe, tone
from voice_live import LiveNote, atomic
from voice_ryzen import MODELS
from voice_picker import pick, choices
import voice_models
from agent_reply_ledger import new_request, register_request, summary_instruction, update_request
from voice_send_pane import MAX_BYTES, DeliveryError, resolve_pane_id, resolve_target, send_to_pane
from voice_terminator_targets import discover_terminals, foreground_ssh_panes, local_agent_panes, local_agent_workspace, terminal_rows

SEND_SCRIPT = Path(__file__).with_name("test_terminator_send.sh")


def choose_voice(allow_remote, revision=""):
    picked = pick(allow_remote, revision)
    if picked is not None:
        return picked
    width = min(54, shutil.get_terminal_size().columns - 1)
    print("\n" + tone("  CKE  ◖)))  VOICE", "1;36") + tone("    Super + V", "2"))
    print(tone("─" * width, "2"))
    rows = choices(allow_remote)
    print(tone("  LOCAL", "1;32"))
    for key, label, purpose in rows:
        if key not in MODELS:
            print("  " + tone((key.upper() or "Enter").ljust(8), "1;32") + label + " · " + purpose)
    if allow_remote:
        print(tone("\n  RYZEN", "1;35") + "   Sends live audio over SSH")
        for key, name in MODELS.items():
            print("  " + tone(key.upper(), "1;35") + "       " + name)
    print(tone("─" * width, "2"))
    while True:
        mode = input("  Choose + Enter  › ").strip().lower()
        if any(row[0] == mode for row in rows):
            return mode
        print(tone("  Choose a listed key or Ctrl+C to cancel.", "33"))


def sony_source() -> str | None:
    return sony_audio_status()[1]


def safe_name(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", value):
        raise ValueError("--name must use letters, numbers, hyphens, or underscores")
    return value


def discard_queued_keys(*, settle=False):
    """Keep the recorder's stop key and auto-repeat out of subsequent prompts."""
    if not sys.stdin.isatty():
        return
    try:
        fd = sys.stdin.fileno()
    except (AttributeError, OSError):
        return
    if not os.isatty(fd):
        return
    termios.tcflush(fd, termios.TCIFLUSH)
    if settle:
        # Leave focus in the recorder until rapid key presses quiet down.
        deadline = time.monotonic() + 1
        while select.select([fd], [], [], .16)[0]:
            termios.tcflush(fd, termios.TCIFLUSH)
            if time.monotonic() >= deadline:
                raise DeliveryError("Repeated input. Release Enter and review the saved transcript.")


def confirm_delivery(send_submits: bool) -> bool | None:
    if send_submits:
        prompt = "Press Enter or type SEND to submit, DRAFT to type only, or CANCEL: "
    else:
        prompt = "Press Enter to submit, type DRAFT for a draft without Enter, or CANCEL: "
    discard_queued_keys()
    answer = input(prompt).strip()
    if answer in ("", "SEND", "DRAFT"):
        discard_queued_keys(settle=True)
    if answer == "":
        return True
    if answer == "DRAFT":
        return False
    if answer == "SEND":
        return send_submits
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


def offer_copy(transcript):
    """Never retry typing automatically after an ambiguous delivery."""
    if not sys.stdin.isatty():
        return
    try:
        discard_queued_keys()
        print("Delivery uncertain. Inspect the target for partial text first.")
        if input("Type COPY to copy your words without sending, or Enter to keep the file: ").strip().upper() == "COPY":
            subprocess.run(["xclip", "-selection", "clipboard", "-in"], input=transcript.rstrip("\r\n"),
                           text=True, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            print("Copied. Paste with Ctrl+Shift+V in the intended pane.")
    except (EOFError, OSError, subprocess.SubprocessError) as error:
        print(f"Clipboard unavailable ({error}). The transcript is still saved.")


def send_to_shell(transcript: str, window: int | None, shell: int | None, submit: bool,
                  summary_return: bool = False, pane_id: str | None = None, read_reply: bool = False,
                  *, review=None, verify_agent=None, ask_tts=False, keep_latest=False, ssh_session=None, transcript_path=None) -> None:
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
    if summary_return or read_reply or ask_tts:
        workspace = local_agent_workspace(target[1], foreground=True)
        if workspace is None:
            raise DeliveryError("Voice delivery requires one verified local agent workspace")
        if verify_agent is None:
            def verify_agent():
                if local_agent_workspace(target[1], foreground=True) != workspace:
                    raise DeliveryError("The foreground agent changed. Your transcript remains saved.")
        if ask_tts:
            discard_queued_keys()
            read_reply = input("Speak the agent reply summary? TTS [y/N] ").strip().lower() in ("y", "yes")
    if summary_return or read_reply:
        record = new_request(target, workspace)
        if keep_latest:
            record["keep_latest"] = True
        suffix = f" [End user request] [Accessibility response instruction] {summary_instruction(record)}"
        message = "[User request] " + message + suffix
    else:
        suffix = ""
    if len(message.encode("utf-8")) > MAX_BYTES and transcript_path is not None and verify_agent and not ssh_session and (record or ask_tts or submit):
        source = Path(transcript_path).resolve(strict=True)
        if source.read_text(encoding="utf-8").rstrip("\r\n") != transcript.rstrip("\r\n"):
            raise DeliveryError("The saved transcript changed. Review it before sending.")
        message = ("[User request] Read my complete dictated request from the local UTF-8 file "
                   + json.dumps(str(source)) + " and respond to it." + suffix)
        print(f"Long dictation. The local agent will receive the saved transcript path: {source}")
    if len(message.encode("utf-8")) > MAX_BYTES:
        print(f"Transcript is too long to type into {target[2]}, {target[3]} in one line.")
        if review is not None:
            raise DeliveryError("The message exceeds the pane limit. Use the keyboard recorder to copy a long transcript.")
        if input("Type COPY to put your words on the clipboard for manual paste, or Enter to cancel: ").strip().upper() == "COPY":
            subprocess.run(["xclip", "-selection", "clipboard", "-in"], input=transcript.rstrip("\r\n"),
                           text=True, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            print("Transcript copied. Focus the intended prompt and press Ctrl+Shift+V to paste.")
        else:
            print("Cancelled. No text sent.")
        return
    print(f"\nTarget: {target[2]}, {target[3]} [{target[1]}]")
    print(tone("Your words:", "1;32") + f"\n{transcript.strip()}\n")
    if record:
        print(f"Summary return instruction:\n{summary_instruction(record)}\n")
        print("The pane receives marked sections on one line to prevent accidental submission.")
    if review:
        confirmed_submit = review(target, transcript)
    else:
        if ssh_session is not None:
            print("SSH destination. Check the remote prompt before submitting.")
            discard_queued_keys()
            choice = input("Enter for a draft, SEND to submit, or CANCEL: ").strip()
            confirmed_submit = {"": False, "DRAFT": False, "SEND": True}.get(choice)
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
    parser.add_argument("--ask-tts", action="store_true", help="Offer spoken summaries for local agent dictation")
    parser.add_argument("--read-reply", action="store_true", help="Request a summary and read it aloud with CKE Kokoro after submission")
    parser.add_argument("--summary-return", action="store_true",
                        help="Ask the selected local agent for a request-matched summary file")
    parser.add_argument("--submit", action="store_true", help="Legacy behavior: SEND also submits; Enter always submits")
    parser.add_argument("--live", action=argparse.BooleanOptionalAction,
                        help="Show provisional local Whisper results during a terminal note")
    parser.add_argument("--verbatim", action="store_true", help="Use the original Whisper wording without technical vocabulary corrections")
    parser.add_argument("--narrate", action="store_true", help="Save a long narration locally until you press Enter")
    parser.add_argument("--max-seconds", type=int, help="Microphone recording limit, positive seconds (default: until Enter)")
    parser.add_argument("--cke", type=Path, default=DEFAULT_CKE)
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN_DIR)
    parser.add_argument("--local-model", choices=voice_models.NAMES)
    parser.add_argument("--copy-note", action="store_true")
    parser.add_argument("--server-model")
    parser.add_argument("--server-port", type=int, help="Use CKE on a local port or SSH forward")
    parser.add_argument("--native-asr", help="Active local native worker for a short WAV or overlay note")
    parser.add_argument("--overlay-model", choices=["", "b", *MODELS, *voice_models.KEYS], default="", help=argparse.SUPPRESS)
    parser.add_argument("--overlay-record", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    allow_native_live = args.live is not False
    if args.overlay_model and not args.overlay_record:
        parser.error("--overlay-model requires --overlay-record")
    if args.overlay_record:
        if any((args.window, args.pane_id, args.pane_window, args.send_file, args.audio_file,
                args.server_port, args.local_model, args.narrate)):
            parser.error("The overlay recorder cannot send to a pane")
        args.local_model = voice_models.KEYS.get(args.overlay_model)
        args.live = args.overlay_model != "b"
    if args.native_asr is not None:
        if (not args.native_asr or not (args.overlay_record or args.audio_file) or args.overlay_model
                or args.server_port or args.send_file or args.narrate or args.local_model):
            parser.error("--native-asr requires a WAV or the overlay and no other model")
        args.live = False
    if args.local_model and (args.server_port or args.audio_file or args.send_file or args.narrate
                             or not voice_models.ready(args.local_model)):
        parser.error("Choose an installed local model for live recording")

    if args.server_port is not None and (not 0 < args.server_port < 65536 or args.live is False
            or args.audio_file or args.send_file or args.narrate):
        parser.error("--server-port requires live recording and a valid TCP port")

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
    if args.ask_tts and (not args.pane_id or args.ssh_session or args.read_reply or args.summary_return):
        parser.error("--ask-tts requires a local --pane-id without another reply option")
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
    if not args.audio_file and not args.send_file and not args.overlay_record and not sys.stdin.isatty():
        parser.error("recording needs an interactive terminal; use --audio-file for a saved WAV")

    try:
        if args.send_file:
            text = args.send_file.read_text(encoding="utf-8")
            if args.pane_window or args.pane_id:
                send_to_shell(text, args.pane_window, args.pane_shell, args.submit,
                              args.summary_return, args.pane_id, args.read_reply, ask_tts=args.ask_tts, ssh_session=args.ssh_session, transcript_path=args.send_file)
            else:
                send_to_window(text, args.window, args.submit)
            return 0
        remote_model = ""
        revision = ""
        active = (Path.home()/".local/share/voice-cke/current").resolve()
        if (args.cke == DEFAULT_CKE and args.run_dir == Path.home()/".cache/ck-engine-v8/models/whisper-base-local"
                and re.fullmatch("[a-f0-9]{40}", active.name) and (active/"verified.json").is_file()):
            args.cke = args.run_dir = active
            revision = active.name
        local = args.local_model
        server = ""
        if args.server_port:
            import voice_http
            instance, label, revision = voice_http.describe(args.server_port, args.server_model)
            server = f"http:{args.server_port}:{instance}"
            if args.copy_note and revision == "whisper":
                label = "CKE Whisper Base server"
            args.live = True
        mic = args.mic_target
        if not args.audio_file:
            if args.overlay_record:
                if args.overlay_model in MODELS:
                    remote_model = args.overlay_model
            elif server:
                if args.copy_note:
                    input(f"{label}  ·  Press Enter to start speaking  (Ctrl+C cancels) ")
                else:
                    input(f"{label} · Enter to stream microphone audio, Ctrl+C to cancel. ")
            elif local:
                input(f"Local · {voice_models.NAMES[local]} · Enter to record, Ctrl+C to cancel. ")
            elif args.narrate:
                input("Narration. Press Enter to start recording to a local file. ")
            else:
                allow_remote = (bool(revision) or os.environ.get("VOICE_RYZEN") == "1") and args.live is not False and (args.live or os.environ.get("VOICE_LIVE", "1") != "0")
                mode = choose_voice(allow_remote, revision[:9])
                if mode in voice_models.KEYS:
                    local = voice_models.KEYS[mode]
                    print(tone(f"Local  ·  {voice_models.NAMES[local]}", "1;32"), flush=True)
                elif mode in MODELS:
                    remote_model = mode
                    args.live = True
                    print(f"Streaming audio windows to Ryzen via SSH · {MODELS[mode]}", flush=True)
                else:
                    name = {"": "Voice note", "b": "Batch", "n": "Long narration"}[mode]
                    print(tone(f"Local  ·  Whisper Base  ·  {name}", "1;32"), flush=True)
                if mode == "b":
                    args.live = False
                args.narrate = mode == "n"
        if local:
            args.live = True
            server = "local:" + local
            label = voice_models.NAMES[local]
            revision = json.loads((voice_models.HOME/"engines"/local/"ready.json").read_text())["cke"]
        stem = safe_name(args.name) if args.name else datetime.now().strftime("%Y%m%d_%H%M%S")
        os.umask(0o077)
        note_dir = args.out_dir.expanduser().resolve() / f"{stem}_{os.getpid()}"
        note_dir.mkdir(parents=True, mode=0o700, exist_ok=False)
        audio = note_dir / "recording.wav"
        report = note_dir / "whisper.json"
        transcript_path = note_dir / "transcript.txt"

        stopped = time.monotonic()
        live = None
        live_text = None
        if args.audio_file:
            shutil.copyfile(args.audio_file, audio)
        else:
            use_live = args.live if args.live is not None else (
                bool(args.pane_id or args.pane_window) and os.environ.get("VOICE_LIVE", "1") != "0")
            if args.native_asr:
                import voice_native
                limit = voice_native.duration_limit(args.native_asr, live=allow_native_live)
                args.max_seconds = min(args.max_seconds or limit, limit)
            if args.native_asr and allow_native_live:
                binding = voice_native.live_binding(args.native_asr)
                if binding:
                    live = LiveNote(args.cke, args.run_dir, audio, "native:" + args.native_asr, binding)
            elif use_live and not args.narrate:
                try:
                    live = LiveNote(args.cke, args.run_dir, audio, server or remote_model, revision)
                except OSError:
                    print("Live preview unavailable. Will transcribe on stop.", flush=True)
            try:
                record_audio(audio, mic, max_seconds=args.max_seconds,
                             require_sony=not args.allow_default_mic,
                             preview=live.line if live else None)
                stopped = time.monotonic()
                if live:
                    print("Finishing the last phrase…", flush=True)
                    live_text = live.finish(report)
            finally:
                if live:
                    live.close()
        print(f"Saved audio: {audio}", flush=True)
        if args.native_asr:
            import voice_native
            if live:
                if not live_text:
                    reason = {
                        "empty_native_transcript": "The worker returned no text. Try another model.",
                        "no_speech": "The recording was silent. Check the microphone.",
                    }.get(live.failure_reason, "Native stream incomplete.")
                    raise VoiceError(f"{reason} Recording saved in {audio}. Nothing sent.")
                result = json.loads(report.read_text())
                raw, label, revision = live_text, result["model"], result["native_manifest_sha256"]
            else:
                raw, label, revision = voice_native.transcribe(args.native_asr, audio)
                atomic(report, {"decoder": {"transcript_text": raw}, "native_manifest_sha256": revision})
            transcript = raw if args.verbatim else technical_dictation(raw)
        elif live_text and not (server or remote_model):
            transcript = local_final(audio, report, args.cke, args.run_dir, live_text,
                                     verbatim=args.verbatim)
        elif live_text:
            transcript = live_text if args.verbatim else technical_dictation(live_text)
        else:
            if server:
                if local:
                    raise VoiceError(f"{label} transcription failed. Recording saved in {audio}. Nothing sent.")
                print(f"Server transcript incomplete. Recording saved in {audio}")
                if not (args.run_dir/"encoder/libmodel.so").exists():
                    raise VoiceError("No local model for fallback. No partial transcript sent.")
            if remote_model:
                print("Ryzen result unavailable. Falling back to local Whisper.", flush=True)
            print("Transcribing the full recording with CKE Whisper. No agent is contacted.", flush=True)
            transcript = transcribe(audio, report, args.cke, DEFAULT_MODEL, args.run_dir, verbatim=args.verbatim)
        requested = label if server or args.native_asr else MODELS.get(remote_model, "Whisper Base")
        actual = requested if live_text or args.native_asr else "Whisper Base"
        elapsed = round(time.monotonic() - stopped, 2)
        retry = report.with_suffix(".retry.json")
        recovered = not live_text and retry.is_file()
        if actual == "Whisper Base" and args.run_dir == voice_models.HOME/"run":
            marker = voice_models.HOME/"ready"
            if marker.is_file():
                revision = marker.read_text().strip()
        atomic(note_dir/"asr.json", dict(engine_revision="server" if args.server_port and live_text else revision or "custom or legacy",
               requested=requested, model=actual,
               execution=(args.native_asr[1:].split("/")[0]+" SSH" if (args.native_asr or "").startswith("@") else
                          "Ryzen SSH" if remote_model and live_text else
                          "Configured server" if args.server_port and live_text else "Local CPU"),
               live=bool(live_text), full_final=bool(getattr(live, "full_final", False)),
               fallback=bool(live and not live_text and not getattr(live, "full_final", False)),
               finish_seconds=elapsed,
               fallback_reason=getattr(live, "failure_reason", None), retried_windows=recovered))
        print(tone(f"✓ {actual}  ·  {elapsed:.2f}s to finish", "1;32"))
        transcript_path.write_text(transcript + "\n", encoding="utf-8")
        if recovered:
            raw = json.loads(retry.read_text(encoding="utf-8"))["transcript_text"].strip()
        else:
            raw = json.loads(report.read_text(encoding="utf-8"))["decoder"]["transcript_text"].strip()
        if raw != transcript:
            raw_path = note_dir / "transcript.raw.txt"
            raw_path.write_text(raw + "\n", encoding="utf-8")
            print(f"Technical vocabulary adjusted. Original wording: {raw_path}", flush=True)
        if not args.narrate:
            print(f"\nTranscript:\n{transcript}\n", flush=True)
        print(f"Saved transcript: {transcript_path}")
        print(f"ASR report:       {report}")
        if args.narrate:
            print(narration_coverage(audio, report), flush=True)
            return 0
        if args.copy_note:
            if input("Type COPY for clipboard, or Enter to keep the file › ").strip().upper() == "COPY":
                subprocess.run(["xclip", "-selection", "clipboard", "-in"], input=transcript.rstrip("\r\n"),
                               text=True, check=True, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return 0
        if args.window:
            send_to_window(transcript, args.window, args.submit)
        elif args.pane_window or args.pane_id:
            try:
                send_to_shell(transcript, args.pane_window, args.pane_shell, args.submit,
                              args.summary_return, args.pane_id, args.read_reply, ask_tts=args.ask_tts, ssh_session=args.ssh_session, transcript_path=transcript_path)
            except (DeliveryError, dbus.DBusException, OSError, subprocess.SubprocessError) as error:
                print(f"Delivery failed ({error}). Saved transcript: {transcript_path}", file=sys.stderr)
                offer_copy(transcript)
                return 1
        return 0
    except (VoiceError, DeliveryError, dbus.DBusException, OSError, ValueError, RuntimeError, wave.Error, http.client.HTTPException, subprocess.SubprocessError) as exc:
        print(f"Voice note failed: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nVoice note cancelled; any saved recording and transcript remain available.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
