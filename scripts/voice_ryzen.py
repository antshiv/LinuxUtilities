"""Explicit opt-in CKE ASR over SSH. Only one mono WAV is sent per call."""
import json
from pathlib import Path
import shlex
import subprocess
import sys
import time
import wave

REQUEST_TIMEOUT = 65
MODELS = {"m": "Cohere Transcribe 2 Nano", "c": "Cohere Transcribe 2 2B", "p": "Parakeet"}

def remote(key, revision):
    import os
    import resource
    import tempfile
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    home = Path.home()
    base = home/".local/share/voice-cke"
    candidate = base/revision if revision else None
    os.environ.update(CK_NUM_THREADS="12", OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="12",
                      CK_SLEEF_LIBRARY=str(base/"usr/lib/x86_64-linux-gnu/libsleef.so.3"))
    with tempfile.TemporaryDirectory(dir="/dev/shm") as folder:
        wav = Path(folder)/"clip.wav"
        wav.write_bytes(sys.stdin.buffer.read(900000))
        if key == "p":
            root = candidate or Path("/data/cke/asr-private-benchmark-20261210")
            run = root/("parakeet" if candidate else "parakeet-runtime")
            os.environ["LD_LIBRARY_PATH"] = str(run)
            raw = subprocess.check_output([root/"parakeet-transcribe", run/"libmodel.so",
                                           run/"weights.bump", run/"weights_manifest.map", wav],
                                          cwd=folder, timeout=55)
            obj = json.loads(raw)
            frames = obj["input_frames"]
        else:
            size, weights = {"m": ("nano", "generated-e2e-20261210"),
                             "c": ("2b", "2b-conversion")}[key]
            runs = Path("/data/cke/runs")
            script = candidate/"version/v8/scripts/run_cohere_asr_v2_generated_long_v8.py" if candidate else base/"1e4b409aa/version/v8/scripts/run_cohere_asr_v2_generated_long_v8.py"
            report = Path(folder)/"report.json"
            subprocess.run([home/"Workspace/C-Kernel-Engine/.venv/bin/python", script,
                            "--runtime-dir", candidate/size if candidate else runs/"cohere-asr-v2-kv-20261211"/size,
                            "--weights", runs/("cohere-asr-v2-"+weights)/"weights.bump",
                            "--kv-cache", "--audio", wav, "--output", report],
                           stdout=subprocess.DEVNULL, cwd=folder, check=True, timeout=55)
            obj = json.loads(report.read_text())
            frames = obj["covered_samples"]
            if not obj["chunks"] or not all(c["eos_reached"] for c in obj["chunks"]):
                raise ValueError("Incomplete decode")
        print(json.dumps(dict(status=obj["status"], frames=frames, text=obj["transcript"])))


def decode(path, key, revision=""):
    if revision and (len(revision) != 40 or not all(c in "0123456789abcdef" for c in revision)):
        raise ValueError("Invalid engine revision")
    if key not in MODELS:
        raise ValueError("Unknown Ryzen model")
    with wave.open(str(path)) as f:
        frames = f.getnframes()
        if f.getparams()[:3] != (1, 2, 16000) or not 0 < frames <= 28*16000:
            raise ValueError("Expected a 16 kHz mono preview window")
    program = Path(__file__).read_text() + "\nremote(" + repr(key) + ", " + repr(revision) + ")"
    start = time.monotonic()
    data = subprocess.check_output(
        ["ssh", "-T", "-oBatchMode=yes", "-oConnectTimeout=4", "-oClearAllForwardings=yes",
         "ryzen", "python3 -c " + shlex.quote(program)], input=path.read_bytes(), timeout=REQUEST_TIMEOUT)
    result = json.loads(data)
    if result["status"] != "pass" or result["frames"] != frames:
        raise ValueError("Incomplete Ryzen transcription")
    return (dict(model=MODELS[key], engine_revision=revision or "legacy", host="ryzen", seconds=round(time.monotonic()-start, 3)),
            dict(transcript_text=result["text"], stop="eos"))
