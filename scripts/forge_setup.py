#!/usr/bin/python3
"""Register a fetch-only repository in a user's private Git cache."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import shlex
import tempfile
from urllib.parse import urlsplit


def endpoint(value):
    url = urlsplit(value)
    if (url.scheme != "ssh" or url.username != "git" or url.password is not None
            or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]*", url.hostname or "")
            or url.port == 0 or url.query or url.fragment
            or not re.fullmatch(r"/[\w.-]+/[\w.-]+\.git", url.path)
            or ".." in url.path or "/./" in url.path):
        raise ValueError("Expected ssh://git@host:port/owner/project.git")
    return value


def add(config, name, primary, fallback, ssh_config=None, *, validate_only=False):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name):
        raise ValueError("Invalid cache name")
    entry = {"primary": endpoint(primary), "fallback": endpoint(fallback)}
    if primary == fallback:
        raise ValueError("Use a separate fallback server")
    if ssh_config:
        path = ssh_config.expanduser().resolve(strict=True)
        if not path.is_file():
            raise ValueError("Expected an SSH configuration file")
        command = shlex.join(["ssh", "-F", str(path), "-o", "BatchMode=yes",
                              "-o", "StrictHostKeyChecking=yes", "-o", "ForwardAgent=no"])
        entry.update(ssh=command, fallback_ssh=command)
    config.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with config.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if config.is_symlink():
            raise ValueError("Refusing to replace a linked configuration")
        data = json.loads(config.read_text()) if config.exists() else {
            "root": "~/.local/share/linuxutilities/forge", "repositories": {}}
        repos = data["repositories"]
        if any("upstream" in r or "replica" in r for r in repos.values()):
            raise ValueError("Use a dedicated device configuration")
        if name in repos:
            if repos[name] == entry:
                return
            raise ValueError("Repository already configured. Review forge.json first.")
        if (Path(data["root"]).expanduser() / (name + ".git")).exists():
            raise ValueError("Cache directory already exists")
        if validate_only:
            return
        repos[name] = entry
        with tempfile.NamedTemporaryFile(dir=config.parent, delete=False) as out:
            tmp = Path(out.name)
            try:
                out.write((json.dumps(data, indent=2) + "\n").encode())
                out.flush()
                os.fsync(out.fileno())
                tmp.replace(config)
            finally:
                tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--primary", required=True)
    parser.add_argument("--fallback", required=True)
    parser.add_argument("--ssh-config", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        add(Path.home() / ".config/linuxutilities/forge.json", args.name,
            args.primary, args.fallback, args.ssh_config)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        parser.error(str(exc))
    print("Configured", args.name, "for fetching. Run linuxutilities forge install to enable sync.")
