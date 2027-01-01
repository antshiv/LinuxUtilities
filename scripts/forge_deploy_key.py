"""Run over authenticated SSH on a managed Forge host. Return public data only."""

import contextlib
import json
import sys
from pathlib import Path


def register(call, project, title, public):
    endpoint = f"repos/{project}/keys"
    for item in call(endpoint):
        if item["key"].split()[:2] == public.split():
            if item.get("read_only") is not True:
                raise ValueError("Existing key has write access")
            return "already registered"
        if item["title"] == title:
            raise ValueError("Conflicting deploy key")
    item = call(endpoint, {"title": title, "key": public, "read_only": True})
    if item.get("read_only") is not True or item["key"].split()[:2] != public.split():
        raise ValueError("Unexpected deploy key response")
    return "registered"


if __name__ == "__main__":
    root = Path("/data/cke/forge")
    sys.path.insert(0, str(root / "ops"))
    import api

    project, title, public = sys.argv[1:]
    host_key = (root / "state/data/ssh/gitea.ed25519.pub").read_text().split()[:2]
    with contextlib.redirect_stdout(None):
        if api.call(f"repos/{project}")["archived"]:
            raise ValueError("Archived repository")
        result = register(api.call, project, title, public) if public else "available"
    print(json.dumps([api.ip, " ".join(host_key), result]))
