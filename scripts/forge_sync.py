#!/usr/bin/env python3
"""Keep full Git history on each device without touching a developer checkout."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import time


def git(repo, *args, ssh=None):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_SSH_COMMAND=ssh or
               "ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=10")
    return subprocess.check_output(["git", "-C", str(repo), *args], env=env,
                                   text=True, timeout=3600).strip()


def refs(repo, prefix):
    rows = git(repo, "for-each-ref", "--format=%(refname) %(objectname)", prefix)
    return {ref[len(prefix):]: sha for ref, sha in (row.split() for row in rows.splitlines())}


def fetch(repo, url, prefix, ssh=None):
    # Atomic ref updates. Keep independent source namespaces for offline recovery.
    git(repo, "fetch", "-q", "--atomic", "--no-tags", "--no-recurse-submodules",
        "--prune", "--", url, f"+refs/heads/*:{prefix}heads/*",
        f"+refs/tags/*:{prefix}tags/*", ssh=ssh)
    result = refs(repo, prefix)
    if "heads/main" not in result:
        raise ValueError("source has no main")
    return result


def remote_refs(repo, url, ssh):
    rows = git(repo, "ls-remote", "--refs", "--heads", "--tags", url, ssh=ssh)
    return {ref[5:]: sha for sha, ref in (row.split() for row in rows.splitlines())}


def forward(repo, wanted, url, ssh=None):
    """Publish fast-forwards only. Never delete or force-update a peer."""
    current = remote_refs(repo, url, ssh)
    changes = [f"{oid}:refs/{ref}" for ref, oid in wanted.items() if current.get(ref) != oid]
    if changes:
        git(repo, "push", "--atomic", "--quiet", url, *changes, ssh=ssh)
        current = remote_refs(repo, url, ssh)
    if any(current.get(ref) != oid for ref, oid in wanted.items()):
        raise ValueError("peer changed during sync")
    return len(changes)


def sync(repo, cfg):
    repo.mkdir(mode=0o700, exist_ok=True, parents=True)
    if not (repo / "HEAD").exists():
        git(repo, "init", "-q", "--bare", "--initial-branch=main")
    if git(repo, "rev-parse", "--is-bare-repository") != "true":
        raise ValueError("refusing to update a working checkout")
    git(repo, "config", "core.logAllRefUpdates", "always")
    git(repo, "config", "gc.reflogExpireUnreachable", "60.days")
    if cfg.get("upstream"):
        # GitHub supplies the release branch. Never send arbitrary local refs back.
        git(repo, "fetch", "-q", "--no-tags", cfg["upstream"],
            "refs/heads/main:refs/upstream/main")
        upstream = git(repo, "rev-parse", "refs/upstream/main")
        forward(repo, {"heads/main": upstream}, cfg["primary"], cfg.get("ssh"))
        return {"main": upstream, "source": "github"}
    try:
        source = "primary"
        wanted = fetch(repo, cfg[source], "refs/remotes/primary/", cfg.get("ssh"))
    except subprocess.CalledProcessError:
        if not cfg.get("fallback") or cfg.get("replica"):
            raise
        source = "fallback"
        wanted = fetch(repo, cfg[source], "refs/remotes/fallback/", cfg.get("fallback_ssh"))
    if source == "primary" and cfg.get("workspace"):
        workspace = Path(cfg["workspace"]).expanduser()
        device = cfg.get("device", "")
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,30}", device):
            raise ValueError("invalid device name")
        prefix = "refs/heads/travel/" + device + "/"
        topics = refs(workspace, prefix)
        if topics:
            # Only the opted-in device namespace is eligible for upload.
            # Divergence must be resolved explicitly. Never push main or tags.
            uploaded = forward(workspace, {prefix[5:] + k: v for k, v in topics.items()},
                               cfg["primary"], cfg.get("ssh"))
            if uploaded:
                wanted = fetch(repo, cfg[source], "refs/remotes/primary/", cfg.get("ssh"))
    count = 0
    if cfg.get("replica"):
        count = forward(repo, wanted, cfg["replica"], cfg.get("push_ssh"))
    else:
        # Device caches are dedicated bare repositories. Never rewind a local branch.
        current = refs(repo, "refs/")
        for ref, oid in wanted.items():
            dest = "refs/" + ref
            old = current.get(ref)
            if old == oid:
                continue
            if old and (ref.startswith("tags/") or subprocess.run(
                    ["git", "-C", repo, "merge-base", "--is-ancestor", old, oid]).returncode):
                if source == "fallback":
                    continue
                raise ValueError("divergent " + dest)
            git(repo, "update-ref", dest, oid, old or "")
            count += 1
    return {"main": wanted["heads/main"], "source": source, "refs": len(wanted), "updated": count}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    cfg = json.loads(args.config.read_text())
    root = Path(cfg["root"]).expanduser()
    if args.status:
        # Reports are atomically replaced, so reads need no writer lock.
        for name in cfg["repositories"]:
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name):
                raise ValueError("invalid repository name")
            status = root / (name + ".json")
            print(name, status.read_text() if status.exists() else "pending")
        return 0
    root.mkdir(parents=True, exist_ok=True)
    failed = False
    with (root / ".sync.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for name, settings in cfg["repositories"].items():
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name):
                raise ValueError("invalid repository name")
            status = root / (name + ".json")
            try:
                result = sync(root / (name + ".git"), settings)
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                result = {"error": type(exc).__name__}
                failed = True
            result["checked"] = int(time.time())
            tmp = status.with_suffix(".tmp")
            tmp.write_text(json.dumps(result))
            tmp.replace(status)
            print(name, result, flush=True)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
