"""Validate and atomically update the local Awesome startup profile."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

APPS = ("empty", "terminator", "firefox", "utilities")
SHAPES = ("grid", "rows", "columns", "stack")
KINDS = ("folder", "ssh", "copilot")
SSH = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
TAGS = set("123456789")


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate profile entry {key}.")
        result[key] = value
    return result


def safe(value):
    return isinstance(value, str) and value.strip() == value and value and value.isprintable()


def validate(profile):
    if not isinstance(profile, dict) or profile.keys() - {"login", "tags", "layouts"}:
        raise ValueError("Unrecognized settings. The original profile was left intact.")
    tags, layouts = profile.get("tags"), profile.get("layouts", {})
    if not isinstance(tags, dict) or not isinstance(layouts, dict) or type(profile.get("login", False)) is not bool:
        raise ValueError("Invalid Workday profile.")
    if tags.keys() - TAGS or layouts.keys() - tags.keys():
        raise ValueError("Use workspaces 1 through 9 and assign layouts only to terminals.")
    labels, apps = set(), set()
    for tag, item in tags.items():
        if isinstance(item, str) and item in APPS[2:]:
            if item in apps or tag in layouts:
                raise ValueError(f"Assign {item} to only one workspace without a pane layout.")
            apps.add(item)
            continue
        if not isinstance(item, dict) or not 1 <= len(item) <= 9 or layouts.get(tag, "grid") not in SHAPES:
            raise ValueError(f"Workspace {tag} needs a valid application or 1–9 panes.")
        for label, spec in item.items():
            if not safe(label) or label in labels:
                raise ValueError(f"Workspace {tag} needs a unique name for each pane. Check “{label}”.")
            labels.add(label)
            if not isinstance(spec, dict):
                raise ValueError(f"Invalid settings for {label}.")
            if "ssh" in spec:
                if set(spec) != {"ssh"} or not safe(spec["ssh"]) or not SSH.fullmatch(spec["ssh"]):
                    raise ValueError(f"Use an SSH alias or hostname for {label}, for example p3.")
            else:
                folder = spec.get("folder")
                if (spec.keys() - {"folder", "copilot"} or type(spec.get("copilot", False)) is not bool
                        or not safe(folder) or not (folder.startswith(("/", "~/")) or folder == "~")):
                    raise ValueError(f"Use an absolute path or ~/folder for {label}.")
    return profile


def parse(data):
    return validate(json.loads(data, object_pairs_hook=unique))


def version(data):
    return hashlib.sha256(data).hexdigest() if data is not None else "new"


def read(path):
    return path.read_bytes() if path.exists() else None


def atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temp.write(data)
        temp.flush()
        os.fsync(temp.fileno())
    try:
        os.replace(temp.name, path)
    finally:
        Path(temp.name).unlink(missing_ok=True)


def save(path, profile, expected):
    validate(profile)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        current = read(path)
        if version(current) != expected:
            raise ValueError("Settings changed elsewhere. Reload before saving.")
        if current is not None:
            parse(current)
            atomic(path.with_suffix(".previous.json"), current)
        data = (json.dumps(profile, indent=2, ensure_ascii=False) + "\n").encode()
        atomic(path, data)
        return version(data)


def editor_read(path, previous=False):
    """Tab-separated records for GTK. Keys and values cannot contain control characters."""
    current = read(path)
    if previous:
        data = read(path.with_suffix(".previous.json"))
        if data is None:
            raise ValueError("No previous version yet. Saving an existing layout creates a backup.")
        profile = parse(data)
    else:
        profile = parse(current) if current is not None else {"tags": {}}
    yield f"{version(current)}\t{int(profile.get('login', False))}"
    for tag, item in profile["tags"].items():
        app = "terminator" if isinstance(item, dict) else item
        shape = profile.get("layouts", {}).get(tag, "grid")
        yield f"{tag}\t{APPS.index(app)}\t{SHAPES.index(shape)}"
        if isinstance(item, dict):
            for name, spec in item.items():
                kind = "ssh" if "ssh" in spec else "copilot" if spec.get("copilot") else "folder"
                target = spec.get("ssh", spec.get("folder"))
                yield f"{tag}\t{KINDS.index(kind)}\t{name}\t{target}"


def editor_save(path, data):
    lines = iter(data.splitlines())
    expected, login = next(lines).split("\t")
    tags, layouts = {}, {}
    for line in lines:
        fields = line.split("\t")
        tag, index = fields[:2]
        if len(fields) == 3:
            app = APPS[int(index)]
            tags[tag] = {} if app == "terminator" else app
            if app == "terminator" and fields[2] != "0":
                layouts[tag] = SHAPES[int(fields[2])]
        else:
            _, _, label, target = fields
            kind = KINDS[int(index)]
            if label in tags[tag]:
                raise ValueError(f"Workspace {tag} has more than one pane named “{label}”.")
            spec = {"ssh": target} if kind == "ssh" else {"folder": target}
            if kind == "copilot":
                spec["copilot"] = True
            tags[tag][label] = spec
    return save(path, {"login": login == "1", "tags": tags, "layouts": layouts}, expected)
