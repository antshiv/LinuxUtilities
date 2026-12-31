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
        names = rows.fieldnames or []
        if not all(k.strip() for k in names) or len(set(names)) != len(names):
            raise ValueError("CSV columns must have distinct, nonempty names.")
    elif suffix == ".jsonl":
        rows = (json.loads(line) for line in text.splitlines() if line.strip())
    elif suffix == ".json":
        rows = json.loads(text)
        if not isinstance(rows, list):
            raise ValueError("Expected a JSON array of records.")
    else:
        raise ValueError("Choose CSV, JSONL or a JSON array.")
    result = []
    for row in rows:
        if not isinstance(row, dict) or not row or None in row:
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
            "text": r[text] if isinstance(r.get(text), str) else "",
            "original": r[label] if isinstance(r.get(label), str) else "",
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


def fetch(url, raw=False, *, headers=None):
    with urllib.request.urlopen(
        urllib.request.Request(url, headers={"User-Agent": "LinuxUtilities/1.0"}),
        timeout=15,
    ) as response:
        if headers is not None:
            headers["link"] = response.headers.get("Link", "")
        payload = response.read(LIMIT + 1)
    if len(payload) > LIMIT:
        raise ValueError("Preview exceeds 8 MiB. Select a smaller dataset.")
    return payload if raw else json.loads(payload)


# Goal -> HF task, fallback search term, input guide, applicable methods.
# Methods describe the intended run. Only the desktop classifier has a runner.
GOALS = {
    "All tasks": (
        "",
        "",
        "Choose a goal to check training requirements",
        ("Any method",),
    ),
    "Decision · commands": (
        "text-classification",
        "intent",
        "Phrase + one of nine desktop actions",
        ("CKE FP32",),
    ),
    "Tabular decisions": (
        "tabular-classification",
        "classification",
        "Feature columns + target class",
        ("Classifier",),
    ),
    "Fine-tune an LLM": (
        "",
        "instruct",
        "Messages or instruction + response",
        ("LoRA", "QLoRA", "Full fine-tune"),
    ),
    "Preference tuning": ("", "preference", "Prompt + chosen + rejected", ("DPO",)),
    "Speech recognition": (
        "automatic-speech-recognition",
        "speech",
        "Audio + transcript",
        ("ASR",),
    ),
    "Voice synthesis": ("text-to-speech", "text to speech", "Audio + script", ("TTS",)),
    "Document OCR": ("", "ocr", "Page image + text", ("OCR",)),
    "Image classification": (
        "image-classification",
        "image classification",
        "Image + class label",
        ("Vision",),
    ),
}
SORTS = {
    "Popular": ("downloads", "hottest"),
    "Most liked": ("likes", "votes"),
    "Recently updated": ("lastModified", "updated"),
}


def training_plan(provider, ref, goal, method, engine, rows=None):
    _, _, guide, methods = GOALS[goal]
    if method not in methods:
        raise ValueError("Choose a method for the selected goal.")
    samples = rows or []
    fields = sorted({str(key) for row in samples[:100] for key in row})
    state = "Planning only · no connected trainer"
    if method == "Any method":
        state = "Select a goal"
    elif method == "CKE FP32":
        state = "CKE training unavailable"
        guide += " (" + ", ".join(EXAMPLES) + ")"
        if engine:
            state = "CKE detected · map and validate before training"
            if samples:
                phrase = next(
                    (k for k in ("utterance", "text", "phrase") if k in fields), None
                )
                action = next(
                    (
                        k
                        for k in ("intent", "action", "label", "original")
                        if k in fields
                    ),
                    None,
                )
                if phrase and action:
                    ready = sum(
                        s == "Ready" for _, s in review(mapped(samples, phrase, action))
                    )
                    state = f"{ready}/{len(samples)} eligible with {phrase} + {action} · verify snapshot before training"
    return {
        "version": 1,
        "provider": provider,
        "dataset": ref,
        "goal": goal,
        "method": method,
        "requirements": guide,
        "sample_columns": fields,
        "assessment": state,
    }


def save_plan(plan):
    folder = data.ROOT / "training-plans"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", prefix="plan-", suffix=".json", dir=folder, delete=False
    ) as out:
        json.dump(plan, out, indent=2)
    return Path(out.name)


def search(provider, query="", page=None, goal="All tasks", order="Popular"):
    """Return public metadata and an opaque continuation, never dataset files."""
    task, keyword, _, _ = GOALS[goal]
    hf_sort, kaggle_sort = SORTS[order]
    q = query.strip()
    if provider == "Kaggle":
        keyword = {"preference": "rlhf", "text to speech": "tts"}.get(keyword, keyword)
    if provider == "Kaggle" or not task or keyword == "intent":
        q = (
            " ".join(filter(None, (keyword, q)))
            if keyword.lower() not in q.lower()
            else q
        )
    params = {"search": q} if q else {}
    if provider == "Hugging Face":
        if task:
            params["filter"] = "task_categories:" + task
        params.update(limit=30, sort=hf_sort, direction=-1)
        if page:
            params["cursor"] = page
        headers = {}
        results = fetch(
            "https://huggingface.co/api/datasets?" + urllib.parse.urlencode(params),
            headers=headers,
        )
        link = re.search(r'<([^>]+)>;\s*rel="next"', headers["link"])
        more = (
            urllib.parse.parse_qs(urllib.parse.urlsplit(link[1]).query).get(
                "cursor", [None]
            )[0]
            if link
            else None
        )
    elif provider == "Kaggle":
        params.update(
            page=page or 1,
            sortBy="relevance" if q and order == "Popular" else kaggle_sort,
        )
        results = fetch(
            "https://api.kaggle.com/v1/datasets/list?" + urllib.parse.urlencode(params)
        )
        more = (page or 1) + 1 if len(results) >= 20 else None
    else:
        raise ValueError("Unknown dataset provider.")
    if not isinstance(results, list):
        raise TypeError("Provider did not return a catalog. Try again.")
    rows = []
    for r in results:
        if provider == "Hugging Face":
            tags = r.get("tags") or []
            license_name = next(
                (t[8:] for t in tags if t.startswith("license:")), "Check terms"
            )
            details = [
                t.split(":", 1)[1]
                for t in tags
                if t.startswith(
                    ("task_categories:", "size_categories:", "language:", "format:")
                )
            ]
            if r.get("gated"):
                details.insert(0, "Gated")
            ref = r["id"]
            title = ref
            downloads, updated = r.get("downloads"), r.get("lastModified")
        else:
            ref = r["ref"]
            title = r.get("title") or ref
            license_name = r.get("licenseName") or "Check terms"
            details = [r["subtitle"]] if r.get("subtitle") else []
            if r.get("totalBytes"):
                details.insert(0, f"{r['totalBytes'] / 1024**2:,.2f} MiB")
            downloads, updated = r.get("downloadCount"), r.get("lastUpdated")
        rows.append(
            {
                "ref": ref,
                "title": title,
                "license": license_name,
                "downloads": f"{downloads:,}" if downloads is not None else "—",
                "updated": (updated or "—")[:10],
                "details": " · ".join(details[:6]),
            }
        )
    return rows, more


def remote_preview(provider, ref):
    pattern = (
        r"[\w.-]+(?:/[\w.-]+)?" if provider == "Hugging Face" else r"[\w.-]+/[\w.-]+"
    )
    if not re.fullmatch(pattern, ref) or ".." in ref:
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
