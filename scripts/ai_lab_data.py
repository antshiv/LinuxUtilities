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
    paths = (Path.home() / "VoiceNotes").glob("*/transcript.txt")
    return sorted(
        (p for p in paths if speech_source(p)),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )


def stream_digest(stream):
    # Standalone voice packages also support Python 3.10.
    digest = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(block)
    return digest.hexdigest()


def approve(kind, source, original, text, metadata=None, *, expected_digest=None):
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
            digest = stream_digest(f)
    if expected_digest and expected_digest != digest:
        raise ValueError("Recording changed during review.")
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
                    if stream_digest(f) != digest:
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


def speech_source(note):
    """Only single-source, finalized microphone notes can teach the recognizer."""
    if not note or note.name != "transcript.txt":
        return False
    folder = note.parent
    audio = folder / "recording.wav"
    if (folder.parent != Path.home() / "VoiceNotes" or folder.is_symlink()
            or not folder.name.startswith(("overlay_", "studio-"))
            or any(os.path.lexists(folder / name) for name in ("system.wav", ".pending"))
            or any(p.is_symlink() or not p.is_file() for p in (note, audio))):
        return False
    capture = folder / "capture.json"
    if capture.is_symlink():
        return False
    if capture.exists():
        try:
            if len(json.loads(capture.read_text())["sources"]) != 1:
                return False
        except (OSError, ValueError, TypeError, KeyError):
            return False
    return True


def speech_review(note):
    import wave
    if not speech_source(note):
        raise ValueError("Choose one completed microphone dictation from Start+B.")
    audio = note.with_name("recording.wav")
    raw = note.with_name("transcript.raw.txt")
    if raw.is_symlink():
        raise ValueError("Invalid source transcript.")
    original = (raw if raw.exists() else note).read_text().strip()
    with audio.open("rb") as stream:
        digest = stream_digest(stream)
        stream.seek(0)
        try:
            with wave.open(stream) as wav:
                if (wav.getnchannels(), wav.getframerate(), wav.getsampwidth()) != (1, 16000, 2):
                    raise ValueError("Expected mono PCM16 at 16 kHz.")
                frames = wav.getnframes()
                if not frames or wav.getparams().comptype != "NONE":
                    raise ValueError("Empty or unsupported recording.")
                wav.setpos(frames-1)
                if len(wav.readframes(1)) != 2:
                    raise ValueError("Incomplete recording.")
        except (wave.Error, EOFError) as error:
            raise ValueError("Invalid WAV recording.") from error
    if not original:
        raise ValueError("Missing original transcript.")
    return original, digest, frames


def approve_speech(note, checked, review):
    if speech_review(note) != review:
        raise ValueError("The source changed. Review this clip again.")
    original, digest, frames = review
    metadata = {"sample_rate": 16000, "frames": frames, "source": "voice-studio"}
    for filename in ("asr.json", "capture.json", "recording.json"):
        report = note.with_name(filename)
        if report.is_symlink() or not report.is_file() or report.stat().st_size > 1048576:
            continue
        try:
            info = json.loads(report.read_text())
            if not isinstance(info, dict):
                continue
            model = info.get("model")
            revision = info.get("native_manifest_sha256", info.get("engine_revision"))
            if isinstance(model, str) and re.fullmatch(r"[\w .·+-]{1,96}", model):
                metadata["model"] = model
            if isinstance(revision, str) and re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", revision):
                metadata["revision"] = revision
        except (OSError, ValueError):
            continue
    return approve("dictation", note.with_name("recording.wav"), original, checked,
                   metadata, expected_digest=digest)


def corrections(before, after):
    """Only short lexical substitutions, never insertions or whole sentences."""
    if max(len(before), len(after)) > 12000:
        return []
    pairs = []
    for left, right in changed_spans(before, after):
        if not left or not right:
            continue
        a, b = before[slice(*left)], after[slice(*right)]
        if not all(len(x.split()) <= 3 and re.fullmatch(r"[\w][\w +'-]{0,47}", x)
                   and any(c.isalpha() for c in x) for x in (a, b)):
            continue
        if (a, b) not in pairs:
            pairs.append((a, b))
    return pairs


def repeated_corrections():
    """Each approved audio hash contributes one vote per substitution."""
    votes = {}
    known = {word.lower() for word in vocabulary()}
    for row in examples("dictation"):
        for heard, wanted in corrections(row["original"], row["text"]):
            word = heard.lower()
            if word not in known:
                votes.setdefault(word, {}).setdefault(wanted, set()).add(row["id"])
    suggestions = []
    for heard, choices in votes.items():
        if len(choices) == 1:
            wanted, clips = next(iter(choices.items()))
            if len(clips) >= 2:
                suggestions.append((len(clips), heard, wanted))
    return sorted(suggestions, reverse=True)
