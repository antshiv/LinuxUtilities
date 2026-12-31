"""Local document review and speech measurements for the AI Lab."""

import math
import os
import re
import shutil
import subprocess as sp
import sysconfig
import time
import wave
from pathlib import Path

import numpy as np


def render_page(pdf, number, folder):
    prefix = folder / str(time.time_ns())
    sp.run(
        [
            "pdftoppm",
            "-png",
            "-singlefile",
            "-scale-to",
            "2000",
            "-f",
            str(number),
            "-l",
            str(number),
            str(pdf.resolve()),
            str(prefix),
        ],
        check=True,
        timeout=45,
        capture_output=True,
    )
    result = prefix.with_suffix(".png")
    if not result.is_file():
        raise ValueError("Page unavailable. Check the page number.")
    return result


DEMO_INVOICE = Path(__file__).resolve().parents[1] / "assets/examples/ocr-invoice.png"


def tesseract():
    """Prefer the desktop package, with an optional app-local Ubuntu install."""
    system = shutil.which("tesseract")
    if system:
        return system, None
    root = Path.home() / ".local/lib/linuxutilities/ocr/usr"
    binary = root / "bin/tesseract"
    if binary.is_file():
        return str(binary), dict(
            os.environ,
            LD_LIBRARY_PATH=str(root / "lib" / sysconfig.get_config_var("MULTIARCH")),
            TESSDATA_PREFIX=str(root / "share/tesseract-ocr/5/tessdata"),
        )
    return None, None


def field_words(boxes, value):
    """Find a contiguous sequence of OCR words for a suggested field."""
    words = value.casefold().split()
    if not words:
        return range(0)
    for start, box in enumerate(boxes):
        if box[-1].casefold().lstrip("#") != words[0]:
            continue
        if [b[-1].casefold() for b in boxes[start + 1 : start + len(words)]] == words[
            1:
        ]:
            return range(start, start + len(words))
    return range(0)


def read_words(path):
    binary, env = tesseract()
    result = sp.check_output(
        [binary or "tesseract", str(path), "stdout", "tsv"],
        text=True,
        timeout=90,
        env=env,
    )
    lines = {}
    boxes = []
    for line in result.splitlines()[1:]:
        col = line.split("\t", 11)
        if len(col) != 12 or col[0] != "5" or not col[11].strip():
            continue
        lines.setdefault(tuple(col[1:5]), []).append(col[11])
        boxes.append((*map(int, col[6:10]), float(col[10]), col[11]))
    return "\n".join(" ".join(words) for words in lines.values()), boxes


def invoice(text):
    def find(pattern):
        hit = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
        return hit[1].strip() if hit else ""

    return {
        "Company": next((s.strip() for s in text.splitlines() if s.strip()), ""),
        "Invoice number": find(r"\binvoice[ \t]*(?:no\.?|number|#)[ \t:#-]*([\w-]+)"),
        "Date": find(r"^\s*(?:invoice )?date[ \t:]+([^\n]+)"),
        "Subtotal": find(r"^\s*sub[ ]?total[ \t:]+([^\n]+)"),
        "Tax": find(r"^\s*(?:tax|gst|vat)[ \t:]+([^\n]+)"),
        "Total due": find(r"^\s*(?:total(?: due)?|amount due)[ \t:]+([^\n]+)"),
    }


def audio_stats(path):
    count = clipped = peak = 0
    with wave.open(str(path)) as src:
        rate = src.getframerate()
        channels = src.getnchannels()
        if src.getsampwidth() != 2:
            raise ValueError("Choose 16-bit PCM WAV audio.")
        while raw := src.readframes(65536):
            samples = np.abs(np.frombuffer(raw, dtype="<i2").astype(np.int32))
            peak = max(peak, int(samples.max()))
            clipped += int((samples >= 32767).sum())
            count += len(samples)
    if not count:
        raise ValueError("Empty recording")
    return {
        "seconds": count / (rate * channels),
        "peak_db": 20 * math.log10(peak / 32768) if peak else None,
        "full_scale_samples": clipped,
        "rate": rate,
        "channels": channels,
    }


def synthesize(text, folder):
    if not text.strip() or len(text) > 1500:
        raise ValueError("Enter 1 to 1,500 characters to preview.")
    dest = Path(folder) / f"preview-{time.time_ns()}.wav"
    sp.run(
        ["espeak-ng", "--stdin", "-w", os.fspath(dest)],
        input=text,
        text=True,
        timeout=30,
        check=True,
        capture_output=True,
    )
    return dest
