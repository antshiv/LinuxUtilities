"""Check official main without modifying the checkout. Apply only a reviewed fast-forward."""
import fcntl
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "https://github.com/antshiv/LinuxUtilities.git"
SHA = re.compile("[0-9a-f]{40}")


def run(*args, cwd=ROOT, timeout=30):
    result = subprocess.run(args, cwd=cwd, timeout=timeout, text=True,
                            env=dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0"),
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode:
        raise RuntimeError(f"{args[0]} failed. " + result.stderr.strip()[-280:])
    return result.stdout.strip()


def git(*args):
    return run("git", *args)


def check():
    if not (ROOT / ".git").exists():
        raise RuntimeError("Packaged installation. Use the package manager to update.")
    if git("branch", "--show-current") != "main":
        raise RuntimeError("Switch to main before updating.")
    if git("remote", "get-url", "origin") not in (
            SOURCE, SOURCE[:-4], "git@github.com:antshiv/LinuxUtilities.git"):
        raise RuntimeError("Custom origin. Update from your trusted remote manually.")
    head = git("rev-parse", "HEAD")
    remote = run("git", "ls-remote", "--exit-code", SOURCE, "refs/heads/main", timeout=12)
    target = remote.partition("\t")[0]
    if not SHA.fullmatch(target):
        raise RuntimeError("Cannot verify GitHub main.")
    return head, target


def install(expected):
    head, target = check()
    if expected != target or head == target:
        raise RuntimeError("Version changed. Check again before installing.")
    git("fetch", "--no-tags", SOURCE, "refs/heads/main")
    if git("rev-parse", "FETCH_HEAD") != target:
        raise RuntimeError("GitHub changed during download. Check again.")
    if git("merge-base", head, target) != head:
        raise RuntimeError("Local history differs from main. Review it before updating.")
    if git("diff", "--cached", "--name-only") or git("diff", "--name-only", "HEAD", "--",
            "build_linux_control_center.sh"):
        raise RuntimeError("Save staged changes and local build script edits before updating.")
    # Keep non-overlapping local C edits in the preview build as well as the checkout.
    local = set(git("ls-files", "-z", "--modified", "--others", "--exclude-standard",
                    "--", "src/control-center").split("\0")) - {""}
    incoming = set(git("diff", "--no-renames", "--name-only", "-z", head, target).split("\0"))
    if local & incoming:
        raise RuntimeError("Update overlaps local Control Center edits. Save them before updating.")
    with tempfile.TemporaryDirectory(prefix="linuxutilities-update-") as temp:
        stage = Path(temp) / "source"
        git("clone", "--quiet", "--local", "--no-checkout", str(ROOT), str(stage))
        run("git", "checkout", "--quiet", "--detach", target, cwd=stage)
        for name in local:
            src = ROOT / name
            if src.suffix not in (".c", ".h"):
                continue
            if src.is_symlink() or (stage / name).is_symlink():
                raise RuntimeError("Review local source links before updating.")
            if src.is_file():
                (stage / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, stage / name)
            else:
                (stage / name).unlink(missing_ok=True)
        run("bash", "build_linux_control_center.sh", cwd=stage, timeout=180)
        binary = Path("build/bin/linux_control_center")
        destinations = [ROOT / binary]
        installed = Path.home() / "Programs/bin/linux_control_center"
        if installed.is_file() and not installed.is_symlink():
            destinations.append(installed)
        pending = []
        try:
            for path in destinations:
                path.parent.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
                    pending.append((Path(output.name), path))
                    with (stage / binary).open("rb") as compiled:
                        shutil.copyfileobj(compiled, output)
                    os.fchmod(output.fileno(), 0o755)
            if git("branch", "--show-current") != "main" or git("rev-parse", "HEAD") != head:
                raise RuntimeError("Local branch changed. Check again.")
            git("merge", "--ff-only", "--no-autostash", "--no-overwrite-ignore", target)
            for source, path in pending:
                source.replace(path)
        finally:
            for source, _ in pending:
                source.unlink(missing_ok=True)
    return f"Installed {target[:8]}. Close and reopen LinuxUtilities."


def main(args):
    if args == ["check"]:
        head, target = check()
        if head == target:
            print(f"Up to date · main {head[:8]}")
        else:
            print(f"{target}\nGitHub main differs · {head[:8]} → {target[:8]}")
    elif len(args) == 2 and args[0] == "install" and SHA.fullmatch(args[1]):
        lock = Path(git("rev-parse", "--absolute-git-dir")) / "linuxutilities-update.lock"
        with lock.open("a") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            print(install(args[1]))
    else:
        raise RuntimeError("Expected check or install with a reviewed revision.")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(str(exc))
        sys.exit(1)
