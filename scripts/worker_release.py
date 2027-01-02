"""Resolve native ASR from a trusted distribution inventory, never from model source."""
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import tempfile
from urllib.parse import urlsplit
from urllib.request import urlopen

import native_engines

BUNDLED = Path(__file__).with_name("cke-workers.json")
MODELS = ("tiny", "whisper", "parakeet", "cohere", "cohere-2", "cohere-nano")
MAX_BYTES = 12 * 1024**3


def inventory():
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    local = config / "linuxutilities/cke-workers.json"
    path = local if local.exists() else BUNDLED
    if not path.exists():
        return {}
    rows = json.loads(path.read_text())
    if not isinstance(rows, dict):
        raise ValueError("Invalid CKE release inventory")
    return rows


def release(key):
    row = inventory().get(key)
    if key not in MODELS or not isinstance(row, dict):
        return None
    if row.get("arch") != platform.machine():
        return None
    if not re.fullmatch("[0-9a-f]{64}", str(row.get("sha256", ""))):
        raise ValueError("Missing trusted worker inventory digest")
    minimum = row.get("glibc", "0.0")
    if not isinstance(minimum, str) or not re.fullmatch(r"[0-9]+\.[0-9]+", minimum):
        raise ValueError("Invalid worker platform")
    libc, version = platform.libc_ver()
    if libc != "glibc" or tuple(map(int, version.split("."))) < tuple(map(int, minimum.split("."))):
        return None
    source = row.get("source")
    if not isinstance(source, str) or not (source.startswith("/") or source.startswith("https://")):
        raise ValueError("Expected a local release directory or HTTPS release URL")
    return row


def download(base, folder, digest):
    """Only request paths covered by the independently pinned checksum list."""
    total = 0

    def fetch(name, expected, limit):
        nonlocal total
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        sha = hashlib.sha256()
        with urlopen(base.rstrip("/") + "/" + name, timeout=60) as response, target.open("xb") as out:
            if urlsplit(response.geturl()).scheme != "https":
                raise ValueError("Insecure release redirect")
            while chunk := response.read(1024 * 1024):
                total += len(chunk)
                if total > MAX_BYTES or out.tell() + len(chunk) > limit:
                    raise ValueError("Release exceeds size limit")
                sha.update(chunk)
                out.write(chunk)
        if sha.hexdigest() != expected:
            raise ValueError("Worker checksum mismatch")

    fetch("SHA256SUMS", digest, 1024 * 1024)
    for line in (folder / "SHA256SUMS").read_text().splitlines():
        match = re.fullmatch(r"([a-f0-9]{64})  ([a-zA-Z0-9_.+/-]+)", line)
        if not match or set(match[2].split("/")) & {"", ".", ".."}:
            raise ValueError("Invalid worker inventory path")
        fetch(match[2], match[1], MAX_BYTES)
    (folder / "worker").chmod(0o700)


def provision(key="whisper"):
    row = release(key)
    if not row:
        raise ValueError("No compatible native CKE release for this computer")
    name = "cke-" + key
    digest = row["sha256"]
    existing = dict(line.split("\t", 1) for line in native_engines.command("list").splitlines())
    if name in existing:
        native_engines.command("verify-pinned", name, digest)
        return name
    with tempfile.TemporaryDirectory(prefix="cke-release-") as temp:
        source = row["source"]
        if source.startswith("https://"):
            download(source, Path(temp), digest)
            source = temp
        native_engines.command("install-pinned", name, source, digest)
    return name


def setup():
    # Never replace a custom deployment or select a different model on an upgrade.
    if native_engines.command("list").strip():
        return "Existing native speech workers preserved."
    if not release("whisper"):
        return "No compatible native speech release in this distribution. Existing voice settings preserved."
    return "Installed and verified " + provision()


if __name__ == "__main__":
    import subprocess
    import sys
    try:
        print(setup())
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(f"Native CKE setup failed: {exc}")
