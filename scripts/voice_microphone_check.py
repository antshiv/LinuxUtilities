#!/usr/bin/env python3
"""Record and replay a short microphone check without contacting an agent."""

import array
import math
import subprocess
import tempfile
import time
import wave
from pathlib import Path


def inspect_wav(path: Path):
    with wave.open(str(path), "rb") as wav:
        if wav.getnchannels() != 1 or wav.getsampwidth() != 2 or wav.getframerate() != 16000:
            raise RuntimeError("Recorder returned unexpected audio format")
        samples = array.array("h")
        samples.frombytes(wav.readframes(wav.getnframes()))
    if not samples:
        raise RuntimeError("Recorder returned no audio")
    return len(samples) / 16000, math.sqrt(sum(sample * sample for sample in samples) / len(samples))


def main():
    print("Microphone check. No audio or text is sent to an agent.", flush=True)
    input("Press Enter, speak for four seconds, then listen to the playback. ")
    with tempfile.TemporaryDirectory(prefix="linuxutils-mic-") as directory:
        path = Path(directory) / "check.wav"
        command = ["pw-record", "--rate", "16000", "--channels", "1", "--format", "s16", str(path)]
        try:
            recorder = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            try:
                time.sleep(4)
            finally:
                recorder.terminate()
                try:
                    recorder.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    recorder.kill()
                    recorder.communicate()
            duration, rms = inspect_wav(path)
        except (OSError, RuntimeError, EOFError, wave.Error) as exc:
            print(f"Microphone check failed: {exc}")
            return 1
        print(f"Captured {duration:.1f} seconds; RMS level {rms:.0f}/32768.", flush=True)
        if rms < 20:
            print("Very low signal: check the selected microphone and mute switch.", flush=True)
        try:
            subprocess.run(["pw-play", str(path)], check=True, timeout=15)
        except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            print(f"Playback failed: {exc}")
            return 1
    print("Check complete. Recording deleted.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
