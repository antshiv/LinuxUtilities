#!/usr/bin/env python3
"""One CKE ASR session per note. Only completed audio can become a message."""
from __future__ import annotations

import json
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import tempfile
import time
import wave

RATE = 16000
BLOCK = RATE // 50  # 20 ms
LIMIT = 28 * RATE


def read_pcm(path, start, final):
    """pw-record patches the RIFF sizes on close. Ignore the provisional data length."""
    try:
        with path.open("rb") as f:
            header = f.read(4096)
            if header[:4] != b"RIFF" or header[8:12] != b"WAVE":
                raise ValueError("Waiting for WAV")
            pos = 12
            while pos + 8 <= len(header) and header[pos:pos+4] != b"data":
                size = int.from_bytes(header[pos+4:pos+8], "little")
                pos += 8 + size + size % 2
            if pos + 8 > len(header):
                raise ValueError("Missing data chunk")
            f.seek(pos + 8 + 2 * start)
            data = f.read(2 * LIMIT)
        if final:
            with wave.open(str(path)) as audio:
                if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) != (1, 2, RATE):
                    raise ValueError("Expected mono PCM16 at 16 kHz")
                remaining = audio.getnframes() - start
                if remaining < 0 or len(data) < 2 * min(remaining, LIMIT):
                    raise ValueError("Truncated audio")
                data = data[:2 * remaining]
        return data[:len(data)//2*2]
    except (FileNotFoundError, ValueError):
        if final:
            raise
        return b""


def boundary(pcm, final, previous, fast=False, *, recover=False):
    """Prefer a quiet valley after 12s. A preview never advances the cursor."""
    import numpy as np
    frames = len(pcm)//2
    if final and frames < LIMIT:
        return frames, True
    minimum = (2 if fast else 3)*RATE
    if recover:
        minimum = RATE * 6 // 5 if not previous else 5 * RATE
    if frames < minimum:
        return 0, False
    samples = np.frombuffer(pcm, dtype="<i2", count=frames//BLOCK*BLOCK).astype(float)
    power = np.mean(samples.reshape(-1, BLOCK)**2, axis=1)
    # Pause after speech, or a bounded preview if the speaker keeps talking.
    floor = np.percentile(power, 10)
    # Cap the threshold to avoid treating soft speech in a noisy room as silence.
    quiet = power < max(55**2, min(240**2, 1.25*floor))
    if frames >= 12*RATE and np.any(~quiet):
        runs = np.flatnonzero(np.convolve(quiet.astype(int), np.ones(18), 'valid') == 18)
        cuts = (runs + 9)*BLOCK
        good = cuts[(cuts >= 12*RATE) & (cuts <= 24*RATE)]
        if len(good) and np.any(~quiet[:good[-1]//BLOCK]):
            return int(good[-1]), True
    if frames >= LIMIT:
        if quiet.all():
            raise ValueError("No speech detected")
        # Keep all samples. Fall back to timestamp seek for uninterrupted speech.
        start = int(12*RATE/BLOCK)
        energies = np.convolve(power, np.ones(6)/6, 'valid')
        best = start + int(energies[start:].argmin())
        if energies[best] > 230**2:
            # Relative silence can still contain speech. Default to the
            # full timestamp decoder when the original safety check fails.
            if recover and os.environ.get("VOICE_RELATIVE_PAUSES") == "1":
                # Prefer the CKE module on the worker path. Ship the same helper
                # alongside this script for older verified CKE installations.
                from whisper_live_v8 import live_pause_block
                cut = live_pause_block(power, at_limit=True)
                if cut is not None:
                    return cut * BLOCK, True
            raise ValueError("No safe speech boundary")
        return (best+3)*BLOCK, True
    if frames-previous < minimum or not np.any(~quiet[previous//BLOCK:]):
        return 0, False
    if recover or fast or frames-previous >= (4 if previous == 0 else 5)*RATE or quiet[-14:].all():
        return frames, False
    return 0, False


def atomic(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj), encoding="utf-8")
    tmp.replace(path)


def stream(audio, work, decode, finished, fast=False, *, recover=False):
    start = previous = 0
    parts = []
    cached = None
    next_draft = 0
    while True:
        final = finished()
        pcm = read_pcm(audio, start, final)
        if not pcm and final:
            break
        frames, commit = boundary(pcm, final, previous, fast, recover=recover)
        if not frames or (recover and not commit and time.monotonic() < next_draft):
            time.sleep(.06 if recover else .15)
            continue
        # Drafts are display-only. Bound their cost even during long speech.
        # A stop arriving during scheduling takes priority over another draft.
        if recover and not commit and finished():
            continue
        offset = max(0, frames - 5*RATE) if recover and not commit else 0
        sample = work/"window.wav"
        window = pcm[2*offset:2*frames]
        if commit and cached is not None and (start, window) == cached[:2]:
            # Only reuse a full, byte-identical window. Apply every normal
            # final check below. A partial draft is never a final result.
            enc, dec = cached[2:]
        else:
            with wave.open(str(sample), "wb") as wav:
                wav.setparams((1, 2, RATE, 0, "NONE", ""))
                wav.writeframes(window)
            enc, dec = decode(sample)
        cached = (start, window, enc, dec) if recover and not commit and not offset else None
        # Don't start a second long draft just as a full window finishes.
        # Boundary detection and the stop signal always bypass this cooldown.
        if recover and commit:
            next_draft = time.monotonic() + 3
        text = dec["transcript_text"].strip()
        if commit:
            if not text or dec["stop"] != "eos":
                raise ValueError("Uncertain segment")
            # A premature EOS can look valid even when a long speech window
            # produced just a few words. Recheck via the original WAV instead
            # of delivering an apparently complete but sparse English note.
            if recover and frames >= 10 * RATE:
                # A long nonterminal split deserves extra scrutiny. A slow
                # speaker may incur a batch retry, never a discarded recording.
                minimum_wps = 1.25 if frames < len(pcm) // 2 else 0.5
                if len(text.split()) < minimum_wps * frames / RATE:
                    raise ValueError("Sparse local transcript")
            parts.append(dict(source_frame_start=start, source_frame_consumed_end=start+frames,
                              encoder=enc, decoder=dec))
            start += frames
            previous = 0
            if final and frames == len(pcm)//2 and frames < LIMIT:
                break
        else:
            previous = frames
        if text:
            atomic(work/"preview.json", dict(text=text, through=(start+previous)/RATE, stable=commit))
    with wave.open(str(audio)) as wav:
        if not parts or start != wav.getnframes():
            raise ValueError("Incomplete capture")
    return dict(schema="linuxutilities.cke.live.v1", status="pass", source_frames=start,
                segments=parts, decoder=dict(transcript_text=" ".join(
                    p["decoder"]["transcript_text"].strip() for p in parts),window_count=len(parts)))


def draft_tail(previous, current):
    """Join overlapping display windows only. Never feed this to delivery."""
    import re
    left, right = previous.split(), current.split()
    if not right:
        return previous
    def tokens(words):
        return [re.sub(r"[^\w]", "", word.casefold()) for word in words]
    a, b = tokens(left), tokens(right)
    # Anchor on the longest shared phrase, allowing revised punctuation.
    from difflib import SequenceMatcher
    match = SequenceMatcher(None, a, b, autojunk=False).find_longest_match()
    if match.size >= 2 and match.a >= match.b:
        joined = left[:match.a] + right[match.b:]
    else:
        joined = right
    return " ".join(joined[-80:])


def full_recording(audio, work, decode, finished):
    """Keep drafting independently of pauses. Decide the final path only at EOF."""
    import numpy as np
    from voice_agent import decoder_loop
    through = 0
    tail = ""
    while not finished():
        try:
            # Allow space for the WAV header. read_pcm parses the real offset.
            approx = max(0, (audio.stat().st_size - 4096) // 2)
        except FileNotFoundError:
            approx = 0
        interval = 3 * RATE if through else RATE * 6 // 5
        if approx < through + interval:
            time.sleep(.06)
            continue
        start = max(0, approx - 12 * RATE)
        pcm = read_pcm(audio, start, False)
        end = start + len(pcm) // 2
        if not pcm or end < through + interval:
            time.sleep(.06)
            continue
        new = np.frombuffer(pcm, "<i2")[max(0, through-start):].astype(float)
        through = end
        if np.max(np.abs(new)) < 55:
            continue
        if finished():
            break
        sample = work/"window.wav"
        with wave.open(str(sample), "wb") as wav:
            wav.setparams((1, 2, RATE, 0, "NONE", ""))
            wav.writeframes(pcm)
        _, dec = decode(sample)
        words = dec["transcript_text"].strip()
        # A premature EOS can collapse a long draft into one word. Keep
        # the existing display until the next usable hypothesis arrives.
        if not words or dec.get("stop") != "eos" or decoder_loop(words):
            continue
        if tail and len(pcm) >= 16 * RATE and len(words.split()) < 4:
            continue
        tail = draft_tail(tail, words)
        atomic(work/"preview.json", dict(text=tail, through=end/RATE, stable=False))

    with wave.open(str(audio)) as wav:
        if wav.getnframes() >= LIMIT:
            # The caller runs the canonical full-file decoder, including
            # timestamp seeking for long notes and stalled-window retries.
            return None
    return stream(audio, work, decode, lambda: True, recover=True)


def worker(cke, run, audio, work, model="", revision=""):
    stopped = False
    def finished():
        nonlocal stopped
        if not stopped and select.select([sys.stdin], [], [], 0)[0]:
            if sys.stdin.readline() != "finish\n":
                raise EOFError("Recording cancelled")
            stopped = True
        return stopped
    if model.startswith("native:"):
        import voice_native
        def cancel(*_):
            raise EOFError("Recording cancelled")
        signal.signal(signal.SIGTERM, cancel)
        result = voice_native.live_transcribe(model.split(":", 1)[1], revision, audio, work, finished)
        atomic(work/"complete.json", result)
        return
    if model.startswith("local:"):
        import voice_models
        key = model.split(":", 1)[1]
        result = stream(audio, work, lambda path: voice_models.decode(path, key),
                        finished, fast=key in ("parakeet", "cohere-nano"))
        result["model"] = voice_models.NAMES[key]
        atomic(work/"complete.json", result)
        return
    if model.startswith("http:"):
        import voice_http
        port, instance = model.split(":", 2)[1:]
        result = stream(audio, work, lambda path: voice_http.decode(path, port, instance, revision), finished)
        result["model"] = revision or "CKE server"
        atomic(work/"complete.json", result)
        return
    if model:
        import voice_ryzen
        result = stream(audio, work, lambda path: voice_ryzen.decode(path, model, revision),
                        finished, fast=model in ("m", "p"))
        result["model"] = voice_ryzen.MODELS[model]
        atomic(work/"complete.json", result)
        return
    from voice_warm import decoder
    with decoder(cke, run, work) as decode:
        if os.environ.get("VOICE_FULL_FINAL", "1") == "0":
            result = stream(audio, work, decode, finished, recover=True)
        else:
            result = full_recording(audio, work, decode, finished)
            if result is None:
                (work/"full-final").touch()
                return
        atomic(work/"complete.json", result)


# Persist only fixed categories. Worker exceptions may include private text.
FAILURES = {
    "No safe speech boundary": "no_safe_boundary",
    "No speech detected": "no_speech",
    "Empty native transcript": "empty_native_transcript",
    "Sparse local transcript": "sparse_transcript",
    "Uncertain segment": "uncertain_segment",
    "Incomplete capture": "incomplete_capture",
    "Truncated audio": "truncated_audio",
}


class LiveNote:
    """Keep the terminal and audio recorder responsive even if inference stalls."""
    def __init__(self, cke, run, audio, model="", revision=""):
        self.temp = tempfile.TemporaryDirectory(prefix="voice-live-", dir=audio.parent)
        self.work = Path(self.temp.name)
        self.process = None
        self.last = None
        self.preview = ""
        self.native = model.startswith("native:")
        self.extended = model.startswith(("http:", "local:", "native:"))
        try:
            self.process = subprocess.Popen(
                [sys.executable if self.extended else str(cke/".venv/bin/python"), str(Path(__file__).resolve()), str(cke.resolve()),
                 str(run.resolve()), str(audio.resolve()), str(self.work.resolve()), model, revision],
                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True)
        except OSError:
            pass

    def line(self):
        if self.process is None or self.process.poll() is not None:
            if self.native:
                return "Native stream interrupted. Recording will be saved."
            return "Live preview unavailable. Full transcription on stop."
        try:
            p = self.work/"preview.json"
            stamp = p.stat().st_mtime_ns
            if self.last != stamp:
                obj = json.loads(p.read_text())
                text = " ".join(obj["text"].split())
                label = "Segment" if obj["stable"] else "Draft"
                text = "".join(c for c in text if c.isprintable())
                if len(text) > 165:
                    text = "…" + text[-160:].partition(" ")[2]
                self.preview = f"{label} {obj['through']:.1f}s  " + text
                self.last = stamp
        except (OSError, ValueError, KeyError):
            pass
        return self.preview or "Live · listening…"

    def finish(self, report):
        from voice_agent import decoder_loop
        self.failure_reason = "worker_unavailable"
        if self.process is None:
            return None
        try:
            self.process.communicate(input=b"finish\n", timeout=220 if self.extended else 18)
            if self.process.returncode:
                self.failure_reason = "worker_exit_" + str(self.process.returncode)
                try:
                    reason = (self.work/"failure.txt").read_text()
                    if reason in FAILURES.values():
                        self.failure_reason = reason
                except (OSError, UnicodeError):
                    pass
                return None
            if (self.work/"full-final").is_file():
                self.failure_reason = None
                self.full_final = True
                return None
            result = json.loads((self.work/"complete.json").read_text())
            text = result["decoder"]["transcript_text"].strip()
            if decoder_loop(text):
                self.failure_reason = "repeated_phrase"
                return None
            if text:
                self.failure_reason = None
                atomic(report, result)
                return text
            self.failure_reason = "empty_result"
        except subprocess.TimeoutExpired:
            self.failure_reason = "timeout"
        except (OSError, ValueError, KeyError):
            self.failure_reason = "invalid_result"
        return None

    def close(self):
        if self.process is not None and self.process.poll() is None:
            try:
                os.killpg(self.process.pid, signal.SIGTERM)
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                os.killpg(self.process.pid, signal.SIGKILL)
                self.process.wait()
            except ProcessLookupError:
                pass
        if self.process and self.process.stdin:
            self.process.stdin.close()
        self.temp.cleanup()


if __name__ == "__main__":
    try:
        worker(*map(Path, sys.argv[1:5]), *sys.argv[5:])
    except ValueError as exc:
        reason = FAILURES.get(str(exc))
        if reason:
            (Path(sys.argv[4])/"failure.txt").write_text(reason)
        raise
