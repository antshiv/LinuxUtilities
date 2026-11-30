#!/usr/bin/env python3
"""Read P3's server summary using its bounded CKE-native Kokoro runtime."""

import argparse
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import uuid
import wave

from read_server_summary import read_summary


HOST = "p3"
MAX_CHUNKS = 12
RUNTIME = "/data/cke/kokoro-runtime-text-range-probe-20261019"
FRONTEND = "/data/cke/kokoro-native-number-frontend-final-20261020"
BINARY = f"{FRONTEND}/native-kokoro-text"
LEXICON = f"{FRONTEND}/us-gold.cklex"
DIGITS = "zero one two three four five six seven eight nine".split()
PUNCTUATION = {
    ".": "period", ",": "comma", ":": "colon", ";": "semicolon",
    "/": "slash", "_": "underscore", "+": "plus", "#": "hash",
    "%": "percent", "$": "dollar", "=": "equal", "@": "at",
    "?": "question mark", "!": "exclamation mark", "(": "open parenthesis",
    ")": "close parenthesis", "[": "open bracket", "]": "close bracket",
    "*": "asterisk", "<": "less than", ">": "greater than",
    "&": "ampersand", "'": "quote", '"': "quote", "\\": "backslash",
    "—": "em dash", "–": "en dash", "“": "left quote", "”": "right quote",
    "‘": "left quote", "’": "apostrophe", "…": "ellipsis", "•": "bullet",
    "→": "right arrow", "←": "left arrow",
}


def ssh(command, *, timeout=40, binary=False):
    result = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5",
                             HOST, command], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            timeout=timeout, check=True)
    return result.stdout if binary else result.stdout.decode("utf-8")


def load_lexicon():
    data = ssh(shlex.join(["cat", LEXICON]), binary=True)
    lines = data.decode("ascii").splitlines()
    if not lines or lines[0] != "CKLEX1":
        raise ValueError("CKE lexicon header mismatch")
    return {word: len(ids.split(",")) for line in lines[1:]
            for word, ids in [line.split("\t", 1)]}


def spoken_words(summary):
    words = []
    for match in re.finditer(r"[a-zA-Z]+|[0-9]+|[^\s]", summary):
        token = match.group()
        if token.isdigit():
            words.extend(DIGITS[int(digit)] for digit in token)
        elif token.isalpha() and token.isascii():
            if len(token) > 1 and token.isupper():
                words.extend(token.lower())
            else:
                words.append(token.lower())
        elif token == "-":
            previous = summary[match.start() - 1] if match.start() else ""
            following = summary[match.end():match.end() + 1]
            words.append("minus" if following.isdigit() and
                         (not previous or previous.isspace() or previous in "([=:") else "hyphen")
        elif token == "." and match.start() and match.end() < len(summary) and \
                summary[match.start() - 1].isdigit() and summary[match.end()].isdigit():
            words.append("point")
        elif token in PUNCTUATION:
            words.extend(PUNCTUATION[token].split())
        else:
            raise ValueError(f"CKE speech cannot preserve character: {token!r}")
    return words


def make_chunks(words, lexicon, limit=38):
    missing = sorted(set(words) - lexicon.keys())
    if missing:
        raise ValueError("CKE lexicon cannot speak: " + ", ".join(missing))
    chunks = []
    current = []
    ids = 3  # two boundaries and the final period
    for word in words:
        needed = lexicon[word] + (1 if current else 0)
        if ids + needed > limit and current:
            chunks.append(" ".join(current) + ".")
            current = []
            ids = 3
            needed = lexicon[word]
        if ids + needed > limit:
            raise ValueError(f"Single word exceeds Kokoro capacity: {word}")
        current.append(word)
        ids += needed
    if current:
        chunks.append(" ".join(current) + ".")
    return chunks


def require_bounded_chunks(chunks, maximum=MAX_CHUNKS):
    if not chunks:
        raise ValueError("Summary has no speakable words")
    if len(chunks) > maximum:
        raise ValueError(f"Summary needs {len(chunks)} Kokoro chunks, above the {maximum}-chunk limit; shorten the agent summary")


def synthesize(chunks, output, play):
    remote_dir = f"/tmp/cke-kokoro-summary-{uuid.uuid4().hex}"
    ssh(shlex.join(["mkdir", "-m", "700", remote_dir]))
    assembled = None
    try:
        output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="cke-kokoro-summary-") as temp:
            wav_files = []
            for index, text in enumerate(chunks, 1):
                remote_wav = f"{remote_dir}/{index:03d}.wav"
                print(f"CKE Kokoro {index}/{len(chunks)}: {text}", flush=True)
                ssh(shlex.join([BINARY, RUNTIME, LEXICON, remote_wav, "7", text]), timeout=180)
                local_wav = Path(temp) / f"{index:03d}.wav"
                subprocess.run(["scp", "-q", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5",
                                f"{HOST}:{remote_wav}", str(local_wav)], check=True, timeout=30)
                wav_files.append(local_wav)
            expected = None
            assembled = output.with_name(output.name + f".{uuid.uuid4().hex}.partial")
            descriptor = os.open(assembled, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "wb") as raw:
                with wave.open(raw, "wb") as target:
                    for path in wav_files:
                        with wave.open(str(path), "rb") as source:
                            params = (source.getnchannels(), source.getsampwidth(), source.getframerate())
                            if source.getnframes() < 1:
                                raise ValueError("CKE Kokoro returned an empty WAV chunk")
                            if expected is None:
                                expected = params
                                target.setnchannels(params[0])
                                target.setsampwidth(params[1])
                                target.setframerate(params[2])
                            elif params != expected:
                                raise ValueError("CKE Kokoro chunks have incompatible WAV formats")
                            target.writeframes(source.readframes(source.getnframes()))
            assembled.replace(output)
    finally:
        if assembled is not None:
            assembled.unlink(missing_ok=True)
        try:
            ssh(shlex.join(["rm", "-f", "--"] +
                            [f"{remote_dir}/{index:03d}.wav" for index in range(1, len(chunks) + 1)]))
            ssh(shlex.join(["rmdir", "--", remote_dir]))
        except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            print(f"Warning: remote Kokoro temporary files need cleanup: {exc}", file=sys.stderr)
    print(f"CKE Kokoro WAV: {output}", flush=True)
    if play:
        subprocess.run(["pw-play", str(output)], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Check words and chunks without synthesis")
    parser.add_argument("--no-play", action="store_true", help="Write WAV without playing it")
    parser.add_argument("--max-chunks", type=int, help="Synthesize only the first N chunks for a bounded test")
    parser.add_argument("--host", choices=("local", "p3", "ryzen"), default=HOST,
                        help="Agent summary source; Kokoro synthesis still runs on p3")
    parser.add_argument("--path", default=None, help="Summary path relative to the selected host's home")
    parser.add_argument("--max-age-minutes", type=int, default=120,
                        help="Reject stale agent summaries (0 disables this check)")
    parser.add_argument("--output", type=Path,
                        default=Path.home() / ".local/state/linuxutilities/server_summary_cke.wav")
    args = parser.parse_args()
    if args.max_chunks is not None and args.max_chunks < 1:
        parser.error("--max-chunks must be positive")
    if args.max_age_minutes < 0:
        parser.error("--max-age-minutes cannot be negative")
    try:
        age_limit = args.max_age_minutes * 60 if args.max_age_minutes else None
        summary = read_summary(args.host, args.path, max_age_seconds=age_limit) if args.path else \
            read_summary(args.host, max_age_seconds=age_limit)
        lexicon = load_lexicon()
        chunks = make_chunks(spoken_words(summary), lexicon)
        print(f"{len(chunks)} CKE Kokoro chunks for {len(summary)} characters; no word substitutions.")
        if args.max_chunks:
            chunks = chunks[:args.max_chunks]
            print("Partial test only; output does not contain the full summary.")
        require_bounded_chunks(chunks)
        if args.dry_run:
            for index, chunk in enumerate(chunks, 1):
                print(f"{index:03d}: {chunk}")
            return 0
        synthesize(chunks, args.output, not args.no_play)
        return 0
    except (OSError, UnicodeError, ValueError, subprocess.CalledProcessError,
            subprocess.TimeoutExpired) as exc:
        parser.exit(1, f"CKE Kokoro failed: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
