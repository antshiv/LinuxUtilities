#!/usr/bin/env python3
"""One-agent, push-to-talk voice loop using CKE Whisper and Codex CLI."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import select
import signal
import struct
import subprocess
import sys
import tempfile
import time


DEFAULT_CKE = Path.home() / "Workspace/C-Kernel-Engine"
DEFAULT_MODEL = "hf://openai/whisper-base"
MAX_SPOKEN_CHARS = 1200
MAX_REQUEST_CHARS = 500
JS_EVENT_BUTTON = 0x01
JS_EVENT_INIT = 0x80
JS_EVENT = struct.Struct("=IhBB")
BT_PROFILE_SCRIPT = Path(__file__).with_name("audio_bt_profile.sh")
SONY_HEADSET = re.compile(r"sony|(?:WH|WF)-1000XM", re.IGNORECASE)


class VoiceError(RuntimeError):
    pass


def sony_audio_status() -> tuple[bool, str | None]:
    """Return whether a Sony headset and its microphone appear in PipeWire."""
    result = subprocess.run(["wpctl", "status"], capture_output=True, text=True, check=True)
    section = ""
    connected = False
    source = None
    for line in result.stdout.splitlines():
        if line.strip() == "Audio":
            section = "audio"
        elif line.strip() == "Video":
            break
        elif section == "audio" and "Devices:" in line:
            section = "devices"
        elif section in {"devices", "sources"} and "Sources:" in line:
            section = "sources"
        elif section == "sources" and "Source endpoints:" in line:
            section = "other"
        elif section == "devices" and SONY_HEADSET.search(line) and "[bluez" in line:
            connected = True
        elif section == "sources" and SONY_HEADSET.search(line):
            match = re.search(r"(?:^|\s)(\d+)\.\s", line)
            if match:
                source = match.group(1)
    return connected, source


def prepare_sony_microphone() -> str | None:
    connected, source = sony_audio_status()
    if source:
        return source
    if not connected:
        return None
    result = subprocess.run(["bash", str(BT_PROFILE_SCRIPT), "mic-mode"],
                            capture_output=True, text=True)
    if result.returncode:
        raise VoiceError(f"Could not switch Sony to microphone mode: {result.stderr.strip()}")
    for _ in range(10):
        _, source = sony_audio_status()
        if source:
            return source
        time.sleep(0.1)
    raise VoiceError("Sony switched to microphone mode, but PipeWire did not expose its input")


def log_voice_error(phase: str, error: BaseException) -> None:
    directory = Path.home() / ".local/state/linuxutilities"
    try:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = directory / "voice_agent.log"
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(descriptor, "a", encoding="utf-8") as stream:
            stream.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {phase}: {type(error).__name__}: {error}\n")
    except OSError:
        pass


def run_checked(argv: list[str], *, input_text: str | None = None, timeout: int = 300) -> str:
    proc = subprocess.Popen(
        argv,
        stdin=subprocess.PIPE if input_text is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        stdout, stderr = proc.communicate(input=input_text, timeout=timeout)
    except (KeyboardInterrupt, subprocess.TimeoutExpired):
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.communicate(timeout=3)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.communicate()
        raise
    if proc.returncode != 0:
        tail = stderr.strip().splitlines()[-1:] or ["no error detail"]
        raise VoiceError(f"{Path(argv[0]).name} failed: {tail[0][:300]}")
    return stdout


def speak(message: str, *, wait: bool = True) -> None:
    print(message, flush=True)
    command = ["spd-say", "-w"] if wait else ["spd-say"]
    try:
        run_checked(command + [message], timeout=90)
    except (FileNotFoundError, VoiceError, subprocess.TimeoutExpired):
        print("Speech playback unavailable; text remains above.", file=sys.stderr)


def stop_speech() -> None:
    try:
        run_checked(["spd-say", "-S"], timeout=5)
    except (FileNotFoundError, VoiceError, subprocess.TimeoutExpired):
        pass


def gamepad_button_event(raw: bytes) -> tuple[int, int] | None:
    if len(raw) != JS_EVENT.size:
        raise VoiceError("Incomplete gamepad event")
    _, value, event_type, button = JS_EVENT.unpack(raw)
    if event_type & JS_EVENT_INIT or event_type & JS_EVENT_BUTTON == 0:
        return None
    return button, value


def wait_for_gamepad_button(fd: int, button: int, value: int, timeout: float | None = None) -> None:
    deadline = None if timeout is None else time.monotonic() + timeout
    while True:
        remaining = None if deadline is None else max(0, deadline - time.monotonic())
        ready, _, _ = select.select([fd], [], [], remaining)
        if not ready:
            raise VoiceError("Gamepad button timed out")
        try:
            raw = os.read(fd, JS_EVENT.size)
        except OSError as exc:
            raise VoiceError("Gamepad disconnected") from exc
        if not raw:
            raise VoiceError("Gamepad disconnected")
        if gamepad_button_event(raw) == (button, value):
            return


def probe_gamepad(path: Path) -> None:
    print(f"Press each gamepad button to see its number ({path}). Ctrl+C to stop.", flush=True)
    with path.open("rb", buffering=0) as gamepad:
        while True:
            ready, _, _ = select.select([gamepad], [], [])
            if ready:
                event = gamepad_button_event(gamepad.read(JS_EVENT.size))
                if event and event[1] == 1:
                    print(f"Button {event[0]}", flush=True)


def record_audio(path: Path, target: str | None, *, max_seconds: int = 90,
                 gamepad_fd: int | None = None, ptt_button: int | None = None,
                 gamepad_toggle: bool = False, require_sony: bool = False) -> None:
    held = False
    if target is None:
        connected, source = sony_audio_status()
        if connected:
            subprocess.run(["bash", str(BT_PROFILE_SCRIPT), "mic-hold", str(os.getpid())], check=True)
            held = True
        try:
            target = prepare_sony_microphone() if connected else source
            if require_sony and not target:
                raise VoiceError("Sony headset is not connected. Connect it, use --mic-target ID, or pass --allow-default-mic.")
            print(f"Microphone: {target or 'system default'}", flush=True)
            _capture_audio(path, target, max_seconds=max_seconds, gamepad_fd=gamepad_fd,
                           ptt_button=ptt_button, gamepad_toggle=gamepad_toggle)
        finally:
            if held:
                subprocess.run(["bash", str(BT_PROFILE_SCRIPT), "mic-release"],
                               capture_output=True, text=True, check=False)
    else:
        print(f"Microphone: {target}", flush=True)
        _capture_audio(path, target, max_seconds=max_seconds, gamepad_fd=gamepad_fd,
                       ptt_button=ptt_button, gamepad_toggle=gamepad_toggle)


def _capture_audio(path: Path, target: str | None, *, max_seconds: int,
                   gamepad_fd: int | None, ptt_button: int | None,
                   gamepad_toggle: bool) -> None:
    path.unlink(missing_ok=True)
    command = ["pw-record", "--rate", "16000", "--channels", "1", "--format", "s16"]
    if target:
        command.extend(["--target", target])
    command.append(str(path))
    proc = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        if gamepad_fd is not None and ptt_button is not None:
            if gamepad_toggle:
                print("Recording. Press the talk button again to stop.", flush=True)
                wait_for_gamepad_button(gamepad_fd, ptt_button, 1, max_seconds)
            else:
                print("Recording while gamepad button is held. Release to stop.", flush=True)
                wait_for_gamepad_button(gamepad_fd, ptt_button, 0, max_seconds)
        else:
            print("Recording. Press Enter to stop, or Ctrl+C to cancel.", flush=True)
            ready, _, _ = select.select([sys.stdin], [], [], max_seconds)
            if ready:
                input()
            else:
                print(f"Recording limit reached ({max_seconds} seconds).", flush=True)
    except (KeyboardInterrupt, EOFError):
        os.killpg(proc.pid, signal.SIGINT)
        proc.communicate(timeout=3)
        raise VoiceError("Recording cancelled")
    except VoiceError:
        os.killpg(proc.pid, signal.SIGINT)
        proc.communicate(timeout=3)
        raise
    if proc.poll() is None:
        os.killpg(proc.pid, signal.SIGINT)
    try:
        _, stderr = proc.communicate(timeout=3)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate()
        raise VoiceError("Recorder did not stop")
    if not path.is_file() or path.stat().st_size < 44:
        raise VoiceError(f"No usable microphone recording: {stderr.strip()[-200:]}")


def transcribe(audio: Path, report: Path, cke: Path, model: str, run_dir: Path) -> str:
    if model != DEFAULT_MODEL:
        raise VoiceError("Prepared voice loop currently supports Whisper Base only")
    runner = cke / "version/v8/scripts/run_whisper_v8.py"
    if not runner.is_file():
        raise VoiceError(f"CKE audio runner not found: {runner}")
    encoder = run_dir / "encoder"
    decoder = run_dir / "decoder"
    if not encoder.is_dir() or not decoder.is_dir():
        raise VoiceError("Whisper Base cache is not prepared; run the CKE audio setup first")
    python = cke / ".venv/bin/python"
    if not python.is_file():
        raise VoiceError("CKE Python environment is missing; prepare its .venv with tokenizers")
    run_checked([str(python), str(runner), "run",
                 "--encoder-run-dir", str(encoder), "--decoder-run-dir", str(decoder),
                 "--wav", str(audio), "--language", "en", "--task", "transcribe",
                 "--max-tokens", "224", "--output", str(report)], timeout=600)
    try:
        data = json.loads(report.read_text(encoding="utf-8"))
        transcript = data["decoder"]["transcript_text"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise VoiceError("CKE produced no readable transcript report") from exc
    if not isinstance(transcript, str) or not transcript.strip():
        raise VoiceError("CKE returned an empty transcript")
    return transcript.strip()


def parse_thread_id(events: str) -> str | None:
    for line in events.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "thread.started":
            thread_id = event.get("thread_id")
            if isinstance(thread_id, str) and re.fullmatch(r"[0-9a-fA-F-]{36}", thread_id):
                return thread_id
    return None


def spoken_summary(answer: str) -> str:
    # Do not read code fences, command output or long logs aloud by default.
    answer = re.sub(r"```.*?```", " Code example omitted. ", answer, flags=re.DOTALL)
    answer = re.sub(r"`[^`\n]+`", "code", answer)
    answer = re.sub(r"!?\[[^\]]+\]\([^)]+\)", "reference", answer)
    answer = re.sub(r"\s+", " ", answer).strip()
    if len(answer) > MAX_SPOKEN_CHARS:
        answer = answer[:MAX_SPOKEN_CHARS].rsplit(" ", 1)[0] + ". Full answer is in the terminal."
    return answer or "The agent returned content that is not suitable for automatic speech. Read the saved answer."


def ask_agent(prompt: str, repo: Path, answer_file: Path, thread_id: str | None) -> tuple[str, str | None]:
    answer_file.unlink(missing_ok=True)
    if thread_id:
        command = ["codex", "exec", "resume", "--json", "-c", "sandbox_mode=read-only",
                   "-o", str(answer_file), thread_id, "-"]
    else:
        command = ["codex", "exec", "--json", "--sandbox", "read-only", "-C", str(repo),
                   "--output-last-message", str(answer_file), "-"]
    events = run_checked(command, input_text=prompt, timeout=900)
    new_thread = parse_thread_id(events) or thread_id
    try:
        answer = answer_file.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise VoiceError("Agent finished without a final-answer file") from exc
    if not answer:
        raise VoiceError("Agent returned an empty final answer")
    return answer, new_thread


def confirm_gamepad_request(path: Path, button: int, timeout: float = 45) -> bool:
    print("Press the talk button once more to send; type skip and Enter to discard.", flush=True)
    deadline = time.monotonic() + timeout
    with path.open("rb", buffering=0) as gamepad:
        while time.monotonic() < deadline:
            ready, _, _ = select.select([gamepad, sys.stdin], [], [], max(0, deadline - time.monotonic()))
            if not ready:
                break
            if sys.stdin in ready:
                try:
                    return input().strip().lower() not in {"skip", "s", "cancel"}
                except EOFError:
                    return False
            if gamepad in ready:
                raw = gamepad.read(JS_EVENT.size)
                if not raw:
                    raise VoiceError("Gamepad disconnected before confirmation")
                if gamepad_button_event(raw) == (button, 1):
                    return True
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="Codex working repository")
    parser.add_argument("--cke", type=Path, default=DEFAULT_CKE)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--run-dir", type=Path, default=Path.home() / ".cache/ck-engine-v8/models/whisper-base-local")
    parser.add_argument("--mic-target", help="PipeWire source name or serial; default is system source")
    parser.add_argument("--audio-file", type=Path, help="Use an existing recording for the first turn")
    parser.add_argument("--text", help="Use typed text for the first turn; skips recording and Whisper")
    parser.add_argument("--typed", action="store_true", help="Use typed requests for every turn; no microphone or CKE needed")
    parser.add_argument("--gamepad-device", type=Path, default=Path("/dev/input/js0"))
    parser.add_argument("--gamepad-probe", action="store_true", help="Print button numbers; no audio or agent call")
    parser.add_argument("--gamepad-ptt-button", type=int, help="Press this discovered button to start and stop recording")
    parser.add_argument("--gamepad-hold", action="store_true", help="Hold the button instead of pressing once to start and once to stop")
    parser.add_argument("--once", action="store_true", help="Exit after one successful turn")
    args = parser.parse_args()
    if args.gamepad_probe:
        try:
            probe_gamepad(args.gamepad_device)
        except KeyboardInterrupt:
            pass
        return 0
    if args.gamepad_ptt_button is not None and (args.gamepad_ptt_button < 0 or args.typed):
        parser.error("--gamepad-ptt-button requires a nonnegative button number and voice mode")
    if not args.repo.is_dir():
        parser.error("--repo must be a directory")

    thread_id = None
    first = True
    with tempfile.TemporaryDirectory(prefix="linuxutils-voice-") as tmp:
        work = Path(tmp)
        while True:
            phase = "request"
            try:
                if args.typed:
                    prompt = input("Type a request (or Ctrl+C to cancel): ").strip()
                elif first and args.text is not None:
                    prompt = args.text.strip()
                else:
                    audio = args.audio_file if first and args.audio_file else work / "recording.wav"
                    if audio == work / "recording.wav":
                        phase = "recording"
                        if args.gamepad_ptt_button is None:
                            speak("Press Enter to start recording.")
                            input()
                            stop_speech()
                            speak("Recording begins after this cue.")
                            record_audio(audio, args.mic_target)
                        else:
                            speak("Hold your talk button to record, then release it." if args.gamepad_hold
                                  else "Press your talk button to start. Press it again to stop.")
                            stop_speech()
                            with args.gamepad_device.open("rb", buffering=0) as gamepad:
                                wait_for_gamepad_button(gamepad.fileno(), args.gamepad_ptt_button, 1)
                                record_audio(audio, args.mic_target, gamepad_fd=gamepad.fileno(),
                                             ptt_button=args.gamepad_ptt_button,
                                             gamepad_toggle=not args.gamepad_hold)
                    phase = "transcription"
                    speak("Processing speech.", wait=False)
                    prompt = transcribe(audio, work / "transcript.json", args.cke, args.model, args.run_dir)
                first = False
                if not prompt:
                    raise VoiceError("No request was captured")
                if len(prompt) > MAX_REQUEST_CHARS:
                    raise VoiceError("Request is too long to repeat safely. Record a shorter request")
                print(f"Transcript: {prompt}", flush=True)
                # Transcription can turn an accidental phrase into an instruction. Never
                # submit it to an agent without an explicit user confirmation.
                speak("I heard: " + prompt)
                if args.gamepad_ptt_button is not None and not args.typed:
                    speak("Press your talk button once more to send this to the read-only agent. Wait to skip.")
                    confirmed = confirm_gamepad_request(args.gamepad_device, args.gamepad_ptt_button)
                else:
                    speak("Read-only agent. Press Enter to send, or type skip and Enter.")
                    confirmed = input().strip().lower() == ""
                if not confirmed:
                    speak("Request skipped.")
                    continue
                stop_speech()
                phase = "agent"
                speak("Agent is working.", wait=False)
                answer, thread_id = ask_agent(prompt, args.repo, work / "answer.txt", thread_id)
                print(f"\nAgent answer:\n{answer}\n", flush=True)
                stop_speech()
                speak(spoken_summary(answer))
                if args.once:
                    return 0
            except KeyboardInterrupt:
                stop_speech()
                speak("Cancelled. Ready for the next request.")
            except (VoiceError, OSError, subprocess.TimeoutExpired) as exc:
                stop_speech()
                log_voice_error(phase, exc)
                if phase == "agent":
                    speak("Agent failed. The request may have been sent. Check the private voice log before retrying.")
                else:
                    speak(f"{phase.capitalize()} failed. No request was sent. Details are in the private voice log.")
            if args.gamepad_ptt_button is not None and not args.typed:
                continue
            if input("Press Enter for another request, or type quit: ").strip().lower() in {"q", "quit", "exit"}:
                return 0


if __name__ == "__main__":
    sys.exit(main())
