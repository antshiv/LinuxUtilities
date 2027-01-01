"""Stop and archive a dedicated LinuxUtilities installation after local confirmation."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile

BASE = Path("/etc/wireguard")
SYSTEM = Path("/etc/systemd/system")
LIB = Path("/usr/local/libexec")


def plan(role, dev, hub):
    if role not in ("hub", "client") or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,14}", dev):
        raise ValueError("Invalid managed interface")
    conf = BASE / (dev + ".conf")
    text = conf.read_text()
    if not text.startswith(f"[Interface]\n# LinuxUtilities managed {role} v1\n"):
        raise ValueError("This configuration is not owned by this installer. Nothing removed.")
    files = [conf]
    if role == "hub":
        if dev != "luwg0" or "[peer]" in text.lower():
            raise ValueError("Revoke all devices on the managed hub before retiring it.")
        cfg = BASE / "linuxutilities-directory.json"
        files += [BASE / "luwg0.nft", BASE / "luwg0.previous", LIB / "linuxutilities-vpn-directory"]
        services = ["linuxutilities-vpn-snapshot.timer", "linuxutilities-vpn-directory.service"]
        files.append(SYSTEM / "linuxutilities-vpn-snapshot.service")
    else:
        cfg = BASE / "linuxutilities.json"
        services = ["linuxutilities-wireguard.timer"]
        files += [LIB / "linuxutilities-wireguard", SYSTEM / "linuxutilities-wireguard.service"]
    data = json.loads(cfg.read_text())
    if data["interface"] != dev or data["hub"] != hub:
        raise ValueError("Hub or interface changed. Reopen network setup.")
    if role == "client":
        if (text.count("[Peer]") != 1 or f"PublicKey = {data['peer']}" not in text.splitlines()
                or f"AllowedIPs = {hub}/32" not in text.splitlines()
                or re.search(r"(?im)^\s*(?:Pre|Post)(?:Up|Down)\s*=", text)):
            raise ValueError("Client profile was customized. Review it manually.")
    if Path("/sys/class/net", dev).exists():
        live = sp.check_output(["wg", "show", dev, "peers"], text=True).split()
        if live != ([] if role == "hub" else [data["peer"]]):
            raise ValueError("Live peer list changed. Nothing removed.")
    files += [cfg, *(SYSTEM / name for name in services)]
    if any(p.is_symlink() or (p.exists() and not p.is_file()) for p in files):
        raise ValueError("Unexpected managed file type")
    return files, services


def retire(role, dev, hub):
    import shutil
    if os.geteuid() != 0:
        raise ValueError("Administrator authentication required")
    os.umask(0o077)
    prefix = "linuxutilities-" + ("directory" if role == "hub" else "wireguard")
    with open("/run/" + prefix + ".lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        files, services = plan(role, dev, hub)
        archive = Path(tempfile.mkdtemp(prefix="retired-", dir=BASE))
        # Finish the private backup before taking anything offline.
        print("Private configuration backup:", archive, flush=True)
        existing = [p for p in files if p.exists()]
        for p in existing:
            shutil.copy2(p, archive / p.name)
        def ctl(*args):
            sp.run(["systemctl", *args], check=True, timeout=60)
        ctl("disable", "--now", *services)
        ctl("stop", "linuxutilities-vpn-snapshot.service" if role == "hub"
            else "linuxutilities-wireguard.service")
        ctl("disable", "--now", "wg-quick@" + dev)
        if Path("/sys/class/net", dev).exists():
            raise ValueError("Interface still active. Preserved configuration.")
        for p in existing:
            p.unlink()
        state = "/run/linuxutilities-vpn/devices.json" if role == "hub" else "/run/linuxutilities-wireguard.json"
        Path(state).unlink(missing_ok=True)
        ctl("daemon-reload")


if __name__ == "__main__":
    os.environ.clear()
    os.environ.update(PATH="/usr/sbin:/usr/bin:/sbin:/bin", LC_ALL="C")
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=("client", "hub"))
    parser.add_argument("interface")
    parser.add_argument("hub")
    args = parser.parse_args()
    try:
        retire(args.role, args.interface, args.hub)
    except (ValueError, OSError, KeyError, sp.SubprocessError) as exc:
        sys.exit(str(exc))
