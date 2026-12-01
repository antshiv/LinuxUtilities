#!/usr/bin/env python3
"""Send a request to a live Terminator agent and collect its explicit reply file."""

import argparse
import shlex
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import voice_agent


ROOT = Path(__file__).resolve().parent
SSH_OPTIONS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=5"]
MAX_REPLY_BYTES = 16_384


def remote(host, command, timeout=15):
    return subprocess.run(["ssh", *SSH_OPTIONS, host, command], text=True,
                          capture_output=True, timeout=timeout, check=True).stdout


def reply_directory(host):
    if host == "local":
        home = Path.home()
    else:
        home = Path(remote(host, 'printf %s "$HOME"').strip())
        if not home.is_absolute():
            raise RuntimeError("Remote home directory is not absolute")
    directory = home / ".local/state/linuxutilities/voice_replies"
    if host == "local":
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        directory.chmod(0o700)
    else:
        quoted = shlex.quote(str(directory))
        remote(host, f"mkdir -p {quoted} && chmod 700 {quoted}")
    return directory


def read_reply(host, path):
    if host == "local":
        if not path.is_file():
            return None
        data = path.read_bytes()
    else:
        quoted = shlex.quote(str(path))
        result = remote(host, f"if test -s {quoted}; then cat {quoted}; fi")
        if not result:
            return None
        data = result.encode("utf-8")
    if not data:
        return None
    if len(data) > MAX_REPLY_BYTES:
        raise RuntimeError("Agent reply exceeds the size limit")
    return data.decode("utf-8").strip()


def request_prompt(question, path):
    return (
        f"{question} When finished, write your final plain-text answer to {path}. "
        "Create the file atomically (write a temporary file, then rename it). "
        "Include the actual outcome and any blockers. Also show the same answer here."
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--window", required=True, help="Terminator X11 window ID from test_terminator_send.sh --list")
    parser.add_argument("--host", choices=("local", "p3", "ryzen"), required=True,
                        help="Where the selected agent can write its reply")
    input_group = parser.add_mutually_exclusive_group(required=True)
    input_group.add_argument("--question", help="Question to send to the live agent")
    input_group.add_argument("--voice", action="store_true", help="Record and transcribe with CKE Whisper")
    parser.add_argument("--cke", type=Path, default=voice_agent.DEFAULT_CKE)
    parser.add_argument("--run-dir", type=Path,
                        default=Path.home() / ".cache/ck-engine-v8/models/whisper-base-local")
    parser.add_argument("--timeout", type=int, default=180, help="Seconds to wait for the reply file")
    args = parser.parse_args()
    if not 1 <= args.timeout <= 3600:
        parser.error("--timeout must be between 1 and 3600 seconds")

    try:
        if args.voice:
            with tempfile.TemporaryDirectory(prefix="linuxutils-handoff-") as temp:
                audio = Path(temp) / "recording.wav"
                report = Path(temp) / "transcript.json"
                input("Press Enter to begin recording. ")
                voice_agent.record_audio(audio, None)
                question = voice_agent.transcribe(audio, report, args.cke,
                                                  voice_agent.DEFAULT_MODEL, args.run_dir)
        else:
            question = args.question
        if not question.strip() or any(c in question for c in "\r\n"):
            raise RuntimeError("Question must be a nonempty single line")
        if len(question) > voice_agent.MAX_REQUEST_CHARS:
            raise RuntimeError("Question exceeds the voice request length limit")
        path = reply_directory(args.host) / f"{uuid.uuid4().hex}.txt"
        prompt = request_prompt(question.strip(), path)
        print(f"Target: {args.host}, window {args.window}")
        print(f"Reply file: {path}")
        print(f"Sending: {prompt}")
        if input("Type SEND to submit to this agent: ").strip() != "SEND":
            print("Cancelled; no message was sent.")
            return 0
        subprocess.run(["bash", str(ROOT / "test_terminator_send.sh"), "--window", args.window,
                        "--text", prompt, "--submit"], check=True)
        deadline = time.monotonic() + args.timeout
        while time.monotonic() < deadline:
            answer = read_reply(args.host, path)
            if answer:
                print(f"\nAgent reply from {path}:\n{answer}\n")
                return 0
            time.sleep(2)
        print(f"Timed out waiting for {path}. The agent may still be working.", file=sys.stderr)
        return 1
    except (OSError, RuntimeError, subprocess.CalledProcessError,
            subprocess.TimeoutExpired, voice_agent.VoiceError) as exc:
        print(f"Handoff failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
