"""Exercise the four CKE voice paths on a known, non-dictation fixture."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from voice_live import LiveNote, atomic
from voice_ryzen import MODELS

base = Path.home()/".local/share/voice-cke"
fixture = base/"zaya-sample.wav"
expected = "Two programs read the same question. Both predict a new line. Does that prove the programs agree?"


def verify(rev):
    if not re.fullmatch("[0-9a-f]{40}", rev):
        raise ValueError("Invalid CKE revision")
    if hashlib.sha256(fixture.read_bytes()).hexdigest() != "6ecf5d2d5ead266ed405e5583ffd4ec4193cd431570003e3271d0bf0f6923fe2":
        raise ValueError("Expected the Zaya test recording")
    root = base/rev
    timings = {}
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        report = Path(tmp)/"asr.json"
        for key, name in {"": "Whisper Base", **MODELS}.items():
            start = time.monotonic()
            live = LiveNote(root, root, fixture, key, rev)
            try:
                while time.monotonic()-start < 60 and live.line().startswith("Live ·"):
                    time.sleep(.1)
                if not live.line().startswith("Draft ") or live.finish(report) != expected:
                    raise RuntimeError(f"{name} failed preview or transcript check")
                if json.loads(report.read_text())["source_frames"] != 108800:
                    raise RuntimeError(f"Incomplete audio for {name}")
            finally:
                live.close()
            timings[name] = round(time.monotonic()-start, 2)
            print(name, timings[name], "seconds for preview and final", flush=True)
        subprocess.run([root/".venv/bin/python", root/"version/v8/scripts/run_whisper_v8.py",
                        "run", "--encoder-run-dir", root/"encoder", "--decoder-run-dir", root/"decoder",
                        "--wav", fixture, "--language", "en", "--task", "transcribe", "--max-tokens",
                        "224", "--output", report], check=True, timeout=90)
        if json.loads(report.read_text())["decoder"]["transcript_text"].strip() != expected:
            raise RuntimeError("Whisper batch mismatch")
        atomic(root/"verified.json", dict(revision=rev, preview_and_final_seconds=timings))
        link = Path(tmp)/"verified"
        link.symlink_to(root)
        os.replace(link, base/"current")
        print("Active CKE engine", rev)


if __name__ == "__main__":
    import sys
    verify(sys.argv[1])
