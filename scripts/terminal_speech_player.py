"""Terminal playback of the already checked Kokoro WAV."""

from array import array
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import wave


PLAYER_SCRIPT = Path(__file__).with_name("summary_player.lua")


def waveform(path, columns):
    """Return one normalized PCM peak per time bin in playback order."""
    peaks = []
    with wave.open(str(path), "rb") as wav:
        if wav.getnchannels() != 1 or wav.getsampwidth() != 2:
            raise ValueError("Expected a mono PCM16 summary")
        frames = wav.getnframes()
        if not frames:
            raise ValueError("The summary WAV is empty")
        columns = min(frames, columns)
        for i in range(columns):
            end = (i + 1) * frames // columns
            data = array("h", wav.readframes(end - wav.tell()))
            if sys.byteorder == "big":
                data.byteswap()
            if not data:
                raise ValueError("Truncated summary WAV")
            peaks.append(max(max(data), -min(data)))
    highest = max(peaks) or 1
    return "".join(str(round(7 * math.sqrt(peak / highest))) for peak in peaks)


def play_audio(path, speed):
    interactive = sys.stdin.isatty() and sys.stdout.isatty()
    mpv = shutil.which("mpv")
    if not mpv:
        if speed != 1:
            raise ValueError("Install mpv for adjustable speech speed")
        if interactive:
            print("Basic playback with pw-play. Install mpv for interactive controls.", flush=True)
        subprocess.run(["pw-play", str(path)], check=True)
        return
    command = [mpv, "--no-config", "--load-scripts=no", "--no-video", "--audio-display=no",
               "--audio-pitch-correction=yes", f"--speed={speed}"]
    if interactive:
        width = max(8, min(48, shutil.get_terminal_size().columns - 34))
        peaks = waveform(path, width)
        print("Space pause/play   ←/→ seek 5s   [/] speed   0 normal speed", flush=True)
        print("Home replay   ↑/↓ volume   m mute   q close", flush=True)
        command += ["--keep-open=always", "--term-osd=force", "--no-input-default-bindings",
                    f"--script={PLAYER_SCRIPT}", f"--script-opts=summary_player-peaks={peaks}"]
    else:
        command += ["--no-terminal"]
    subprocess.run([*command, "--", os.fspath(path)], check=True)
