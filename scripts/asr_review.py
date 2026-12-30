#!/usr/bin/env python3
"""Inspect private ASR results or register a human-checked reference transcript."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import time
import wave

from asr_benchmark import PRIVATE, atomic, words


def register(folder, name, reference, note=None):
    manifest = folder/"cases.json"
    cases = json.loads(manifest.read_text()) if manifest.exists() else []
    case = next((c for c in cases if c["id"] == name), None)
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", name):
        raise ValueError("Use a short non-sensitive case ID")
    if not words(reference):
        raise ValueError("Provide the checked wording")
    if case is None:
        if not note:
            raise ValueError("New cases need --note pointing to the recorded note folder")
        audio = (note/"recording.wav").resolve()
        with wave.open(str(audio)) as wav:
            if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (16000, 1, 2):
                raise ValueError("Expected mono PCM16 at 16 kHz")
        digest = hashlib.sha256(audio.read_bytes()).hexdigest()
        if any(c["sha256"] == digest for c in cases):
            raise ValueError("Recording already registered")
        baseline = (note/"transcript.txt").read_text().strip()
        case = dict(id=name, audio=str(audio), sha256=digest, baseline=baseline)
        cases.append(case)
    elif note:
        raise ValueError("Case already exists. Omit --note to attach a reference.")
    elif hashlib.sha256(Path(case["audio"]).read_bytes()).hexdigest() != case["sha256"]:
        raise ValueError("The original audio has changed")
    if case.get("reference"):
        raise ValueError("Review the existing reference before editing the manifest")
    case["reference"] = reference.strip()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if manifest.exists():
        shutil.copyfile(manifest, folder/f"cases-{time.time_ns()}.bak")
    atomic(manifest, cases)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", help="Short identifier, visible in local logs")
    parser.add_argument("--reference", type=Path, help="Plain text checked against the audio")
    parser.add_argument("--note", type=Path, help="New case only, directory under VoiceNotes")
    args = parser.parse_args()
    if os.getenv("GITHUB_ACTIONS"):
        parser.error("Personal notes stay on your computer")
    if args.case or args.reference or args.note:
        if not args.reference or not args.case:
            parser.error("Supply --case and --reference together")
        register(PRIVATE, args.case, args.reference.read_text(), args.note)
        print("Saved locally. Run scripts/asr_benchmark.py --private to score the reference.")
        return
    report = json.loads((PRIVATE/"latest.json").read_text())
    print(time.ctime(report["timestamp"]), "PASS" if report["passed"] else "FAIL")
    print("Case             Mode    Words old/new   Missing terms old/new   WER old/new    Preview/finish")
    for row in report["cases"]:
        label = f"{row['id']:<16} {row['mode']:<7}"
        if "words" not in row:
            print(label, ", ".join(row["failures"]))
            continue
        wer = f"{row['baseline_wer']:.1%}/{row['wer']:.1%}" if "wer" in row else "unverified"
        print(label, f"{row['baseline_words']:>5}/{row['words']:<9}",
              f"{row['baseline_missing_terms']:>9}/{row['missing_terms']:<13}", f"{wer:<14}",
              f"{row.get('preview_s', '-')}/{row['finish_s']}s", ", ".join(row["failures"]))


if __name__ == "__main__":
    main()
