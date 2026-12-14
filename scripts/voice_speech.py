"""Build and supervise CKE's speech services from the user's private checkout."""
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess as sp
import sys
import tempfile
import time
import uuid

import voice_http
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


def prepare_tts():
    if tts_ready():
        return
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


def speak(host, port, text, output):
    from cke_summary_reader import play_live, play_stream, request_speech, assemble_wav
    text = text.strip()
    if not text:
        raise ValueError("Provide a nonempty sentence")
    os.environ["LINUXUTILS_KOKORO_SSH_HOST"] = host or ""
    os.environ["LINUXUTILS_KOKORO_URL"] = f"http://127.0.0.1:{port}/audio/speech"
    ident = "voice-" + uuid.uuid4().hex
    if output is None:
        play_live(text, ident, lambda: None)
        return
    lines = request_speech(text, ident).splitlines(keepends=True)
    play_stream(lines, text, ident, lambda pcm: None)
    with tempfile.TemporaryDirectory(dir=output.parent) as work:
        wav = Path(work)/"voice.wav"
        assemble_wav([json.loads(line) for line in lines], wav)
        os.link(wav, output)


def serve(catalog, port, speech_port=None, desktop=False):
    def stop(signum, frame):
        raise SystemExit(128+signum)
    env = dict(os.environ)
    env.setdefault("CK_NUM_THREADS", "4")
    env.setdefault("OMP_NUM_THREADS", env["CK_NUM_THREADS"])
    env["OPENBLAS_NUM_THREADS"] = "1"
    for number in (port, speech_port):
        if number:
            with socket.socket() as check:
                check.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                check.bind(("127.0.0.1", number))
    shortcut = intro = None
    children = []
    def start(*command):
        if desktop:
            with (HOME/f"server-{port}.log").open("a") as log:
                children.append(sp.Popen(command, cwd=CKE, env=env, stdout=log, stderr=sp.STDOUT))
        else:
            children.append(sp.Popen(command, cwd=CKE, env=env))
    with tempfile.TemporaryDirectory(dir=HOME) as work:
        path = Path(work)/"catalog.json"
        path.write_text(json.dumps(catalog))
        previous = signal.signal(signal.SIGTERM, stop)
        try:
            if desktop:
                print(f"  Starting speech server   ·   {HOME}/server-{port}.log", flush=True)
            start(CKE/".venv/bin/python", "-m", "server.asr_http", "--catalog", path, "--port", str(port))
            if speech_port:
                start(TTS, "-m", "server.kokoro_http", "--config", MODEL/"config.json",
                      "--bundle-dir", BUILD/"bundle", "--port", str(speech_port))
            warmed = False
            deadline = time.monotonic()+150
            while all(p.poll() is None for p in children):
                if deadline:
                    if time.monotonic() > deadline:
                        raise ValueError("Speech startup timed out. Check the CKE log above.")
                    try:
                        voice_http.health(port)
                        if speech_port:
                            # Kokoro constructs its first native worker lazily.
                            status = voice_http.request(speech_port, "/health")
                            if not warmed:
                                speak(None, speech_port, "Ready.", Path(work)/"ready.wav")
                                warmed = True
                            if not status.get("ready"):
                                raise ConnectionError("Kokoro loading")
                    except OSError:
                        time.sleep(.25)
                        continue
                    print("ASR ready on loopback", port, "·", ", ".join(catalog["models"]), flush=True)
                    if speech_port:
                        print("Kokoro ready on loopback", speech_port, flush=True)
                    if desktop:
                        from voice_shortcut import Shortcut
                        try:
                            shortcut = Shortcut(port, catalog["default"])
                        except ValueError as exc:
                            print(exc, flush=True)
                        else:
                            print("\n  \033[1;32m● Ready\033[0m   Super+V in Terminator   ·   Ctrl+C here to stop\n"
                                  "  Opening a practice note. The microphone waits for Enter.\n", flush=True)
                        start_welcome = ["terminator", "-T", "CKE Voice", "-x", "/usr/bin/python3",
                                         str(Path(__file__).with_name("voice_shortcut.py")), str(port),
                                         catalog["default"], "bound" if shortcut else "manual"]
                        intro = sp.Popen(start_welcome)
                    deadline = None
                if desktop and not deadline and intro is not None and intro.poll() is not None:
                    if intro.returncode:
                        print("Open Terminator and use Super+V or cke-voice note.", flush=True)
                    intro = None
                if shortcut:
                    shortcut.poll()
                time.sleep(.04 if shortcut else .25)
            raise ValueError("A CKE service exited. Check its log and port availability.")
        finally:
            signal.signal(signal.SIGTERM, previous)
            if shortcut:
                shortcut.close()
            for process in children:
                if process.poll() is None:
                    process.terminate()
            for process in children:
                try:
                    process.wait(timeout=12)
                except sp.TimeoutExpired:
                    process.kill()
                    process.wait()



def demo(host, speech_port, local, model, output):
    """Use a synthetic sentence to exercise both services without opening the microphone."""
    sentence = "The blue train arrives at noon."
    instance, label, key = voice_http.describe(local, model)
    with tempfile.TemporaryDirectory() as d:
        speech, clip = Path(d)/"speech.wav", Path(d)/"input.wav"
        speak(host, speech_port, sentence, speech)
        sp.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", speech, "-ac", "1", "-ar", "16000",
                "-c:a", "pcm_s16le", clip], check=True)
        enc, result = voice_http.decode(clip, local, instance, key)
        text = result["transcript_text"]
        print("Kokoro   ", sentence)
        print(label, text, f"({enc['seconds']} s)")
        if output:
            with output.open("xb") as fp:
                fp.write(speech.read_bytes())
            print(output.resolve())
        if not all(word in text.lower().split() for word in ("blue", "train")):
            raise ValueError("Check the transcript. The expected words were missing.")
