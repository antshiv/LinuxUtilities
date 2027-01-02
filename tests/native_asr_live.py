#!/usr/bin/env python3
"""Opt-in test driver for an installed native worker. No model builds or downloads."""
import argparse
import hashlib
import http.client
import json
from pathlib import Path
import re
import subprocess
import time
import wave

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "tests/asr"


def ctl(*args):
    return subprocess.check_output([ROOT / "linuxutilities", "asr", *args], text=True).strip()


def request(port, path, payload=None, ident="test", status=200):
    # Direct loopback only. Ignore proxy settings, reject redirects.
    client = http.client.HTTPConnection("127.0.0.1", port, timeout=180)
    try:
        client.request("GET" if payload is None else "POST", path, payload,
                       {"Content-Type": "audio/wav", "X-CKE-Request-ID": ident})
        response = client.getresponse()
        data = json.load(response)
        if response.status != status:
            raise RuntimeError(f"{path} returned {response.status}, expected {status}")
        if status == 200 and payload is not None:
            if response.getheader("X-CKE-Request-ID") != ident or data.get("id") != ident:
                raise RuntimeError("request identity mismatch")
            if not data.get("complete") or not data.get("stop") or not data["text"].strip():
                raise RuntimeError("incomplete or empty output")
        return data
    finally:
        client.close()


def errors(reference, actual):
    def words(text):
        return re.findall(r"\w+(?:'\w+)?", text.casefold().replace("’", "'"))
    a, b = words(reference), words(actual)
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row = row, [i]
        for j, y in enumerate(b, 1):
            row.append(min(row[-1]+1, prev[j]+1, prev[j-1]+(x != y)))
    return row[-1] / len(a)


def paced(name, clip, expected):
    """Run the actual overlay child with a WAV growing at microphone speed."""
    import sys
    import tempfile
    sys.path.insert(0, str(ROOT / "scripts"))
    from voice_live import LiveNote
    import voice_native

    binding = voice_native.live_binding(name)
    if not binding:
        raise RuntimeError("Worker does not advertise live PCM dictation")
    with tempfile.TemporaryDirectory() as tmp, wave.open(str(clip)) as src:
        path = Path(tmp) / "capture.wav"
        if (src.getframerate(), src.getnchannels(), src.getsampwidth()) != (16000, 1, 2):
            raise ValueError("Expected mono PCM16 at 16 kHz")
        note = LiveNote(ROOT, ROOT, path, "native:" + name, binding)
        try:
            first = None
            with wave.open(str(path), 'wb') as out:
                out.setparams(src.getparams())
                start = time.monotonic()
                while buf := src.readframes(640):
                    time.sleep(max(0, start + src.tell()/16000 - time.monotonic()))
                    out.writeframes(buf)
                    if first is None and (note.work / "preview.json").exists():
                        first = time.monotonic() - start
            stop = time.monotonic()
            report = Path(tmp) / "result.json"
            final = note.finish(report)
            delay = time.monotonic() - stop
            if not final or final != expected.strip() or first is None:
                raise RuntimeError("No live preview or live and batch results differ")
            metadata = json.loads(report.read_text())
            if metadata["pcm_frames"] != src.getnframes():
                raise RuntimeError("Missing or repeated frames")
            return dict(frames=metadata["pcm_frames"], first_preview_s=first, stop_to_final_s=delay,
                        pcm_requests=json.loads(report.read_text())["pcm_chunks"])
        finally:
            note.close()


def pipe_reference(worker, clip):
    """Independent continuous transport through the same verified C worker."""
    with wave.open(str(clip)) as source:
        pcm = source.readframes(source.getnframes())
    lines = subprocess.check_output([worker, "--listen-fd", "0", "--language", "en"],
                                    cwd=worker.parent, input=pcm, timeout=180,
                                    env={"PATH": "/nonexistent", "CK_NUM_THREADS": "4"})
    events = [json.loads(line) for line in lines.splitlines()]
    if events[-1]["event"] != "end":
        raise RuntimeError("Missing native end")
    finals = [e for e in events if e["event"] == "final"]
    if [e["segment"] for e in finals] != list(range(len(finals))):
        raise RuntimeError("Nonsequential reference")
    return "".join(e["text"] for e in finals).strip()


def check(name, port, case, max_wer, live=False):
    clip = CASES / case["audio"]
    raw = clip.read_bytes()
    if hashlib.sha256(raw).hexdigest() != case["sha256"]:
        raise RuntimeError("fixture hash mismatch")
    with wave.open(str(clip)) as wav:
        seconds = wav.getnframes() / wav.getframerate()
    if "ActiveState=inactive" not in ctl("status"):
        raise RuntimeError("Stop the existing worker before running this test")
    ctl("verify", name)
    caps = json.loads(ctl("capabilities", name))
    worker = Path(ctl("path", name)) / "worker"
    http = caps["http"]
    language = ["--language", "en"] if http.get("language_required") else []
    route = http["post"] + ("?language=en" if language else "")
    if len(raw) > http["max_bytes"] or seconds * http["sample_rate"] > http["max_frames"]:
        import sys
        sys.path.insert(0, str(ROOT / "scripts"))
        from voice_native import continuous
        if not live or not continuous(http) or case["id"] != "long":
            raise ValueError("fixture exceeds worker limits")
        expected = pipe_reference(worker, clip)
        ctl("start", name, str(port))
        try:
            timing = paced(name, clip, expected)
        finally:
            ctl("stop", name)
        wer = errors(case["reference"], expected)
        print(json.dumps(dict(model=name, fixture=case["id"], wer=wer, **timing)))
        if max_wer is not None and wer > max_wer:
            raise SystemExit("WER exceeds the selected local threshold")
        return
    before = time.monotonic()
    ctl("start", name, str(port))
    try:
        health = request(port, "/v1/health")
        startup = time.monotonic() - before
        if not health.get("ready") or request(port, "/v1/capabilities")["http"] != http:
            raise RuntimeError("worker not ready or capabilities differ")
        first = request(port, route, raw, "first")
        request(port, route, b"invalid", "invalid", 400)
        repeat = request(port, route, raw, "repeat")
        timing = paced(name, clip, first["text"]) if live else {}
    finally:
        ctl("stop")

    def native(*args, lines=None):
        return subprocess.check_output([worker, *args, *language], input=lines, text=True,
                                       env={"PATH": "/nonexistent", "CK_NUM_THREADS": "4"},
                                       cwd=worker.parent, timeout=240).splitlines()
    cli = native("--audio", clip)
    repl = native("--repl", lines=f"{clip}\n{clip}\n/exit\n")
    if http["family"] == "whisper" and cli and not cli[0].lstrip().startswith("{"):
        # Generated Whisper prints a plain transcript and timing diagnostics.
        cli = [cli[0]]
        repl = [line.removeprefix("Audio> ") for line in repl
                if line.startswith("Audio> ") and line.strip() != "Audio>"]
    else:
        cli = [json.loads(line)["text"] for line in cli]
        repl = [json.loads(line)["text"] for line in repl]
    if len(cli) != 1 or len(repl) != 2 or repeat["text"] != first["text"]:
        raise RuntimeError("unexpected response count or state leak")
    if any(line != first["text"] for line in cli + repl):
        raise RuntimeError("CLI, REPL and HTTP differ")
    wer = errors(case["reference"], first["text"])
    print(json.dumps(dict(model=name, fixture=case["id"], wer=wer, startup_s=startup,
                          inference_s=first["inference_seconds"],
                          rtf=first["inference_seconds"] / seconds, **timing)))
    if max_wer is not None and wer > max_wer:
        raise SystemExit("WER exceeds the selected local threshold")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--port", type=int, default=18086)
    parser.add_argument("--fixture", choices=["calendar", "server", "long"], default="calendar")
    parser.add_argument("--max-wer", type=float)
    parser.add_argument("--live", action="store_true", help="Require paced PCM preview and final parity")
    opts = parser.parse_args()
    cases = json.loads((CASES / "cases.json").read_text())
    check(opts.name, opts.port, next(c for c in cases if c["id"] == opts.fixture), opts.max_wer, opts.live)
