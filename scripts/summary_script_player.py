#!/usr/bin/env python3
"""Build an offline, captioned reader from a checked CKE speech response."""

import argparse
import hashlib
import json
from pathlib import Path
from urllib.parse import quote
import wave


TEMPLATE = Path(__file__).resolve().parents[1] / "assets/summary_script_player.html"


def checked_span(source, digest, row, index, text_pos, audio_pos):
    start = row.get("source_start")
    end = row.get("source_end")
    audio_start = row.get("audio_start_sample")
    audio_end = row.get("audio_end_sample")
    if (row.get("type") != "chunk" or row.get("index") != index or
            row.get("source_sha256") != digest or start != text_pos or
            not isinstance(end, int) or end <= start or end > len(source) or
            source[start:end].strip() != row.get("source_text", "").strip() or
            audio_start != audio_pos or not isinstance(audio_end, int) or
            audio_end <= audio_start or
            row.get("samples") != audio_end - audio_start):
        raise ValueError(f"speech chunk {index} has inconsistent text or audio spans")
    return end, audio_end


def checked_cues(source: str, events: Path, audio: Path) -> list[dict]:
    rows = [json.loads(line) for line in events.read_text(encoding="utf-8").splitlines()]
    if len(rows) < 3 or rows[0].get("type") != "started" or rows[-1].get("type") != "complete":
        raise ValueError("speech response is incomplete")
    chunks = rows[1:-1]
    complete = rows[-1]
    if len(chunks) != complete.get("total_chunks"):
        raise ValueError("speech chunk count differs from completion record")
    source = source.strip()
    digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
    request_id = rows[0].get("id")
    if not request_id or any(row.get("id") != request_id for row in rows):
        raise ValueError("speech request IDs differ")
    if complete.get("source_sha256") != digest:
        raise ValueError("speech source hash differs from the text file")
    with wave.open(str(audio), "rb") as wav:
        if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, 24000):
            raise ValueError("expected 24 kHz mono PCM16 speech audio")
        frame_count = wav.getnframes()
    if complete.get("samples") != frame_count:
        raise ValueError("speech duration differs from the WAV")
    cues = []
    text_pos = audio_pos = 0
    for index, row in enumerate(chunks):
        start, audio_start = text_pos, audio_pos
        end, audio_end = checked_span(source, digest, row, index, text_pos, audio_pos)
        cues.append({"start": audio_start / 24000, "end": audio_end / 24000,
                     "from": start, "to": end})
        text_pos, audio_pos = end, audio_end
    if source[text_pos:].strip() or audio_pos != frame_count:
        raise ValueError("speech does not cover the complete source and audio")
    return cues


def render(source: str, cues: list[dict], audio_name: str, title: str) -> str:
    data = json.dumps({"source": source.strip(), "cues": cues, "title": title},
                      ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e")
    template = TEMPLATE.read_text(encoding="utf-8")
    return template.replace("__READER_DATA__", data).replace("__AUDIO_FILE__", quote(audio_name))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--text", type=Path, required=True)
    parser.add_argument("--events", type=Path, required=True)
    parser.add_argument("--audio", type=Path, required=True)
    parser.add_argument("--output", type=Path, help="HTML beside the WAV; defaults to <audio>.reader.html")
    parser.add_argument("--title", default="Agent update")
    args = parser.parse_args()
    output = args.output or args.audio.with_suffix(".reader.html")
    if output.parent.resolve() != args.audio.parent.resolve():
        parser.error("reader HTML must be beside its audio file")
    try:
        source = args.text.read_text(encoding="utf-8")
        cues = checked_cues(source, args.events, args.audio)
        output.write_text(render(source, cues, args.audio.name, args.title), encoding="utf-8")
        output.chmod(0o600)
    except (OSError, ValueError, json.JSONDecodeError, wave.Error) as exc:
        parser.exit(1, f"Cannot build reader: {exc}\n")
    print(f"Reader: {output} ({len(cues)} checked cues)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
