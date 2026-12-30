#!/usr/bin/env python3
"""Replay fixed WAVs without opening a microphone, a clipboard or a destination."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import time
import wave

from voice_agent import decoder_loop, local_final
from voice_live import LiveNote, atomic

PUBLIC = Path(__file__).resolve().parents[1]/"tests/asr/cases.json"
PRIVATE = Path.home()/".local/share/linuxutilities/asr-benchmark"


def words(text):
    return re.findall(r"\w+(?:'\w+)?", text.casefold().replace("’", "'"))


def edits(a, b):
    row = list(range(len(b)+1))
    for i, x in enumerate(a, 1):
        prev, row = row, [i]
        for j, y in enumerate(b, 1):
            row.append(min(row[-1]+1, prev[j]+1, prev[j-1]+(x != y)))
    return row[-1]


def score(case, text):
    actual = words(text)
    errors = []
    result = dict(words=len(actual), failures=errors)
    if not actual or decoder_loop(text):
        errors.append("empty-or-loop")
    if len(actual) < case.get("min_words", 1):
        errors.append("missing-speech")
    baseline = words(case["baseline"])
    result["baseline_words"] = len(baseline)
    result["changed_words"] = edits(baseline, actual)
    if "reference" in case:
        ref = words(case["reference"])
        if not ref:
            raise ValueError("empty reference")
        old, new = edits(ref, baseline), edits(ref, actual)
        result.update(reference_words=len(ref), baseline_errors=old, errors=new,
                      wer=round(new/len(ref), 5), baseline_wer=round(old/len(ref), 5))
        if new > old:
            errors.append("wer-regression")
    elif not case.get("required") and not case.get("min_words"):
        raise ValueError("unscored recording")
    for key, tokens in (("missing_terms", actual), ("baseline_missing_terms", baseline)):
        result[key] = sum((" " + " ".join(words(term)) + " ") not in
                          (" " + " ".join(tokens) + " ") for term in case.get("required", []))
    if result["missing_terms"]:
        errors.append("missing-terms")
    return result


def replay(source, work, mode, engine, run):
    audio, report = work/"recording.wav", work/"whisper.json"
    metrics = {}
    live_text = None
    if mode == "live":
        session = LiveNote(engine, run, audio)
        try:
            start = time.monotonic()
            with wave.open(str(source)) as src, wave.open(str(audio), "wb") as dst:
                dst.setparams(src.getparams())
                while chunk := src.readframes(1600):
                    dst.writeframes(chunk)
                    if "preview_s" not in metrics and session.line().startswith("Draft "):
                        metrics["preview_s"] = round(time.monotonic()-start, 3)
                    time.sleep(max(0, src.tell()/16000 - (time.monotonic()-start)))
            stop = time.monotonic()
            live_text = session.finish(report)
            if session.failure_reason:
                metrics["fallback"] = session.failure_reason
        finally:
            session.close()
    else:
        audio = source
        stop = time.monotonic()
    text = local_final(audio, report, engine, run, live_text)
    metrics["finish_s"] = round(time.monotonic()-stop, 3)
    return text, metrics


def check(case, folder, mode, engine, run, root):
    source = (folder/case["audio"]).resolve()
    if hashlib.sha256(source.read_bytes()).hexdigest() != case["sha256"]:
        raise ValueError("audio changed")
    with wave.open(str(source)) as wav:
        if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (16000, 1, 2):
            raise ValueError("expected mono PCM16 at 16 kHz")
        seconds = wav.getnframes()/16000
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        text, timing = replay(source, Path(tmp), mode, engine, run)
    result = score(case, text)
    result.update(timing)
    result["duration_s"] = round(seconds, 3)
    if mode == "live":
        if "fallback" in timing and timing["fallback"] != case.get("allowed_fallback"):
            result["failures"].append("unexpected-fallback")
        if seconds >= 4 and "preview_s" not in timing:
            result["failures"].append("missing-preview")
    return result


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private", action="store_true", help="Use only the local personal manifest")
    parser.add_argument("--engine", type=Path, default=Path.home()/".local/share/voice-cke/current")
    parser.add_argument("--run-dir", type=Path)
    parser.add_argument("--mode", choices=["live", "batch", "both"], default="both")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.private and os.getenv("GITHUB_ACTIONS"):
        parser.error("Private recordings are local only")
    manifest = PRIVATE/"cases.json" if args.private else PUBLIC
    output = args.output or (PRIVATE/"latest.json" if args.private else Path("build/asr-public.json"))
    cases = json.loads(manifest.read_text())
    if not cases or len({c["id"] for c in cases}) != len(cases):
        parser.error("Missing or duplicate cases")
    engine = args.engine.resolve()
    run = (args.run_dir or engine).resolve()
    modes = ("batch", "live") if args.mode == "both" else (args.mode,)
    results = []
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="asr-") as directory:
        root = Path(directory)
        os.environ["XDG_RUNTIME_DIR"] = directory
        if not args.private:
            os.environ["XDG_CONFIG_HOME"] = directory
        # Don't share workers with the user's active recorder.
        os.environ["VOICE_KEEP_WARM"] = "0"
        for case in cases:
            for mode in modes:
                row = dict(id=case["id"], mode=mode)
                try:
                    row.update(check(case, manifest.parent, mode, engine, run, root))
                except Exception as exc:
                    row["failures"] = [type(exc).__name__]
                print(json.dumps(row), flush=True)
                results.append(row)
    passed = all(not r["failures"] for r in results)
    summary = dict(passed=passed, timestamp=int(time.time()), cases=results,
                   suite_sha256=hashlib.sha256(manifest.read_bytes()).hexdigest(),
                   code_sha256=hashlib.sha256(b"".join(Path(__file__).with_name(name).read_bytes()
                       for name in ("asr_benchmark.py", "voice_live.py", "voice_agent.py", "voice_warm.py"))).hexdigest())
    atomic(output, summary)
    if args.private and args.mode == "both":
        history = PRIVATE/"history"
        history.mkdir(exist_ok=True)
        atomic(history/f"{time.time_ns()}.json", summary)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
