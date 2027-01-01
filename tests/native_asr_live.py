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


def check(name, port, case, max_wer):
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
        raise ValueError("fixture exceeds worker limits")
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
                          rtf=first["inference_seconds"] / seconds)))
    if max_wer is not None and wer > max_wer:
        raise SystemExit("WER exceeds the selected local threshold")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--port", type=int, default=18086)
    parser.add_argument("--fixture", choices=["calendar", "server"], default="calendar")
    parser.add_argument("--max-wer", type=float)
    opts = parser.parse_args()
    cases = json.loads((CASES / "cases.json").read_text())
    check(opts.name, opts.port, next(c for c in cases if c["id"] == opts.fixture), opts.max_wer)
