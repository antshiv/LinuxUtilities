"""Short Kokoro prompts for controller navigation and transcript review."""
import fcntl
import hashlib
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import wave
from contextlib import contextmanager
from array import array

from cke_summary_reader import make_reader


DIGITS = "Zero One Two Three Four Five Six Seven Eight Nine".split()
BANK = [word + "." for word in [
    "Window", "Shell", "Terminal", "SSH", "Codex", "Qwen", *DIGITS, "Next tab",
    "Previous tab", "Choose a terminal window", "Next workspace", "Previous workspace", "Selected",
]]


def cached_path(text):
    root = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "linuxutilities/kokoro-cues"
    return root / (hashlib.sha256(text.encode()).hexdigest() + ".wav")


def audio(text, stage, cache=False):
    if cache:
        saved = cached_path(text)
        root = saved.parent
        root.mkdir(parents=True, mode=0o700, exist_ok=True)
        if saved.is_file():
            return saved
    source = stage/"cue.txt"
    source.write_text(text, encoding="utf-8")
    reader = make_reader(source, stage, "Controller")
    wav = reader[0].with_suffix("").with_suffix(".wav")
    if cache:
        # stage and cache can reside on different file systems.
        import shutil
        with tempfile.NamedTemporaryFile(dir=root, delete=False) as out:
            with wav.open("rb") as src:
                shutil.copyfileobj(src, out)
        os.replace(out.name, saved)
        return saved
    return wav


def say(text):
    print(text, flush=True)
    with tempfile.TemporaryDirectory(prefix="controller-cue-") as folder:
        wav = audio(text, Path(folder))
        subprocess.run(["pw-play", str(wav)], check=True)


def start_cue_preparation():
    if any(not cached_path(word).is_file() for word in BANK):
        print("Preparing the Kokoro navigation voice in the background.", flush=True)
        subprocess.Popen([sys.executable, __file__, "--prepare"], start_new_session=True)


def prepare():
    root = cached_path(BANK[0]).parent
    root.mkdir(parents=True, mode=0o700, exist_ok=True)
    with (root / ".prepare.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        for phrase in BANK:
            with tempfile.TemporaryDirectory(prefix="controller-word-") as stage:
                audio(phrase, Path(stage), cache=True)


def navigation_audio(text, stage):
    full = cached_path(text)
    if full.is_file():
        return full
    match = re.fullmatch(
        r"(?:(Next tab|Previous tab|Selected)\. )?Window (\d+), Shell (\d+)\. (terminal|codex|qwen|ssh)\.",
        text, re.IGNORECASE)
    if not match:
        return None
    tab, window, shell, agent = match.groups()
    words = ([tab.capitalize()] if tab else []) + [
        "Window", *(DIGITS[int(d)] for d in window),
        "Shell", *(DIGITS[int(d)] for d in shell), "SSH" if agent.lower() == "ssh" else agent.capitalize(),
    ]
    fragments = [cached_path(word + ".") for word in words]
    if not all(fragment.is_file() for fragment in fragments):
        return None
    output = stage / "navigation.wav"
    with wave.open(str(output), "wb") as dest:
        for fragment in fragments:
            with wave.open(str(fragment), "rb") as src:
                if not dest.getnframes():
                    dest.setparams(src.getparams())
                if src.getparams()[:3] != dest.getparams()[:3]:
                    raise ValueError("Navigation voice clips have incompatible audio formats")
                # Kokoro pads each single word with silence. Keep a short
                # margin around speech when joining its mono PCM16 clips.
                samples = array("h", src.readframes(src.getnframes()))
                if sys.byteorder != "little":
                    samples.byteswap()
                def onset(sequence):
                    return next((i for i, sample in enumerate(sequence) if abs(sample) > 100), 0)
                margin = src.getframerate() // 20
                first = max(0, onset(samples) - margin)
                last = len(samples) - max(0, onset(reversed(samples)) - margin)
                clip = samples[first:last]
                if sys.byteorder != "little":
                    clip.byteswap()
                dest.writeframesraw(clip.tobytes())
    return output


@contextmanager
def navigation_cue(text):
    """Interrupt local playback immediately on the next controller action."""
    print(text, flush=True)
    with tempfile.TemporaryDirectory(prefix="controller-nav-") as folder:
        worker = subprocess.Popen([sys.executable, __file__, folder, text], start_new_session=True)
        try:
            yield
        finally:
            if worker.poll() is None:
                try:
                    os.killpg(worker.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                worker.wait()


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--prepare"]:
            prepare()
        else:
            wav = navigation_audio(sys.argv[2], Path(sys.argv[1]))
            if wav:
                os.execlp("pw-play", "pw-play", str(wav))
    except (OSError, ValueError, wave.Error, subprocess.SubprocessError) as error:
        sys.exit(f"Kokoro navigation cue unavailable: {error}")
