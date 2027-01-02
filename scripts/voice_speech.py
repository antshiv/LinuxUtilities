"""Build and supervise CKE's speech services from the user's private checkout."""
import json
import os
from pathlib import Path
import signal
import socket
import subprocess as sp
import tempfile
import time
import uuid

import voice_http
import voice_models
from voice_kokoro import prepare_tts as prepare_tts, tts_ready as tts_ready

HOME = voice_models.HOME
CKE = HOME/"cke"
TTS = HOME/"tts/bin/python"
MODEL = HOME/"kokoro"
BUILD = HOME/"built"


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
