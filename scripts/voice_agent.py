#!/usr/bin/env python3
"""One-agent, push-to-talk voice loop using CKE Whisper and Codex CLI."""

from __future__ import annotations

import argparse
from array import array
import json
import math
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
import wave


DEFAULT_CKE = Path(os.environ.get("LINUXUTILS_CKE_ROOT", Path.home() / "Workspace/C-Kernel-Engine")).expanduser()
DEFAULT_RUN_DIR = Path(os.environ.get("LINUXUTILS_WHISPER_RUN_DIR", Path.home() / ".cache/ck-engine-v8/models/whisper-base-local")).expanduser()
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


def microphone_label(target: str | None) -> str:
    source = target
    if source is None:
        try:
            result = subprocess.run(["pactl", "get-default-source"], capture_output=True,
                                    text=True, timeout=3, check=True)
            source = (result.stdout.strip() or None) if isinstance(result.stdout, str) else None
        except (OSError, subprocess.SubprocessError):
            return "system default (name unavailable)"
    if source is None:
        return "system default (name unavailable)"
    try:
        if source.isdecimal():
            result = subprocess.run(["wpctl", "inspect", source], capture_output=True,
                                    text=True, timeout=3, check=True)
            output = result.stdout if isinstance(result.stdout, str) else ""
            match = re.search(r'^\s*(?:\*\s*)?node\.description = "([^"]+)"', output, re.MULTILINE)
            description = match.group(1) if match else None
        else:
            result = subprocess.run(["pactl", "list", "sources"], capture_output=True,
                                    text=True, timeout=3, check=True)
            description = None
            output = result.stdout if isinstance(result.stdout, str) else ""
            for block in output.split("Source #"):
                name = re.search(r"^\s*Name:\s*(.+)$", block, re.MULTILINE)
                if name and name.group(1).strip() == source:
                    match = re.search(r"^\s*Description:\s*(.+)$", block, re.MULTILINE)
                    description = match.group(1).strip() if match else None
                    break
    except (OSError, subprocess.SubprocessError):
        description = None
    prefix = "system default: " if target is None else ""
    return f"{prefix}{description} [{source}]" if description else f"{prefix}{source}"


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


def record_audio(path: Path, target: str | None, *, max_seconds: int | None = 90,
                 gamepad_fd: int | None = None, ptt_button: int | None = None,
                 gamepad_toggle: bool = False, require_sony: bool = False, preview=None) -> None:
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
            print(f"Microphone: {microphone_label(target)}", flush=True)
            _capture_audio(path, target, max_seconds=max_seconds, gamepad_fd=gamepad_fd,
                           ptt_button=ptt_button, gamepad_toggle=gamepad_toggle, preview=preview)
        finally:
            if held:
                subprocess.run(["bash", str(BT_PROFILE_SCRIPT), "mic-release"],
                               capture_output=True, text=True, check=False)
    else:
        print(f"Microphone: {microphone_label(target)}", flush=True)
        _capture_audio(path, target, max_seconds=max_seconds, gamepad_fd=gamepad_fd,
                       ptt_button=ptt_button, gamepad_toggle=gamepad_toggle, preview=preview)


def recording_level(path: Path) -> tuple[float, bool] | None:
    """Read a recent PCM window from pw-record's growing 16-bit mono WAV."""
    try:
        with path.open("rb") as stream:
            header = stream.read(256)
            if len(header) < 44 or header[:4] != b"RIFF" or header[8:12] != b"WAVE":
                return None
            offset = 12
            data_start = None
            while offset + 8 <= len(header):
                chunk_size = int.from_bytes(header[offset + 4:offset + 8], "little")
                if header[offset:offset + 4] == b"data":
                    data_start = offset + 8
                    break
                offset += 8 + chunk_size + (chunk_size & 1)
            if data_start is None:
                return None
            end = path.stat().st_size
            available = (end - data_start) // 2
            if available < 160:
                return None
            samples = min(available, 1600)
            stream.seek(data_start + (available - samples) * 2)
            values = array("h")
            values.frombytes(stream.read(samples * 2))
            if sys.byteorder != "little":
                values.byteswap()
            if not values:
                return None
            rms = math.sqrt(sum(value * value for value in values) / len(values)) / 32768
            return rms, max(abs(value) for value in values) >= 32000
    except (OSError, ValueError, EOFError):
        return None


def tone(text, code="1;36"):
    if not sys.stdout.isatty() or "NO_COLOR" in os.environ or os.getenv("TERM") == "dumb":
        return text
    return f"\033[{code}m{text}\033[0m"


def microphone_meter(level: tuple[float, bool] | None, elapsed: int, remaining: int | None = None) -> str:
    if level is None:
        bars, status = 0, "waiting for mic"
    else:
        rms, clipped = level
        db = 20 * math.log10(max(rms, 1e-8))
        bars = max(0, min(20, round((db + 55) / 52 * 20)))
        status = "CLIPPING" if clipped else "sound" if db > -45 else "silence"
    timer = "open-ended" if remaining is None else f"{remaining // 60}:{remaining % 60:02d} remaining"
    if sys.stdout.isatty():
        import shutil
        width = shutil.get_terminal_size().columns
        color = "1;31" if status == "CLIPPING" else "1;32" if status == "sound" else "33"
        clock = f"{elapsed//60:02}:{elapsed%60:02}"
        if width < 45:
            return tone(f"REC {clock} {status}"[:max(1,width-1)], color)
        n = min(20, width-44)
        fill = round(n*bars/20)
        gauge = tone("━"*fill, color) + tone("─"*(n-fill), "2")
        end = "  Enter stops" if width >= 60 else ""
        if remaining is not None and width >= 75:
            end = f"  {timer}" + end
        return f"{tone('● REC','1;31')}  {clock}  {gauge}  {tone(status,color)}{end}"
    return f"Mic [{'#' * bars}{'-' * (20 - bars)}] {status:<15} {elapsed:>3}s | {timer} | Enter: stop"


def _capture_audio(path: Path, target: str | None, *, max_seconds: int | None,
                   gamepad_fd: int | None, ptt_button: int | None,
                   gamepad_toggle: bool, preview=None) -> None:
    path.unlink(missing_ok=True)
    command = ["pw-record", "--rate", "16000", "--channels", "1", "--format", "s16"]
    if target:
        command.extend(["--target", target])
    command.append(str(path))
    proc = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE, text=True, start_new_session=True)
    showing_meter = False
    try:
        if gamepad_fd is not None and ptt_button is not None:
            if gamepad_toggle:
                print("Recording. Press the talk button again to stop.", flush=True)
                wait_for_gamepad_button(gamepad_fd, ptt_button, 1, max_seconds)
            else:
                print("Recording while gamepad button is held. Release to stop.", flush=True)
                wait_for_gamepad_button(gamepad_fd, ptt_button, 0, max_seconds)
        else:
            timer = "No time limit." if max_seconds is None else f"Limit: {max_seconds} seconds."
            print(f"Recording. {timer} Press Enter to stop, or Ctrl+C to cancel.", flush=True)
            started = time.monotonic()
            showing_meter = sys.stdout.isatty()
            signal_observed = False
            previous_preview = None
            while True:
                elapsed = time.monotonic() - started
                remaining = None if max_seconds is None else max_seconds - elapsed
                if remaining is not None and remaining <= 0:
                    if showing_meter:
                        print()
                    print(f"Recording limit reached ({max_seconds} seconds).", flush=True)
                    break
                ready, _, _ = select.select([sys.stdin], [], [], 0.15 if remaining is None else min(0.15, remaining))
                if ready:
                    if showing_meter:
                        print()
                    input()
                    break
                if proc.poll() is not None:
                    print(f"Microphone recorder stopped unexpectedly (exit {proc.returncode}). Checking the saved audio.", flush=True)
                    if showing_meter:
                        print()
                    break
                if showing_meter:
                    if preview is not None:
                        line = preview()
                        if line != previous_preview:
                            print("\r\033[2K" + tone(line, "1;32" if line.startswith("Segment") else "36"), flush=True)
                            previous_preview = line
                    level = recording_level(path)
                    signal_observed |= level is not None and level[0] > 10 ** (-45 / 20)
                    print("\r\033[2K" + microphone_meter(level, int(elapsed), None if remaining is None else math.ceil(remaining)),
                          end="", flush=True)
            if showing_meter:
                status = "detected" if signal_observed else "not detected by sampled meter"
                print(f"Mic signal during recording: {status} (not a speech-quality check).", flush=True)
    except (KeyboardInterrupt, EOFError):
        if showing_meter:
            print()
        os.killpg(proc.pid, signal.SIGINT)
        proc.communicate(timeout=3)
        raise VoiceError("Recording cancelled")
    except VoiceError:
        if showing_meter:
            print()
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


# Restrict homophones to phrases that identify a pull request. This pass sees
# text only. It cannot disambiguate "pairs" from acoustics.
PR_OBJECT = re.compile(
    r"\b(?P<lead>(?:review(?:ed|ing)?|merg(?:e|ed|ing)|open(?:ed|ing)?|approv(?:e|ed|ing)|clos(?:e|ed|ing))"
    r"\s+(?:(?:the|these|those|both|my|our|open|two|three)\s+)*)"
    r"(?:pairs|pears|PR['’]s)\b(?=\s+(?:(?:on|in)\s+GitHub\b|into\s+(?:main|master|the release branch)\b))",
    re.IGNORECASE,
)
PR_SUBJECT = re.compile(
    r"\b(?P<lead>(?:these|those|both|the|my|our)\s+)(?:pairs|pears|PR['’]s)\b"
    r"(?=\s+(?:have|had)\s+(?:a\s+)?merge conflicts?\b)", re.IGNORECASE,
)


# Spoken forms only. Keep command arguments, paths, links and identifiers literal.
LITERAL = re.compile(
    r"(`[^`]*`|(?:https?://|www\.)\S+|(?<!\S)\S*[/@]\S+|"
    r"(?<!\w)--?[a-zA-Z]\S*|(?<![\w.-])[\w.-]+\.[a-zA-Z]{2,}\b|"
    r"\bcke(?=\s+(?:--?\w|run\b|serve\b|build\b|setup\b|doctor\b)))"
)
ENGINE = re.compile(r"\b(?:c|sea|see)[ -]+(?:kernel|colonel)[ -]+engine\b", re.I)
GITHUB_CONTEXT = re.compile(
    r"\b(?:git|repos?|repository|commits?|push|pull requests?|prs?|branches|merge|issues?|copilot|cke)\b",
    re.I,
)


def recognition_hint():
    """Accept a short list of ordinary words for local decoding."""
    folder = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home()/".config")
    try:
        with (folder/"linuxutilities/voice-hint.txt").open(encoding="ascii") as source:
            raw = source.read(98)
    except (OSError, UnicodeError):
        return ""
    hint = raw.strip()
    return hint if len(raw) < 98 and len(hint.split()) <= 16 and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9 .,+'-]{0,95}", hint) else ""


def ambiguous_hosts(text, hint):
    def pair(words, first, second):
        return re.search(first, words, re.I) and re.search(second, words, re.I)
    return bool(pair(hint, r"\bP3\b", r"\bRyzen\b") and
                pair(text, r"\bB[ -]?3\b", r"\bhorizon\b"))


def improved_hypothesis(original, candidate, seconds, hint):
    if not candidate or decoder_loop(candidate):
        return False
    count = len(candidate.split())
    if seconds >= 10 and len(original.split()) < seconds * .5:
        return count >= seconds * .5
    if not ambiguous_hosts(original, hint):
        return False
    from difflib import SequenceMatcher
    tokens = lambda t: re.findall(r"\w+", t.lower())
    return bool(re.search(r"\bP3\b", candidate, re.I) and
                re.search(r"\bRyzen\b", candidate, re.I) and
                SequenceMatcher(None, tokens(original), tokens(candidate)).ratio() >= .7)


def personal_vocabulary():
    folder = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home()/".config")
    path = folder/"linuxutilities/voice-vocabulary.json"
    try:
        with path.open(encoding="utf-8") as source:
            raw = source.read(65537)
            if len(raw) > 65536:
                return {}
            entries = json.loads(raw)
    except (OSError, ValueError, RecursionError):
        return {}
    if not isinstance(entries, dict) or len(entries) > 256:
        return {}
    # No executable substitutions, shell punctuation, newlines or user regexes.
    return {key.lower(): value for key, value in entries.items()
            if all(isinstance(word, str) and re.fullmatch(r"[\w][\w .+'-]{0,95}", word)
                   for word in (key, value))}


def technical_dictation(text: str) -> str:
    aliases = personal_vocabulary()
    custom = None
    if aliases:
        choices = "|".join(map(re.escape, sorted(aliases, key=len, reverse=True)))
        custom = re.compile(r"(?<![\w-])(?:" + choices + r")(?![\w-])", re.I)
    parts = LITERAL.split(text)
    for i in range(0, len(parts), 2):
        words = parts[i]
        if custom:
            words = custom.sub(lambda m: aliases.get(m[0].lower(), m[0]), words)
        words = ENGINE.sub("C-Kernel-Engine", words)
        words = re.sub(r"(?<![\w-])c[ .-]*k[ .-]*e(?![\w-])", "CKE", words, flags=re.I)
        words = re.sub(r"\bwhisper[ -]+base\b", "Whisper Base", words, flags=re.I)
        words = re.sub(r"\bp[ .]+r(?:[ .]+)?s\b", "PRs", words, flags=re.I)
        words = re.sub(r"\bp[ .]+r\b", "PR", words, flags=re.I)
        words = re.sub(r"\bgit[ -]*hub\b", "GitHub", words, flags=re.I)
        words = re.sub(r"\bget[ -]hub\b", lambda m: "GitHub" if GITHUB_CONTEXT.search(
            words[max(0, m.start()-60):m.end()+60]) else m[0], words, flags=re.I)
        words = re.sub(r"\bprs\b", "PRs", words)
        words = PR_OBJECT.sub(r"\g<lead>PRs", words)
        parts[i] = PR_SUBJECT.sub(r"\g<lead>PRs", words)
    return "".join(parts)


def decoder_loop(text):
    # A short phrase repeated many times can exhaust Whisper's token budget.
    words = re.findall(r"[\w-]+", text.casefold())
    for size in range(1, 7):
        for i in range(len(words) - 8 * size + 1):
            if words[i:i+size] * 8 == words[i:i+8*size]:
                return True
    return False


def retry_windows(audio, report, data, decode):
    """Re-decode suspect audio once. Preserve the original CKE report."""
    segments = data.get("segments") or []
    def suspect(d, frames=0):
        text = d.get("transcript_text", "")
        # CKE segments use 16 kHz source frames. A normal EOS can still
        # collapse a long speech segment into just one or two words.
        sparse = frames >= 160000 and len(text.split()) * 32000 < frames
        return sparse or d.get("stop") == "max_tokens" or decoder_loop(text)
    def stalled(segment):
        return suspect(segment["decoder"], segment["source_frame_consumed_end"] -
                       segment["source_frame_start"])
    if not segments and suspect(data["decoder"]):
        with wave.open(str(audio), "rb") as wav:
            segments = [dict(source_frame_start=0, source_frame_consumed_end=wav.getnframes(),
                             decoder=data["decoder"])]
    if not any(stalled(s) for s in segments):
        if decoder_loop(data["decoder"]["transcript_text"]):
            raise VoiceError("Unresolved Whisper repetition. Review the recording before sending.")
        return data["decoder"]["transcript_text"]
    pieces, retries = [], []
    with wave.open(str(audio), "rb") as src, tempfile.TemporaryDirectory() as temp:
        rate, cursor = src.getframerate(), 0
        if (src.getnchannels(), src.getsampwidth(), rate) != (1, 2, 16000):
            raise VoiceError("Cannot safely retry this audio format.")
        for seg in segments:
            start, end = seg["source_frame_start"], seg["source_frame_consumed_end"]
            if start != cursor or not start < end <= src.getnframes():
                raise VoiceError("Incomplete Whisper coverage. Review the recording.")
            cursor = end
            dec = seg["decoder"]
            if not stalled(seg):
                pieces.append(dec["transcript_text"].strip())
                continue
            print(f"Whisper stalled at {start/rate:.1f}–{end/rate:.1f}s. Retrying shorter windows.", flush=True)
            src.setpos(start)
            pcm = src.readframes(end-start)
            if len(pcm) != 2*(end-start) or end-start < rate:
                raise VoiceError("Insufficient audio to retry Whisper.")
            # Choose a low-energy 100 ms interval near the middle of the window.
            samples = array("h", pcm)
            half = rate//20
            cuts = range(len(samples)*2//5, len(samples)*3//5, rate//100)
            split = min(cuts, key=lambda i: sum(x*x for x in samples[i-half:i+half]))
            for lo, hi in ((0, split), (split, end-start)):
                sample = Path(temp)/"part.wav"
                output = Path(temp)/f"part-{start+lo}.json"
                with wave.open(str(sample), "wb") as part:
                    part.setparams(src.getparams())
                    part.writeframes(pcm[2*lo:2*hi])
                d = decode(sample, output)["decoder"]
                text = d["transcript_text"].strip()
                if not text or d.get("stop") != "eos" or suspect(d, hi-lo):
                    raise VoiceError(f"Whisper retry failed at {(start+lo)/rate:.1f}s. Review {audio}.")
                pieces.append(text)
                retries.append(dict(start=start+lo, end=start+hi, text=text))
            if suspect({"transcript_text": " ".join(pieces[-2:])}, end-start):
                raise VoiceError("Whisper retry still too sparse. Review the recording.")
        if cursor != src.getnframes() or not all(pieces) or decoder_loop(" ".join(pieces)):
            raise VoiceError("Uncertain Whisper recovery. Review the recording before sending.")
    result = " ".join(pieces)
    sidecar = report.with_suffix(".retry.json")
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=report.parent, delete=False) as f:
        json.dump(dict(retries=retries, transcript_text=result), f, ensure_ascii=False)
    Path(f.name).replace(sidecar)
    print(f"Recovered from audio. Review the transcript before sending. Details in {sidecar}", flush=True)
    return result


def transcribe(audio: Path, report: Path, cke: Path, model: str, run_dir: Path, *, verbatim: bool = False, first_pass=None) -> str:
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
    try:
        with wave.open(str(audio), "rb") as wav:
            duration = wav.getnframes() / wav.getframerate()
    except (EOFError, OSError, wave.Error):
        duration = 0  # Let the CKE frontend report unsupported input formats.
    # For multi-window audio, advance from Whisper's decoded time boundaries.
    # A decoder that ends early can otherwise skip the rest of a 30-second window.
    seek_options = ["--timestamps"] if duration > 30 else []
    def decode(sample, output, hint=""):
        run_checked([str(python), str(runner), "run",
                     "--encoder-run-dir", str(encoder), "--decoder-run-dir", str(decoder),
                     "--wav", str(sample), "--language", "en", "--task", "transcribe",
                     *(seek_options if sample == audio else []),
                     *(["--vocabulary-hint=" + hint] if hint else []), "--max-tokens", "224", "--output", str(output)],
                    timeout=max(600, math.ceil(duration * 3) + 120))
        return json.loads(output.read_text(encoding="utf-8"))

    try:
        data = first_pass if first_pass is not None else decode(audio, report)
        original = data["decoder"]["transcript_text"].strip()
        hint = recognition_hint()
        sparse = 10 <= duration and len(original.split()) < .5 * duration
        if (hint and 0 < duration <= 30 and (sparse or ambiguous_hosts(original, hint))
                and b"--vocabulary-hint" in runner.read_bytes()):
            candidate = report.with_suffix(".candidate.json")
            try:
                alternative = decode(audio, candidate, hint)
                dec = alternative["decoder"]
                if dec.get("stop") == "eos" and improved_hypothesis(
                        original, dec["transcript_text"].strip(), duration, hint):
                    report.with_suffix(".first.json").write_bytes(report.read_bytes())
                    candidate.replace(report)
                    data = alternative
            except (VoiceError, ValueError, KeyError, subprocess.TimeoutExpired):
                pass  # The original decode still goes through the normal checks.
            finally:
                candidate.unlink(missing_ok=True)
        transcript = retry_windows(audio, report, data, decode)
    except (OSError, ValueError, KeyError, TypeError, EOFError, wave.Error) as exc:
        raise VoiceError("CKE produced no readable transcript report") from exc
    if not isinstance(transcript, str) or not transcript.strip():
        raise VoiceError("CKE returned an empty transcript")
    raw = transcript.strip()
    return raw if verbatim else technical_dictation(raw)


def local_final(audio, report, cke, run_dir, live_text=None, *, verbatim=False):
    """Shared by Start+V and offline replays. No delivery or clipboard access."""
    if live_text and not ambiguous_hosts(live_text, recognition_hint()):
        return live_text if verbatim else technical_dictation(live_text)
    first = json.loads(report.read_text()) if live_text else None
    return transcribe(audio, report, cke, DEFAULT_MODEL, run_dir,
                      verbatim=verbatim, first_pass=first)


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
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN_DIR)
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
