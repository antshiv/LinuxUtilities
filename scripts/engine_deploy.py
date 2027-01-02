"""Explicit, isolated native CKE builds and user-selected dictation routes."""

import gzip
import http.client
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import shlex
import subprocess as sp
import sys
import tempfile
import time
from urllib.request import urlopen

import native_engines as native
import worker_release

REVISION = "83352d324341414552cd461d8973f613da4f7a68"
ORIGIN = "https://github.com/C-Kernel-Engine/C-Kernel-Engine.git"
TINY = "https://huggingface.co/TelegramMessenger/TinyASR/resolve/0b8ad96c026b90e3d47e20fa2b3d7b0c87a68239/models/en-es-it-pt.tzf.gz"
DIGEST = "93d31b5893148bc52012611ad0075fd84d1b51eee5b32bac8fca39fa1c8afdf3"
CONFIG = (
    Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config") / "linuxutilities"
)
ROUTE = CONFIG / "dictation-route.json"
NAME = r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}"


def progress(message):
    # Keep API replies on stdout clean, including on the remote helper.
    if __name__ == "__main__":
        print(message, file=sys.stderr, flush=True)


def model_format(folder):
    """Only describe evidence from this installed package."""
    try:
        root = Path(folder)
        data = json.loads((root / "manifest.json").read_bytes())
        runtime = root / "runtime"
        if (runtime / "window/model.tzf").is_file():
            with (runtime / "window/model.tzf").open("rb") as src:
                if src.read(4) == b"TZF3":
                    return (
                        "TZF3 · INT8 enabled"
                        if "int8" in data["http"].get("variants", [])
                        else "TZF3"
                    )
        maps = [
            runtime / role / "weights_manifest.map" for role in ("encoder", "decoder")
        ]
        if all(m.is_file() and m.with_name("weights.bump").is_file() for m in maps):
            types = set()
            for m in maps:
                with m.open() as src:
                    for row in src:
                        if row.startswith("#") or "|" not in row:
                            continue
                        dtype = row.split("|", 2)[1].upper()
                        if re.fullmatch(r"(?:BF|FP|Q|INT)[A-Z0-9_]{1,12}", dtype):
                            types.add(dtype)
            return "BUMP" + (" · " + " / ".join(sorted(types)) if types else "")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return "Native CKE"


def whisper_bundle():
    home = Path(
        os.getenv("VOICE_HOME") or Path.home() / ".local/share/linuxutilities/voice"
    )
    for root in (home / "run", Path.home() / ".local/share/voice-cke/current"):
        if root == home / "run":
            if not (home / "ready").is_file():
                continue
        elif not (root / "verified.json").is_file():
            continue
        if all(
            (root / role / file).is_file()
            for role in ("encoder", "decoder")
            for file in (
                "libmodel.so",
                "libckernel_engine.so",
                "weights.bump",
                "weights_manifest.map",
                "config.json",
            )
        ):
            return root.resolve()


def tiny_model(folder):
    folder.mkdir(parents=True)
    (folder / "config.json").write_text('{"archive":"tzf3","circuit":"zipformer_1s"}')
    sha = hashlib.sha256()
    with (
        urlopen(TINY, timeout=90) as response,
        gzip.GzipFile(fileobj=response) as stream,
        (folder / "model.tzf").open("xb") as out,
    ):
        if not response.geturl().startswith("https://"):
            raise ValueError("Unsafe model redirect")
        while block := stream.read(1024 * 1024):
            if out.tell() + len(block) > 45 * 1024 * 1024:
                raise ValueError("Unexpected speech model size")
            sha.update(block)
            out.write(block)
    if sha.hexdigest() != DIGEST:
        raise ValueError("Speech download did not match the approved model")


def build(key, work):
    if key not in ("tiny", "whisper"):
        raise ValueError("No native recipe for this model")
    package = whisper_bundle() if key == "whisper" else work / "package"
    if not package:
        raise ValueError(
            "Whisper needs a prepared model on this computer. Try TinyASR."
        )
    for tool in ("git", "gcc", "make", "pkg-config"):
        if not shutil.which(tool):
            raise ValueError("Missing local build tool: " + tool)
    src = work / "cke"
    env = dict(os.environ, PYTHONNOUSERSITE="1", GIT_TERMINAL_PROMPT="0")

    def run(*args, cwd=src):
        progress("$ " + shlex.join(list(map(str, args))))
        sp.run(args, cwd=cwd, env=env, check=True, timeout=900, stdin=sp.DEVNULL)

    print("1/4  Getting the approved CKE sources…", flush=True)
    src.mkdir()
    local = Path.home() / "Workspace/C-Kernel-Engine"
    origin = ORIGIN
    if (local / ".git").exists() and sp.run(
        ["git", "-C", local, "cat-file", "-e", REVISION], stderr=sp.DEVNULL
    ).returncode == 0:
        origin = local.as_uri()
    run("git", "init", "-q")
    run("git", "fetch", "--quiet", "--no-tags", "--depth=1", origin, REVISION)
    run("git", "checkout", "-q", "--detach", REVISION)
    if (
        sp.check_output(["git", "rev-parse", "HEAD"], cwd=src, text=True).strip()
        != REVISION
    ):
        raise ValueError("Wrong CKE revision")
    print("2/4  Preparing private build tools…", flush=True)
    python = Path("/usr/bin/python3")
    if key == "tiny":
        progress("Downloading TinyASR from TelegramMessenger and checking SHA-256…")
        tiny_model(package / "window")
        run(python, "-m", "venv", work / "tools")
        python = work / "tools/bin/python"
        constraints = work / "constraints.txt"
        constraints.write_text("torch<0\nllama-cpp-python<0\n")
        run(
            python,
            "-m",
            "pip",
            "--isolated",
            "install",
            "--only-binary=:all:",
            "--constraint",
            constraints,
            "numpy<3",
            "jsonschema<5",
        )
    if not Path("/usr/include/microhttpd.h").exists():
        # Download distribution-verified libraries privately. No sudo or system installation.
        libs = work / "libs"
        run("apt-get", "download", "libmicrohttpd-dev", "libmicrohttpd12t64", cwd=work)
        for file in work.glob("*.deb"):
            run("dpkg-deb", "-x", file, libs)
        lib = next((libs / "usr/lib").glob("*/libmicrohttpd.so")).parent
        env.update(
            CPATH=str(libs / "usr/include"),
            LIBRARY_PATH=str(lib),
            LD_LIBRARY_PATH=str(lib),
        )
    env.update(
        CK_HOST_LIBS="-lmicrohttpd -ljson-c", CK_HOST_CFLAGS="-I/usr/include/json-c"
    )
    print("3/4  Compiling for this computer…", flush=True)
    run("make", "-j3", "ck-host-v8")
    release = work / "release"
    run(
        python,
        "version/v8/scripts/compile_worker_v8.py",
        "--package",
        package,
        "--host",
        "build/ck-host-v8",
        "--out",
        release,
    )
    print("4/4  Checking and registering the worker…", flush=True)
    digest = hashlib.sha256((release / "SHA256SUMS").read_bytes()).hexdigest()
    native.command("install-pinned", "cke-" + key, str(release), digest)


def install(key):
    if key not in (*worker_release.MODELS, "tiny"):
        raise ValueError("Choose a speech model")
    name = "cke-" + key
    if name in [p.name for p in native.discover()[0]]:
        progress("Using installed package " + name + ". No build needed.")
        native.command("verify", name)
    elif worker_release.release(key):
        progress("Installing verified release " + name)
        worker_release.provision(key)
    else:
        base = Path.home() / ".cache/linuxutilities"
        base.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=base) as tmp:
            build(key, Path(tmp))
    return name


def check_ready(name):
    import voice_native

    for attempt in range(10):
        try:
            package, pid = voice_native.active()
            if package.name != name:
                raise RuntimeError("The active speech service changed.")
            manifest = (Path(package.path) / "manifest.json").read_bytes()
            port = voice_native.listener(pid)
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
            try:
                connection.request("GET", "/health")
                response = connection.getresponse()
                status = json.loads(response.read(1048576))
                if response.status == 200 and status.get("ready") is True:
                    if (
                        status.get("manifest_sha256")
                        != hashlib.sha256(manifest).hexdigest()
                        or status.get("http") != json.loads(manifest)["http"]
                        or voice_native.active() != (package, pid)
                    ):
                        raise RuntimeError(
                            "Speech service did not match the selected model."
                        )
                    progress(f"GET http://127.0.0.1:{port}/health   200 OK   PID {pid}")
                    progress(
                        f"Verified {name}   ·   {model_format(package.path)}   ·   manifest SHA-256 {hashlib.sha256(manifest).hexdigest()}"
                    )
                    return min(27, voice_native.duration_limit(name))
            finally:
                connection.close()
        except (OSError, ValueError, http.client.HTTPException):
            if attempt == 9:
                raise RuntimeError("The speech service did not respond.")
        time.sleep(0.25)
    raise RuntimeError("The speech service is not ready.")


def ensure_preferred():
    saved = preference()
    if not saved or saved["node"]:
        return
    packages, running, _ = native.discover()
    if running == "":
        activate(saved["name"])
    elif not any(
        p.name == saved["name"] and p.path == running and p.usable for p in packages
    ):
        raise RuntimeError(
            "Speech service changed. Select a model or reset Start+V in AI Engines."
        )


def activate(name):
    packages, running, _ = native.discover()
    selected = next((p for p in packages if p.name == name and p.usable), None)
    if not selected or running is None:
        raise ValueError("Check the installed speech service before starting it.")
    previous = next((p for p in packages if p.path == running), None)
    if running and not previous:
        raise ValueError("Another service is active. Stop it before switching.")
    progress("$ linuxutilities asr verify " + name)
    native.command("verify", name)
    if previous != selected:
        if previous:
            progress("$ linuxutilities asr stop " + previous.name)
            native.command("stop", previous.name)
        try:
            progress(f"$ linuxutilities asr start {name} {native.PORT}")
            progress(native.command("start", name, native.PORT).strip())
            limit = check_ready(name)
        except Exception:
            if native.discover()[1] == selected.path:
                native.command("stop", name)
            if previous:
                progress("Restoring " + previous.name)
                native.command("start", previous.name, native.PORT)
            raise
    else:
        progress("Service already running. Checking its identity…")
        limit = check_ready(name)
    return {"name": name, "title": selected.title.split("  ·  ")[0], "limit": limit}


def preference():
    try:
        data = json.loads(ROUTE.read_text())
        if (
            isinstance(data, dict)
            and all(
                isinstance(data.get(k), str)
                for k in ("name", "title", "node", "address")
            )
            and (
                type(data.get("limit")) is int
                and 1 <= data["limit"] <= 27
                and bool(data["node"]) == bool(data["address"])
            )
        ):
            if re.fullmatch(NAME, data["name"]) and (
                not data["node"] or re.fullmatch(NAME, data["node"])
            ):
                return data
    except (ValueError, OSError):
        pass
    return {}


def save(data):
    CONFIG.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=CONFIG, delete=False) as out:
        json.dump(data, out)
    Path(out.name).replace(ROUTE)
    if data:
        (CONFIG / "voice-overlay").touch(mode=0o600)


def approved_nodes(profile):
    """Keep these grants separate from general-purpose compute access."""
    try:
        rows = json.loads((CONFIG / "speech-computers.json").read_text())
        return {
            key: value
            for key, value in rows.items()
            if re.fullmatch(NAME, key)
            and isinstance(value, dict)
            and value.get("interface") == profile["interface"]
            and value.get("hub") == profile["hub"]
            and value.get("peer_alias") == key
            and key not in profile["nodes"]
        }
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def peer_ssh(grant):
    import peer_access
    import compute_nodes

    if grant["ip"] == grant["hub"]:
        from vpn_devices import devices

        profile = compute_nodes.profile()
        if profile["hub"] != grant["ip"] or profile["interface"] != grant["interface"]:
            raise ValueError("WireGuard hub changed")
        compute_nodes.route(profile)
        if not any(
            r["name"] == grant["name"] and r["role"] == "hub" for r in devices(profile)
        ):
            raise ValueError("Hub identity changed")
        return [
            "ssh",
            *peer_access.identity(grant["peer_alias"]),
            "-B",
            grant["interface"],
            grant["ip"],
        ]
    peer_access.verified(grant)
    return peer_access.command(grant, "ssh")


def approve(profile, name, ip, alias, hub_alias):
    import compute_nodes

    if not re.fullmatch(NAME, alias) or not re.fullmatch(NAME, hub_alias):
        raise ValueError("Select an existing SSH identity")
    grant = dict(
        name=name,
        ip=ip,
        peer_alias=alias,
        hub_alias=hub_alias,
        interface=profile["interface"],
        hub=profile["hub"],
    )
    rows = approved_nodes(profile)
    if alias in profile["nodes"] or alias in rows:
        raise ValueError("This SSH name is already linked.")
    args = peer_ssh(grant)
    sp.run(
        [*args[:-1], "-T", "-oClearAllForwardings=yes", args[-1], "true"],
        check=True,
        capture_output=True,
        timeout=16,
    )
    rows[alias] = grant
    compute_nodes.save_settings(CONFIG / "speech-computers.json", rows, replace=True)


def unlink(profile, alias):
    import compute_nodes

    rows = approved_nodes(profile)
    rows.pop(alias, None)
    compute_nodes.save_settings(CONFIG / "speech-computers.json", rows, replace=True)
    if preference().get("node") == alias:
        save({})


# Send just the worker client. A compute-only machine needs no GUI or full desktop install.
FILES = (
    "engine_deploy.py",
    "native_engines.py",
    "voice_native.py",
    "worker_release.py",
    "asr_worker.sh",
)
BOOTSTRAP = """import json,sys,tempfile,subprocess,pathlib,struct
f=sys.stdin.buffer
n=struct.unpack('!I',f.read(4))[0]
if n>1048576: sys.exit(2)
parts=json.loads(f.read(n))
with tempfile.TemporaryDirectory(prefix='lu-speech-') as d:
 p=pathlib.Path(d)/'scripts'
 p.mkdir()
 for name,body in zip(%r,parts,strict=True):
  (p/name).write_text(body)
 sys.exit(subprocess.run(['/usr/bin/python3','-E','-s',str(p/'engine_deploy.py'),*sys.argv[1:]],input=f.read(1048577),cwd=d).returncode)
""" % (FILES,)


def remote(node, operation, key, audio=None, address=None):
    import compute_nodes, struct, shlex

    if operation not in ("setup", "decode", "inspect", "health") or not re.fullmatch(
        NAME, key
    ):
        raise ValueError("Invalid remote action")
    profile = compute_nodes.validate_profile(
        json.loads(compute_nodes.PROFILE.read_text())
    )
    grant = approved_nodes(profile).get(node)
    ip = grant["ip"] if grant else profile["nodes"].get(node)
    if not ip or not address or ip != address:
        raise ValueError("Computer changed. Reconnect it in AI Engines.")
    if grant:
        *args, host = peer_ssh(grant)
    else:
        args = compute_nodes.ssh(profile, node)
        host = node
    source = json.dumps(
        [Path(__file__).with_name(name).read_text() for name in FILES]
    ).encode()
    payload = struct.pack("!I", len(source)) + source + (audio or b"")
    cmd = shlex.join(["/usr/bin/python3", "-I", "-c", BOOTSTRAP, operation, key])
    result = sp.run(
        [*args, "-T", "-oClearAllForwardings=yes", host, cmd],
        input=payload,
        stdout=sp.PIPE,
        stderr=None if operation in ("setup", "health") else sp.PIPE,
        timeout=1800 if operation == "setup" else 100,
    )
    if result.returncode:
        raise ValueError(
            "Check access and speech setup on "
            + node
            + ". "
            + (result.stderr or b"").decode(errors="replace")[-260:]
        )
    return json.loads(result.stdout)


def remote_transcribe(name, audio):
    data = preference()
    if not data.get("node") or name != "@" + data["node"] + "/" + data["name"]:
        raise ValueError("Voice destination changed. No recording sent.")
    if audio.stat().st_size > 1048576:
        raise ValueError("Recording exceeds the worker limit.")
    reply = remote(
        data["node"], "decode", data["name"], audio.read_bytes(), data["address"]
    )
    if not isinstance(reply.get("text"), str) or not reply["text"].strip():
        raise ValueError("No transcript received")
    return reply["text"], data["title"] + " on " + data["node"], reply["digest"]


def worker(operation, key):
    if operation == "decode":
        import voice_native

        raw = sys.stdin.buffer.read(1048577)
        if not 0 < len(raw) <= 1048576 or not re.fullmatch(NAME, key):
            raise ValueError("Bad audio request")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "note.wav"
            path.write_bytes(raw)
            text, _, digest = voice_native.transcribe(key, path)
            return dict(text=text, digest=digest)
    if operation == "health":
        return dict(limit=check_ready(key))
    if operation == "inspect":
        packages = [p for p in native.discover()[0] if p.usable]
        installed = [p.name for p in packages]
        available = [
            key
            for key in worker_release.MODELS
            if worker_release.release(key)
            or key == "tiny"
            or (key == "whisper" and whisper_bundle())
        ]
        return dict(
            installed=installed,
            available=available,
            formats={p.name: model_format(p.path) for p in packages},
        )
    if operation == "setup":
        # Reserve stdout for the machine-readable reply.
        with os.fdopen(os.dup(1), "w") as response:
            os.dup2(2, 1)
            result = activate(install(key))
            print(json.dumps(result), file=response)
        return None
    raise ValueError("Unknown action")


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["health"]:
            route = preference()
            if not route:
                raise ValueError("Select a Start+V model to check its server.")
            if route["node"]:
                remote(route["node"], "health", route["name"], address=route["address"])
            else:
                check_ready(route["name"])
            progress(
                "Start+V route verified   ·   "
                + route["name"]
                + " on "
                + (route["node"] or "this computer")
            )
        elif len(sys.argv) == 3:
            result = worker(*sys.argv[1:])
            if result is not None:
                print(json.dumps(result))
        elif len(sys.argv) == 5:
            key, node, address, action = sys.argv[1:]
            if node:
                result = remote(node, "setup", key, address=address)
                if result.get("name") != "cke-" + key:
                    raise ValueError("Unexpected model on the selected computer")
            else:
                result = activate(install(key) if action == "install" else key)
            progress("Connecting LinuxUtilities to the verified CKE service…")
            target = dict(result, node=node, address=address)
            save(target)
            if preference() != target:
                raise ValueError("Could not confirm the Start+V route.")
            progress(f"Start+V linked to {result['name']}   ·   {result['limit']}s max")
            print("Ready for Start+V on", node or "this computer")
        else:
            raise ValueError("Choose a model and a computer in AI Engines.")
    except (
        ValueError,
        RuntimeError,
        OSError,
        sp.SubprocessError,
        StopIteration,
    ) as exc:
        print("Could not prepare speech:", exc, file=sys.stderr)
        sys.exit(1)
