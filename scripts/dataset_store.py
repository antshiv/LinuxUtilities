"""Private dataset recipes, public catalog previews and sealed training inputs."""

import csv
import hashlib
import io
import json
import os
import re
import tempfile
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

import ai_lab_data as data
from train_voice_intents import EXAMPLES, tokens

LIMIT = 8 * 1024**2
MAX_ROWS = 10000
NAMES = {
    "dictation": "Speech recognition",
    "voice": "Voice recordings",
    "ocr": "Document pairs",
    "intent": "Desktop commands",
}
FEATURES = {
    "dictation": "Audio + transcript",
    "voice": "Audio + script",
    "ocr": "Image + labels",
    "intent": "Text + action",
}
HELD = {
    frozenset(tokens(x)) for _, phrases in EXAMPLES.values() for x in phrases.split("|")
}
BUILTIN = {
    frozenset(tokens(x)): label
    for label, (phrases, _) in EXAMPLES.items()
    for x in phrases.split("|")
}


def parse_file(name, raw):
    if len(raw) > LIMIT:
        raise ValueError("Select a file up to 8 MiB.")
    text = raw.decode("utf-8-sig")
    suffix = Path(name).suffix.lower()
    if suffix == ".csv":
        rows = csv.DictReader(io.StringIO(text))
    elif suffix == ".jsonl":
        rows = (json.loads(line) for line in text.splitlines() if line.strip())
    elif suffix == ".json":
        rows = json.loads(text)
    else:
        raise ValueError("Choose CSV, JSONL or a JSON array.")
    result = []
    for row in rows:
        if not isinstance(row, dict) or None in row:
            raise ValueError("Expected records with named columns.")
        result.append(row)
        if len(result) > MAX_ROWS:
            raise ValueError("Import at most 10,000 rows at once.")
    if not result:
        raise ValueError("No rows found.")
    return result


def mapped(rows, text, label):
    if text == label:
        raise ValueError("Choose different text and action columns.")
    return [
        {
            "kind": "intent",
            "text": str(r.get(text) or ""),
            "original": str(r.get(label) or ""),
            "media": "",
        }
        for r in rows
    ]


def review(rows, normalize=True, dedupe=True):
    results = []
    groups = {}
    for row in rows:
        text = row["text"]
        if normalize:
            text = "\n".join(
                " ".join(line.split()) for line in text.strip().splitlines()
            )
        out = {**row, "text": text}
        status = "Ready"
        if not text.strip():
            status = "Missing text"
        elif row["kind"] == "intent":
            key = frozenset(tokens(text))
            label = row["original"].strip().lower()
            out["original"] = label
            if label not in EXAMPLES:
                status = "Unknown action"
            elif not key or len(text) > 500:
                status = "Invalid phrase"
            elif key in HELD:
                status = "Held out"
            elif key in BUILTIN:
                status = "Built in" if label == BUILTIN[key] else "Conflict"
            else:
                groups.setdefault(key, []).append(len(results))
        elif not row.get("media") or not (data.ROOT / row["media"]).is_file():
            status = "Missing media"
        results.append([out, status])
    for ids in groups.values():
        if len({results[i][0]["original"] for i in ids}) > 1:
            for i in ids:
                results[i][1] = "Conflict"
        elif dedupe:
            for i in ids[1:]:
                results[i][1] = "Duplicate"
    return results


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def registry():
    return sorted(
        (data.ROOT / "snapshots").glob("*.zip"),
        key=lambda p: p.stat().st_mtime_ns,
        reverse=True,
    )


def seal(source, reviewed, recipe):
    rows = [r for r, status in reviewed if status == "Ready"]
    if not rows or len({r["kind"] for r in rows}) != 1:
        raise ValueError("Select a collection with eligible examples.")
    kind = rows[0]["kind"]
    manifest = {
        "kind": kind,
        "source": source,
        "created": int(time.time()),
        "recipe": recipe,
        "input": len(reviewed),
        "accepted": len(rows),
    }
    root = data.ROOT / "snapshots"
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        path = Path(tmp) / "snapshot"
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("manifest.json", json.dumps(manifest))
            archive.writestr(
                "examples.jsonl", "".join(json.dumps(row) + "\n" for row in rows)
            )
            for row in rows:
                name = row.get("media")
                if name:
                    if not re.fullmatch(
                        kind + r"-[0-9a-f]{64}\.(wav|jpg|jpeg|png)", name
                    ):
                        raise ValueError("Unexpected media path.")
                    archive.write(data.ROOT / name, name)
                    with archive.open(name) as f:
                        if (
                            hashlib.file_digest(f, "sha256").hexdigest()
                            != Path(name).stem.split("-")[1]
                        ):
                            raise ValueError("Media changed since approval.")
        target = root / (digest(path) + ".zip")
        path.chmod(0o400)
        if not target.exists():
            os.link(path, target)
        return target


def inspect_snapshot(path):
    if digest(path) != path.stem:
        raise ValueError("Snapshot integrity check failed.")
    with zipfile.ZipFile(path) as archive:
        meta = json.loads(archive.read("manifest.json"))
        rows = [json.loads(line) for line in archive.open("examples.jsonl")]
    if (
        not rows
        or len(rows) != meta["accepted"]
        or any(r["kind"] != meta["kind"] for r in rows)
    ):
        raise ValueError("Snapshot does not match manifest.")
    return meta, rows


def training_rows(path):
    meta, rows = inspect_snapshot(path)
    if meta["kind"] != "intent" or any(
        s != "Ready" for _, s in review(rows, False, meta["recipe"]["dedupe"])
    ):
        raise ValueError("Choose a validated desktop command snapshot.")
    return [(r["text"], r["original"]) for r in rows]


def fetch(url, raw=False):
    with urllib.request.urlopen(
        urllib.request.Request(url, headers={"User-Agent": "LinuxUtilities/1.0"}),
        timeout=15,
    ) as response:
        payload = response.read(LIMIT + 1)
    if len(payload) > LIMIT:
        raise ValueError("Preview exceeds 8 MiB. Select a smaller dataset.")
    return payload if raw else json.loads(payload)


def search(provider, query, page=1):
    if not query.strip():
        raise ValueError("Enter a public dataset name or keyword.")
    q = urllib.parse.quote(query.strip(), safe="")
    if provider == "Hugging Face":
        results = fetch(f"https://huggingface.co/api/datasets?search={q}&limit=30")
        return [
            (
                r["id"],
                "Gated" if r.get("gated") else f"{r.get('downloads', 0):,} downloads",
            )
            for r in results
        ]
    results = fetch(f"https://api.kaggle.com/v1/datasets/list?search={q}&page={page}")
    return [(r["ref"], r.get("licenseName") or "Check terms") for r in results]


def remote_preview(provider, ref):
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", ref) or ".." in ref:
        raise ValueError("Expected owner/dataset.")
    if provider == "Hugging Face":
        endpoint = "https://datasets-server.huggingface.co/"
        splits = fetch(endpoint + "splits?" + urllib.parse.urlencode({"dataset": ref}))[
            "splits"
        ]
        train = next((s for s in splits if s["split"] == "train"), None)
        if not train:
            raise ValueError(
                "No train split available. Inspect the source before importing."
            )
        params = {k: train[k] for k in ("config", "split")}
        params.update(dataset=ref, offset=0, length=20)
        result = fetch(endpoint + "rows?" + urllib.parse.urlencode(params))
        return [
            r["row"] for r in result["rows"]
        ], f"{ref} · {train['config']} · train preview"
    files = fetch("https://api.kaggle.com/v1/datasets/list/" + ref)["datasetFiles"]
    file = next(
        (
            f["name"]
            for f in files
            if f["name"].lower().endswith((".csv", ".jsonl", ".json"))
            and f.get("totalBytes", 0) <= LIMIT
        ),
        None,
    )
    if not file:
        raise ValueError(
            "No small public CSV or JSON file found. Open source to inspect files."
        )
    raw = fetch(
        "https://api.kaggle.com/v1/datasets/download/"
        + ref
        + "/"
        + urllib.parse.quote(file, safe=""),
        True,
    )
    if raw.startswith(b"PK"):
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if len(z.infolist()) != 1 or z.infolist()[0].file_size > LIMIT:
                raise ValueError("Choose a single small file from the source.")
            raw = z.read(z.infolist()[0])
    return parse_file(file, raw), ref + " · " + file
