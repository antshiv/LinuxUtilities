#!/usr/bin/env python3
"""Read the CKE agent's explicit summary file, locally or over SSH."""

import argparse
from pathlib import Path
import shlex
import subprocess
import sys
import time


DEFAULT_PATH = "Workspace/C-Kernel-Engine/server_summary.txt"
MAX_BYTES = 16_384


def read_summary(host, relative_path=DEFAULT_PATH, *, max_age_seconds=None):
    if Path(relative_path).is_absolute() or ".." in Path(relative_path).parts:
        raise ValueError("Summary path must stay inside the user's home directory")
    if host == "local":
        path = Path.home() / relative_path
        modified = path.stat().st_mtime if max_age_seconds is not None else None
        data = path.read_bytes()
    else:
        quoted = shlex.quote(relative_path)
        command = f'cd "$HOME" && '
        if max_age_seconds is not None:
            command += f'stat -c %Y -- {quoted} && '
        command += f'head -c {MAX_BYTES + 1} -- {quoted}'
        result = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", host, command],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20, check=True,
        )
        data = result.stdout
        modified = None
        if max_age_seconds is not None:
            timestamp, separator, data = data.partition(b"\n")
            if not separator or not timestamp.isdigit():
                raise ValueError("Summary modification time is unavailable")
            modified = int(timestamp)
    if not data or len(data) > MAX_BYTES:
        raise ValueError("Summary is empty or exceeds the 16 KiB limit")
    if modified is not None:
        age = time.time() - modified
        if age < -300 or age > max_age_seconds:
            raise ValueError("Summary is stale or its host clock is incorrect")
    return data.decode("utf-8").strip()


def play_summary(text, *, system_voice=False, kokoro_command=None):
    if system_voice:
        subprocess.run(["spd-say", "-w", text], check=True, timeout=300)
    elif kokoro_command:
        argv = shlex.split(kokoro_command)
        if not argv:
            raise ValueError("Kokoro command is empty")
        subprocess.run(argv, input=text, text=True, check=True, timeout=600)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", choices=("local", "p3", "ryzen"), default="p3")
    parser.add_argument("--path", default=DEFAULT_PATH, help="Path relative to the selected host's home")
    parser.add_argument("--max-age-minutes", type=int, default=120,
                        help="Reject summaries older than this (0 explicitly allows archives)")
    parser.add_argument("--raw", action="store_true", help="Print only summary text for a TTS pipeline")
    playback = parser.add_mutually_exclusive_group()
    playback.add_argument("--system-voice", action="store_true", help="Use speech-dispatcher as an explicit fallback")
    playback.add_argument("--kokoro-command", help="CKE Kokoro command that reads text on stdin and plays audio")
    args = parser.parse_args()
    if args.max_age_minutes < 0:
        parser.error("--max-age-minutes cannot be negative")
    try:
        age_limit = args.max_age_minutes * 60 if args.max_age_minutes else None
        summary = read_summary(args.host, args.path, max_age_seconds=age_limit)
        if args.raw:
            print(summary, flush=True)
        else:
            print(f"Summary from {args.host}:~/{args.path}\n\n{summary}\n", flush=True)
        play_summary(summary, system_voice=args.system_voice, kokoro_command=args.kokoro_command)
    except (OSError, UnicodeError, ValueError, subprocess.CalledProcessError,
            subprocess.TimeoutExpired) as exc:
        print(f"Cannot read or play summary: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
