"""Build the same CKE revision in source and standalone voice installations."""

import subprocess as sp
import tempfile
from pathlib import Path

URL = "https://github.com/C-Kernel-Engine/C-Kernel-Engine.git"
REVISION = "765d0d8031262603ea4ede820dc4bfffda99257c"
WHISPER = "e37978b90ca9030d5170a5c07aadb050351a65bb"
MODULE = Path(__file__).resolve().parents[1] / "third_party/C-Kernel-Engine"


def revision(folder):
    if not (folder / ".git").exists():
        return ""
    return sp.check_output(
        ["git", "-C", folder, "rev-parse", "HEAD"], text=True, timeout=6
    ).strip()


def checkout(dest):
    if dest.exists():
        if revision(dest) != REVISION:
            raise ValueError(
                "Existing CKE checkout differs from the release pin. Preserve custom work before changing revisions."
            )
        return
    source = MODULE.as_uri() if revision(MODULE) == REVISION else URL
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        folder = Path(tmp) / "cke"
        sp.run(["git", "init", "-q", folder], check=True)

        def git(*args):
            sp.run(["git", "-C", folder, *args], check=True)

        git("remote", "add", "origin", URL)
        git("fetch", "--depth=1", "--no-tags", source, REVISION)
        git("checkout", "--detach", "-q", REVISION)
        if revision(folder) != REVISION:
            raise ValueError("Unexpected CKE revision")
        folder.rename(dest)


# These source recipes at REVISION need a framework for conversion or text
# preparation. Native release deployment never calls these recipes.
TORCH_BUILDS = frozenset({
    "whisper", "parakeet", "cohere-nano", "cohere-2", "kokoro", "tabpfn",
})


def require_build_tools(key, allowed=False):
    if key in TORCH_BUILDS and not allowed:
        raise ValueError(
            f"Local {key} preparation downloads PyTorch. Use a prepared native "
            "release where available, or explicitly opt in with --build-tools."
        )
