"""Private, local training examples. Approval never edits a source recording."""

import fcntl
import hashlib
import json
import os
import re
import shutil
import tempfile
import time
import zipfile
from contextlib import contextmanager
from difflib import SequenceMatcher
from pathlib import Path

ROOT = (
    Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    / "linuxutilities/ai-lab"
)
VOCAB = (
    Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    / "linuxutilities/voice-vocabulary.json"
)
KINDS = ("dictation", "ocr", "voice", "intent")


@contextmanager
def locked(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def write_json(path, data):
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        out = Path(tmp) / "data"
        out.write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf8"
        )
        out.chmod(0o600)
        out.replace(path)


def vocabulary():
    if not VOCAB.exists():
        return {}
    data = json.loads(VOCAB.read_text())
    if not isinstance(data, dict) or not all(isinstance(v, str) for v in data.values()):
        raise ValueError("Check voice-vocabulary.json before editing.")
    return data


def change_term(heard, wanted=None):
    heard = heard.strip()
    with locked(VOCAB):
        data = vocabulary()
        match = next((k for k in data if k.lower() == heard.lower()), None)
        if wanted is None:
            if not match:
                raise ValueError("Select a saved correction first.")
            del data[match]
        else:
            wanted = wanted.strip()
            if not all(
                re.fullmatch(r"[\w][\w .+'-]{0,95}", s) for s in (heard, wanted)
            ):
                raise ValueError(
                    "Enter two short names or phrases, up to 96 characters."
                )
            if match and data[match] != wanted:
                raise ValueError("Remove the existing rule before changing it.")
            data[match or heard] = wanted
        if (
            len(data) > 256
            or len(json.dumps(data, ensure_ascii=False, indent=2)) >= 65536
        ):
            raise ValueError("Dictionary full. Remove an unused rule first.")
        write_json(VOCAB, data)


def recordings():
    paths = (Path.home() / "VoiceNotes").glob("overlay_*/transcript.txt")
    return sorted(
        (p for p in paths if (p.parent / "recording.wav").is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )


def approve(kind, source, original, text, metadata=None):
    text = text.strip()
    if kind not in KINDS or not text:
        raise ValueError("Add the checked text before approving.")
    if kind == "intent":
        from train_voice_intents import EXAMPLES, tokens

        if original not in EXAMPLES or not tokens(text):
            raise ValueError("Enter a command and choose its action.")
        if any(
            tokens(text) == tokens(x)
            for pair in EXAMPLES.values()
            for x in pair[1].split("|")
        ):
            raise ValueError(
                "This phrase is reserved for evaluation. Choose another example."
            )
        digest = hashlib.sha256(" ".join(tokens(text)).encode()).hexdigest()
        ext = ""
    else:
        ext = source.suffix.lower()
        if ext not in ((".jpg", ".jpeg", ".png") if kind == "ocr" else (".wav",)):
            raise ValueError("Unsupported sample format.")
        with source.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
    key = kind + "-" + digest
    path = ROOT / (key + ".json")
    with locked(ROOT / "examples"):
        if path.exists():
            raise ValueError(
                "Already approved. Remove the saved example before replacing it."
            )
        if ext:
            with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
                copy = Path(tmp) / "media"
                shutil.copyfile(source, copy)
                copy.chmod(0o600)
                with copy.open("rb") as f:
                    if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                        raise ValueError("Source changed. Please review it again.")
                copy.replace(ROOT / (key + ext))
        write_json(
            path,
            {
                "id": key,
                "kind": kind,
                "original": original,
                "text": text,
                "media": key + ext if ext else "",
                "approved": int(time.time()),
                **({"metadata": metadata} if metadata else {}),
            },
        )
    return key


def examples(kind):
    if kind not in KINDS:
        raise ValueError("Invalid collection")
    rows = []
    for path in ROOT.glob(kind + "-*.json"):
        row = json.loads(path.read_text())
        if (
            row["id"] != path.stem
            or row["kind"] != kind
            or not re.fullmatch(kind + r"-[a-f0-9]{64}", path.stem)
            or (
                row["media"]
                and row["media"]
                not in [path.stem + x for x in (".jpg", ".jpeg", ".png", ".wav")]
            )
        ):
            raise ValueError("Invalid example metadata")
        rows.append(row)
    return sorted(rows, key=lambda r: r["approved"], reverse=True)


def remove(kind, key):
    with locked(ROOT / "examples"):
        row = next(r for r in examples(kind) if r["id"] == key)
        if row["media"]:
            (ROOT / row["media"]).unlink(missing_ok=True)
        (ROOT / (key + ".json")).unlink()


def export(kind, target):
    with locked(ROOT / "examples"):
        rows = examples(kind)
        if not rows:
            raise ValueError("Approve at least one example first.")
        with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
            out = Path(tmp) / "dataset.zip"
            with zipfile.ZipFile(out, "x", zipfile.ZIP_DEFLATED) as archive:
                for r in rows:
                    if r["media"]:
                        archive.write(ROOT / r["media"], r["media"])
                archive.writestr(
                    "examples.jsonl",
                    "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                )
            out.chmod(0o600)
            os.link(out, target)


def resources(previous=None):
    fields = [
        int(v) for v in Path("/proc/stat").read_text().splitlines()[0].split()[1:9]
    ]
    total, idle = sum(fields), sum(fields[3:5])
    cpu = None
    if previous and total > previous[0]:
        cpu = max(0, min(100, 100 * (1 - (idle - previous[1]) / (total - previous[0]))))
    mem = {
        r.split(":")[0]: int(r.split()[1])
        for r in Path("/proc/meminfo").read_text().splitlines()
    }
    disk = shutil.disk_usage(Path.home())
    return (total, idle), (
        cpu,
        100 * (1 - mem["MemAvailable"] / mem["MemTotal"]),
        disk.free / 2**30,
    )


def changed_spans(before, after):
    """Return paired character ranges for each edit, ignoring whitespace."""

    def split(text):
        return list(re.finditer(r"\w+(?:[-']\w+)*|[^\w\s]", text))

    def span(parts, start, stop):
        if start == stop:
            return None
        return parts[start].start(), parts[stop - 1].end()

    left, right = split(before), split(after)
    matches = SequenceMatcher(None, [m[0] for m in left], [m[0] for m in right])
    return [
        (span(left, i, j), span(right, k, l))
        for op, i, j, k, l in matches.get_opcodes()
        if op != "equal"
    ]
