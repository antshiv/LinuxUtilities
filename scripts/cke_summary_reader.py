#!/usr/bin/env python3
"""Make a checked, synchronized local reader from a CKE Kokoro speech service."""

import argparse
import base64
from contextlib import suppress
import hashlib
import io
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
from datetime import datetime
import uuid
import wave

from summary_script_player import checked_cues, checked_span, render


def speech_command(source, request_id):
    payload = json.dumps({"text": source, "seed": 7, "technical_mode": "natural"}).encode()
    command = [
        "curl", "--noproxy", "*", "--no-buffer", "--fail-with-body", "--silent", "--show-error", "--max-time", "600",
        "-H", "Content-Type: application/json",
        "-H", f"X-CKE-Request-ID: {request_id}", "--data-binary", "@-",
        os.environ.get("LINUXUTILS_KOKORO_URL", "http://127.0.0.1:8111/audio/speech"),
    ]
    host = os.environ.get("LINUXUTILS_KOKORO_SSH_HOST")
    if host is None:
        config = Path(os.getenv("XDG_CONFIG_HOME", Path.home()/".config"))/"linuxutilities/reader-host"
        host = config.read_text().strip() if config.is_file() else ""
    if not host:
        return command, payload
    return (["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "--",
             host, shlex.join(command)], payload)


def request_speech(source, request_id):
    command, payload = speech_command(source, request_id)
    result = subprocess.run(command, input=payload, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            timeout=630, check=True)
    return result.stdout


def assemble_wav(records, output):
    chunks = records[1:-1]
    with wave.open(str(output), "wb") as merged:
        merged.setnchannels(1)
        merged.setsampwidth(2)
        merged.setframerate(24000)
        for index, row in enumerate(chunks):
            if row.get("type") != "chunk" or row.get("index") != index:
                raise ValueError(f"Invalid speech chunk {index}")
            merged.writeframes(checked_pcm(row, index))


def checked_pcm(row, index):
    encoded = row.get("wav_base64")
    if not isinstance(encoded, str):
        raise ValueError(f"Speech chunk {index} has no audio")
    audio = base64.b64decode(encoded, validate=True)
    if hashlib.sha256(audio).hexdigest() != row.get("wav_sha256"):
        raise ValueError(f"Speech chunk {index} hash differs")
    with wave.open(io.BytesIO(audio), "rb") as chunk:
        if (chunk.getnchannels(), chunk.getsampwidth(), chunk.getframerate()) != (1, 2, 24000):
            raise ValueError(f"Speech chunk {index} format differs")
        if chunk.getnframes() != row.get("samples"):
            raise ValueError(f"Speech chunk {index} length differs")
        pcm = chunk.readframes(chunk.getnframes())
        if not pcm or len(pcm) != 2 * chunk.getnframes():
            raise ValueError(f"Speech chunk {index} has truncated PCM")
        return pcm


def play_stream(lines, source, request_id, write_pcm):
    digest = hashlib.sha256(source.encode()).hexdigest()
    events = bytearray()
    index = text_pos = audio_pos = 0
    started = complete = False
    for line in lines:
        row = json.loads(line)
        kind = row.get("type")
        if complete or row.get("id") != request_id:
            raise ValueError("Invalid speech stream or mismatched request ID")
        if not started and kind == "started":
            started = True
        elif started and kind == "chunk":
            text_pos, audio_pos = checked_span(source, digest, row, index, text_pos, audio_pos)
            write_pcm(checked_pcm(row, index))
            index += 1
        elif (started and kind == "complete" and index and row.get("total_chunks") == index
              and row.get("source_sha256") == digest and row.get("samples") == audio_pos
              and not source[text_pos:].strip()):
            complete = True
        else:
            raise ValueError("Incomplete or out-of-order speech stream")
        events.extend(line)
    if not complete:
        raise ValueError("Speech stopped before completion")
    return bytes(events)


def play_live(source, request_id, verify):
    command, payload = speech_command(source, request_id)
    player = None

    def write_pcm(pcm):
        nonlocal player
        verify()
        if player is None:
            player = subprocess.Popen(["pw-play", "--rate", "24000", "--channels", "1",
                                       "--format", "s16", "-"], stdin=subprocess.PIPE)
        player.stdin.write(pcm)
        player.stdin.flush()

    with subprocess.Popen(["timeout", "630", *command], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as worker:
        try:
            worker.stdin.write(payload)
            worker.stdin.close()
            response = play_stream(worker.stdout, source, request_id, write_pcm)
            if worker.wait() or player is None:
                raise ValueError("Speech worker did not finish successfully")
            player.stdin.close()
            if player.wait():
                raise ValueError("PipeWire could not play the speech")
            return response
        finally:
            if player is not None:
                if player.poll() is None:
                    player.kill()
                player.wait()
                if not player.stdin.closed:
                    with suppress(BrokenPipeError):
                        player.stdin.close()
            if worker.poll() is None:
                worker.terminate()


def make_reader(text_path, output_dir, title, *, before_play=None):
    source = text_path.read_text(encoding="utf-8").strip()
    if not source:
        raise ValueError("Summary text is empty")
    request_id = "summary-" + datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
    response = (request_speech(source, request_id) if before_play is None
                else play_live(source, request_id, before_play))
    records = [json.loads(line) for line in response.splitlines() if line.strip()]
    if len(records) < 3 or records[0].get("type") != "started" or records[-1].get("type") != "complete":
        raise ValueError("CKE speech did not finish successfully")
    if any(row.get("id") != request_id for row in records):
        raise ValueError("CKE speech request IDs differ")

    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".cke-reader-", dir=output_dir) as temporary:
        stage = Path(temporary)
        wav = stage / f"{request_id}.wav"
        events = stage / f"{request_id}.ndjson"
        html = stage / f"{request_id}.reader.html"
        summary = stage / f"{request_id}.txt"
        assemble_wav(records, wav)
        events.write_bytes(response)
        cues = checked_cues(source, events, wav)
        html.write_text(render(source, cues, wav.name, title), encoding="utf-8")
        summary.write_text(source + "\n", encoding="utf-8")
        for staged in (wav, events, html, summary):
            staged.chmod(0o600)
            os.replace(staged, output_dir / staged.name)
    return output_dir / html.name, len(cues)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--text", type=Path, required=True, help="Complete agent summary to read aloud")
    parser.add_argument("--output-dir", type=Path, help="Private output directory beside the summary by default")
    parser.add_argument("--title", default="Agent update")
    args = parser.parse_args()
    try:
        reader, count = make_reader(args.text, args.output_dir or args.text.parent, args.title)
    except (OSError, ValueError, json.JSONDecodeError, subprocess.SubprocessError,
            base64.binascii.Error, wave.Error) as exc:
        parser.exit(1, f"CKE reader failed: {exc}\n")
    print(f"Reader: {reader} ({count} checked speech phrases)")


if __name__ == "__main__":
    main()
