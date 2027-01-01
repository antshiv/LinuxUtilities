"""Pair a fetch-only laptop with the managed Gitea primary and replica."""

import argparse
import fcntl
import hashlib
import ipaddress
import json
import os
import re
import shlex
import socket
import subprocess as sp
import sys
from pathlib import Path

from forge_setup import add

HERE = Path(__file__).resolve().parent
BASE = Path.home() / ".config/linuxutilities"
CONFIG = BASE / "forge.json"
DEFAULTS = ("antshiv/LinuxUtilities", "p3", "ryzen")
SSH = [
    "ssh",
    "-oBatchMode=yes",
    "-oStrictHostKeyChecking=yes",
    "-oForwardAgent=no",
    "-oConnectTimeout=8",
]


def validate(project, primary, fallback):
    parts = project.split("/")
    if len(parts) != 2 or any(
        not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", x) or ".." in x for x in parts
    ):
        raise ValueError("Use owner/repository")
    if primary.lower() == fallback.lower() or any(
        not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", h) for h in (primary, fallback)
    ):
        raise ValueError("Enter two distinct trusted SSH host aliases")
    return parts[1]


def server(host, project, title="", public=""):
    command = shlex.join(["python3", "-I", "-", project, title, public])
    result = sp.run(
        [*SSH, host, command],
        input=(HERE / "forge_deploy_key.py").read_text(),
        capture_output=True,
        text=True,
        timeout=80,
        check=False,
    )
    if result.returncode:
        raise ValueError(
            f"{host}: check trusted SSH access, managed Forge helper and repository permissions. Retry after correcting access."
        )
    ip, pin, status = json.loads(result.stdout)
    address = ipaddress.IPv4Address(ip)
    if not address.is_private or not re.fullmatch(
        r"ssh-ed25519 [A-Za-z0-9+/]{68}", pin
    ):
        raise ValueError("Invalid private endpoint or SSH host key")
    print(host, str(address), status, flush=True)
    return str(address), pin


def save_once(path, data):
    if path.is_symlink():
        raise ValueError(f"Linked file refused: {path}")
    if path.exists():
        if path.read_text() != data:
            raise ValueError(f"Settings or host keys changed. Review {path}")
        return
    with path.open("x") as out:
        out.write(data)


def prepare(folder, hosts, fallback, project):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if folder.is_symlink() or folder.stat().st_mode & 0o077:
        raise ValueError("Use a private device directory")
    key = folder / "device"
    if key.is_symlink() or key.with_suffix(".pub").is_symlink():
        raise ValueError("Linked key refused")
    save_once(
        folder / "known_hosts", "".join(f"[{ip}]:2222 {pin}\n" for ip, pin in hosts)
    )
    config = folder / "ssh_config"
    proxy = shlex.join([*SSH, "-W", "%h:%p", fallback])
    save_once(
        config,
        f'''Host {hosts[0][0]} {hosts[1][0]}
    User git
    Port 2222
    IdentitiesOnly yes
    IdentityAgent none
    IdentityFile "{key}"
    UserKnownHostsFile "{folder}/known_hosts"
    GlobalKnownHostsFile /dev/null
    HostKeyAlgorithms ssh-ed25519
    StrictHostKeyChecking yes
    BatchMode yes
    ForwardAgent no
    ConnectTimeout 12
Host {hosts[0][0]}
    ProxyCommand {proxy}
''',
    )
    save_once(folder / "repository", project + "\n")
    if not key.exists() and key.with_suffix(".pub").exists():
        raise ValueError("Private key missing. Review existing deploy keys first.")
    if not key.exists():
        sp.run(
            [
                "ssh-keygen",
                "-q",
                "-t",
                "ed25519",
                "-N",
                "",
                "-C",
                "LinuxUtilities read-only cache",
                "-f",
                key,
            ],
            check=True,
            stdin=sp.DEVNULL,
        )
    public = sp.check_output(["ssh-keygen", "-y", "-P", "", "-f", key], text=True)
    return config, " ".join(public.split()[:2])


def enroll(project, primary, fallback, check=False, sync=False):
    name = validate(project, primary, fallback)
    aliases = (primary, fallback)
    hosts = [server(h, project) for h in aliases]
    if hosts[0][0] == hosts[1][0] or hosts[0][1] == hosts[1][1]:
        raise ValueError("The two servers must have separate addresses and keys")
    if check:
        print(
            "Managed servers and repositories found. Git access is verified during registration."
        )
        return
    folder = BASE / "forge-devices" / name
    urls = [f"ssh://git@{ip}:2222/{project}.git" for ip, _ in hosts]
    if CONFIG.is_symlink():
        raise ValueError("Linked configuration refused")
    existing = (
        json.loads(CONFIG.read_text())
        if CONFIG.exists()
        else {"repositories": {}, "root": "~/.local/share/linuxutilities/forge"}
    )
    for entry in existing["repositories"].values():
        if set(entry) - {"primary", "fallback", "ssh", "fallback_ssh"}:
            raise ValueError("Use a separate fetch-only configuration")
    config, public = prepare(folder, hosts, fallback, project)
    add(CONFIG, name, *urls, config, validate_only=True)
    tag = hashlib.sha256(public.encode()).hexdigest()[:12]
    title = f"LinuxUtilities-{socket.gethostname()[:40]}-{tag}"
    print("Read-only deploy key", title, flush=True)
    for host, expected, url in zip(aliases, hosts, urls, strict=True):
        if server(host, project, title, public) != expected:
            raise ValueError("Server changed during registration")
        env = dict(
            os.environ,
            GIT_SSH_COMMAND=shlex.join(["ssh", "-F", str(config)]),
            GIT_TERMINAL_PROMPT="0",
        )
        result = sp.run(
            ["git", "ls-remote", "--exit-code", url, "refs/heads/main"],
            env=env,
            text=True,
            capture_output=True,
            timeout=35,
            check=False,
        )
        if result.returncode:
            raise ValueError(
                f"{host}: key submitted but Git could not read main. Check routing and retry."
            )
        print(host, "main", result.stdout.split()[0][:12], flush=True)
    add(CONFIG, name, *urls, config)
    print("Verified both copies. Fetch-only configuration saved.", flush=True)
    if sync:
        sp.run(["bash", HERE / "install_forge_sync.sh"], check=True)
    else:
        print("Run linuxutilities forge install to enable automatic fetching.")


def gui():
    import gi

    gi.require_version("Gtk", "3.0")
    import threading

    import network_brand
    from gi.repository import GLib, Gtk

    win = Gtk.Window(title="LinuxUtilities · Gitea")
    win.connect("destroy", Gtk.main_quit)
    network_brand.apply(win)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin=20, spacing=10)
    win.add(box)
    network_brand.header(box, "GITEA")

    def label(text):
        item = Gtk.Label(
            label=text, xalign=0, wrap=True, selectable=True, max_width_chars=64
        )
        box.add(item)
        return item

    label(
        "Connect a read-only cache to two managed Forge servers. Both need trusted SSH access. The replica routes Git traffic to the primary."
    )
    fields = []
    for title, default in zip(
        ("Repository", "Primary SSH alias", "Replica SSH alias"), DEFAULTS, strict=True
    ):
        row = Gtk.Box(spacing=12)
        box.add(row)
        row.add(Gtk.Label(label=title))
        entry = Gtk.Entry(text=default, hexpand=True)
        row.pack_end(entry, True, True, 0)
        fields.append(entry)
    label(
        "Register creates a local key and adds its public half to both repositories. Your checkout and GitHub remote stay unchanged."
    )
    sync = Gtk.CheckButton(
        label="Enable automatic fetching for all configured caches every 3 minutes"
    )
    box.add(sync)
    actions = Gtk.Box(spacing=8)
    box.add(actions)
    status = label(
        "Check servers before registering. This requires the managed Forge helper."
    )

    def run(_, action):
        argv = [
            sys.executable,
            str(HERE / "forge_enroll.py"),
        ]
        if action == "check":
            argv.append("--check")
        elif action == "status":
            argv = [str(HERE.parent / "linuxutilities"), "forge", "status"]
        elif sync.get_active():
            argv.append("--sync")
        if action != "status":
            argv.extend(["--", *(e.get_text().strip() for e in fields)])
        actions.set_sensitive(False)
        status.set_text("Working…")

        def finish(text):
            status.set_text(text)
            actions.set_sensitive(True)

        def work():
            try:
                proc = sp.run(
                    argv, stdout=sp.PIPE, stderr=sp.STDOUT, text=True, check=False
                )
                text = proc.stdout.strip()
                if proc.returncode:
                    text += "\nAction incomplete. Review the details above."
            except OSError as exc:
                text = str(exc)
            GLib.idle_add(finish, text)

        threading.Thread(target=work, daemon=True).start()

    for caption, action in [
        ("Check servers", "check"),
        ("Register read-only key", "register"),
        ("Cache status", "status"),
    ]:
        button = Gtk.Button(label=caption)
        button.connect("clicked", run, action)
        actions.add(button)
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for field, default in zip(("project", "primary", "replica"), DEFAULTS, strict=True):
        parser.add_argument(field, nargs="?", default=default)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Read server information without registering a key",
    )
    parser.add_argument(
        "--sync",
        action="store_true",
        help="Enable the user timer for all configured caches",
    )
    parser.add_argument("--gui", action="store_true")
    args = parser.parse_args()
    if args.gui:
        gui()
    else:
        try:
            BASE.mkdir(mode=0o700, parents=True, exist_ok=True)
            with (BASE / "forge-enroll.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                enroll(args.project, args.primary, args.replica, args.check, args.sync)
        except (OSError, ValueError, TypeError, KeyError, sp.SubprocessError) as exc:
            sys.exit(str(exc))
