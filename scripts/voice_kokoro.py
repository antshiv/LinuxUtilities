"""Build and supervise CKE's speech services from the user's private checkout."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
import uuid

import cke_source
import voice_models

HOME = voice_models.HOME
CKE = HOME/"cke"
TTS = HOME/"tts/bin/python"
MODEL = HOME/"kokoro"
BUILD = HOME/"built"


def tts_ready():
    return (TTS.is_file() and (MODEL/"config.json").is_file()
            and (BUILD/"bundle/native-kokoro-dispatch").is_file()
            and (BUILD/"bundle/64/generated.so").is_file() and (BUILD/"checked").is_file())


def prepare_tts(build_tools=False):
    if tts_ready():
        return
    cke_source.require_build_tools("kokoro", build_tools)
    flags = Path("/proc/cpuinfo").read_text().split()
    if not all(flag in flags for flag in ("avx2", "fma")):
        raise ValueError("The CKE Kokoro CPU build needs AVX2 and FMA")
    if not TTS.exists():
        python = sys.executable if (3, 11) <= sys.version_info[:2] <= (3, 13) else next(
            (exe for exe in ("python3.12", "python3.11", "python3.13") if shutil.which(exe)), None)
        if python is None:
            raise ValueError("Install Python 3.11 to 3.13 with venv support for Kokoro")
        sp.run([python, "-m", "venv", HOME/"tts"], check=True)
    pin = json.loads((CKE/"version/v8/tts/reference/kokoro_v1_reference.json").read_text())
    def pip(*args):
        sp.run([TTS, "-m", "pip", "install", "--timeout", "120", "--no-cache-dir", *args], check=True)
    pip("--index-url", "https://download.pytorch.org/whl/cpu", "torch==2.8.0+cpu")
    # The PyPI releases have the same version numbers but different frontend files.
    refs = pin["reference_code"]
    pip("kokoro @ git+https://github.com/hexgrad/kokoro.git@" + refs["kokoro"],
        "misaki[en] @ git+https://github.com/hexgrad/misaki.git@" + refs["misaki"],
        "espeakng-loader==0.2.4", "transformers==4.57.3", "spacy==3.8.18",
        "soundfile", "numpy", "gguf", "fastapi", "uvicorn",
        "https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl")
    env = dict(os.environ, HF_HUB_DISABLE_XET="1", HF_HUB_DOWNLOAD_TIMEOUT="120",
               OMP_NUM_THREADS="4", OPENBLAS_NUM_THREADS="1", KOKORO_DIR=str(MODEL),
               PATH=str(TTS.parent)+os.pathsep+os.environ["PATH"])
    sp.run([TTS, "-c", "from huggingface_hub import snapshot_download;import sys,json;"
            "m=json.loads(sys.argv[1]);snapshot_download(m['repository'], revision=m['revision'],"
            "allow_patterns=m['files'],local_dir=sys.argv[2])", json.dumps(pin["model"]), MODEL],
           env=env, check=True)
    lexicon = sp.check_output([TTS, "-c", "from pathlib import Path;import misaki;"
                               "print(Path(misaki.__file__).parent/'data/us_gold.json')"], text=True).strip()
    with tempfile.TemporaryDirectory(dir=HOME) as work:
        env.update(OUT=work, US_GOLD=lexicon)
        sp.run(["sh", "version/v8/examples/kokoro_linux/build-model.sh"], cwd=CKE, env=env, check=True)
        sp.run([TTS, "-c", "from version.v8.tts.prepare_kokoro_accessibility_text import prepare;"
                "from pathlib import Path; import sys; prepare('Ready.', Path(sys.argv[1]), Path(sys.argv[2]))",
                MODEL/"config.json", Path(work)/"bundle"], cwd=CKE, env=env, check=True)
        BUILD.mkdir(exist_ok=True)
        if (BUILD/"bundle").exists():
            (BUILD/"bundle").rename(BUILD/("old-"+uuid.uuid4().hex))
        (Path(work)/"bundle").rename(BUILD/"bundle")
        (BUILD/"checked").write_text(pin["model"]["revision"])


def install(build_tools=False):
    import fcntl
    if not (CKE/"server/kokoro_http.py").is_file():
        raise ValueError(f"Update {CKE} to include server/kokoro_http.py and retry")
    with (HOME/".setup.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        prepare_tts(build_tools)
        if not tts_ready():
            raise ValueError("Kokoro build incomplete. Check the model build log.")


def check():
    import time
    from voice_http import request
    from cke_summary_reader import request_speech, assemble_wav
    os.environ["LINUXUTILS_KOKORO_SSH_HOST"] = ""
    os.environ["LINUXUTILS_KOKORO_URL"] = "http://127.0.0.1:8111/audio/speech"
    for attempt in range(60):
        try:
            request(8111, "/health")
            break
        except OSError:
            time.sleep(1)
    else:
        raise ValueError("No local Kokoro service. Check journalctl --user -u cke-kokoro")
    ident = "install-" + uuid.uuid4().hex
    records = [json.loads(line) for line in request_speech("Ready.",ident).splitlines() if line.strip()]
    if (len(records)<3 or records[0].get("type")!="started" or records[-1].get("type")!="complete"
            or any(row.get("id")!=ident for row in records)):
        raise ValueError("Kokoro failed the test phrase")
    with tempfile.TemporaryDirectory() as output:
        assemble_wav(records, Path(output)/"ready.wav")
    print("Local Kokoro returned verified audio.")


if __name__ == "__main__":
    try:
        if sys.argv[1:] in (["setup"], ["setup", "--build-tools"]):
            install("--build-tools" in sys.argv)
        elif sys.argv[1:] == ["check"]:
            check()
        elif sys.argv[1:] == ["serve"]:
            os.chdir(CKE)
            os.execv(TTS, [str(TTS), "-m", "server.kokoro_http", "--config", str(MODEL/"config.json"),
                           "--bundle-dir", str(BUILD/"bundle"), "--port", "8111"])
        else:
            sys.exit("Expected setup, serve or check")
    except (OSError, ValueError, sp.CalledProcessError) as exc:
        sys.exit(f"Kokoro setup failed: {exc}")
