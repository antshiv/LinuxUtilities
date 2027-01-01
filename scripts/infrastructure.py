"""Guided onboarding for trusted LinuxUtilities networks. No subnet scanning."""
import argparse
import concurrent.futures
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess as sp

import compute_nodes as compute
import forge_enroll as forge
import vpn_devices

ROOT = Path(__file__).resolve().parents[1]
LU = ROOT / "linuxutilities"
PACKAGES = {
    "apt-get": {"ip": "iproute2", "wg": "wireguard-tools", "ssh": "openssh-client", "git": "git"},
    "dnf": {"ip": "iproute", "wg": "wireguard-tools", "ssh": "openssh-clients", "git": "git"},
    "pacman": {"ip": "iproute2", "wg": "wireguard-tools", "ssh": "openssh", "git": "git"},
}
# Only run on linked, host-key-verified aliases when discovery is explicitly requested.
# No API password, authorization header, user information or private keys cross SSH.
PROBE = """
import contextlib, json, subprocess, sys
from pathlib import Path
ops = Path('/data/cke/forge/ops')
if not (ops/'api.py').is_file():
    print('{}')
    raise SystemExit
sys.path.insert(0, str(ops))
with contextlib.redirect_stdout(None):
    import api
    repos = []
    for n in range(1, 11):
        page = api.call('user/repos?limit=50&page=' + str(n))
        repos.extend(r['full_name'] for r in page if not r.get('archived')
                     and r.get('permissions', {}).get('admin') and r.get('default_branch') == 'main')
        if len(page) < 50:
            break
    replica = subprocess.run(['systemctl','--user','is-active','--quiet','cke-forge-replica.timer']).returncode == 0
print(json.dumps(dict(ip=api.ip, replica=replica, repos=repos)))
"""


def dependencies():
    manager = next((m for m in PACKAGES if shutil.which(m)), None)
    tools = PACKAGES[manager or "apt-get"]
    missing = [tool for tool in tools if not shutil.which(tool)]
    install = []
    if missing and manager:
        install = ["sudo", manager, "-S" if manager == "pacman" else "install"]
        install.extend(tools[t] for t in missing)
    return missing, install


def caches():
    if not forge.CONFIG.exists():
        return {}
    cfg = json.loads(forge.CONFIG.read_text())
    root = Path(cfg["root"]).expanduser()
    rows = {}
    for name, settings in cfg["repositories"].items():
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name):
            raise ValueError("Invalid cache name")
        if set(settings) - {"primary", "fallback", "ssh", "fallback_ssh"}:
            raise ValueError("Use a dedicated fetch-only Forge configuration")
        status = root / (name + ".json")
        item = json.loads(status.read_text()) if status.is_file() else {}
        rows[name] = ("Fetch failed" if item.get("error") else
                      f"{item.get('source')} · {item['main'][:10]}" if item.get("main")
                      else "Registered · no fetch yet")
    return rows


def probe(profile, alias):
    result = {"alias": alias, "ip": profile["nodes"][alias], "status": "SSH unavailable"}
    try:
        opts = compute.ssh(profile, alias)
        proc = sp.run([*opts, "-oClearAllForwardings=yes", alias, "python3 -I -"],
                      input=PROBE, capture_output=True, text=True, timeout=18)
        if proc.returncode:
            if proc.returncode != 255:
                result["status"] = "SSH connected · check Python or Forge helper"
            return result
        server = json.loads(proc.stdout)
        if server == {}:
            result["status"] = "SSH connected"
            return result
        if server["ip"] != result["ip"] or type(server["replica"]) is not bool:
            raise ValueError("Unexpected VPN address")
        if not isinstance(server["repos"], list) or len(server["repos"]) > 500:
            raise ValueError("Invalid repository list")
        projects = set()
        for name in server["repos"]:
            forge.validate(name, "primary", "replica")
            projects.add(name)
        result.update(status="Gitea replica" if server["replica"] else "Gitea primary",
                      repos=sorted(projects), replica=server["replica"])
    except (OSError, ValueError, KeyError, TypeError, sp.SubprocessError):
        result["status"] = "Check SSH mapping or managed Forge response"
    return result


def snapshot(remote=False):
    missing, install = dependencies()
    info = dict(machine=platform.node(), missing=missing, install=install, nodes=[], devices=[],
                network="Join or connect to a WireGuard hub", caches={}, sync=False)
    try:
        info["caches"] = caches()
        if info["caches"]:
            info["sync"] = sp.run(["systemctl", "--user", "is-active", "--quiet",
                                   "linuxutilities-forge.timer"], capture_output=True, timeout=3).returncode == 0
    except (OSError, ValueError, KeyError, TypeError, AttributeError, sp.SubprocessError):
        info["cache_error"] = "Check the local Forge configuration and systemd session"
    try:
        data = (compute.validate_profile(json.loads(compute.PROFILE.read_text()))
                if compute.PROFILE.exists() else compute.discover())
        if not data:
            return info
        if data["interface"] not in compute.interfaces():
            raise ValueError("Missing WireGuard device")
        if not data.get("local_hub"):
            compute.route(data)
        info["network"] = f"{data['interface']} · hub {data['hub']} · route active"
    except (ValueError, OSError, TypeError, KeyError, sp.SubprocessError):
        info["network"] = "WireGuard unavailable · open Network to check the profile and route"
        return info
    try:
        addresses = json.loads(sp.check_output(
            ["ip", "-j", "-4", "address", "show", "dev", data["interface"]], timeout=3))
        info["local_addresses"] = [addr["local"] for dev in addresses for addr in dev["addr_info"]]
    except (OSError, ValueError, TypeError, KeyError, sp.SubprocessError):
        info["local_addresses"] = []
    try:
        info["devices"] = [dict(name=d["name"], ip=d["ip"]) for d in vpn_devices.devices(data)]
    except (ValueError, OSError, TypeError, KeyError, sp.SubprocessError):
        info["directory_error"] = "Hub directory unavailable or expired"
    aliases = sorted(a for a in data["nodes"] if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", a))
    if remote:
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            info["nodes"] = list(pool.map(lambda a: probe(data, a), aliases))
    else:
        info["nodes"] = [dict(alias=a, ip=data["nodes"][a], status="Linked · unchecked") for a in aliases]
    return info


def pairs(info):
    for primary in info["nodes"]:
        if primary.get("replica") is not False:
            continue
        for replica in info["nodes"]:
            if replica.get("replica") is not True or replica["ip"] == primary["ip"]:
                continue
            for project in sorted(set(primary["repos"]) & set(replica["repos"])):
                yield project, primary["alias"], replica["alias"]


def register(project, primary, replica, info):
    selected = (project, primary, replica)
    if selected not in pairs(info):
        raise ValueError("Refresh Gitea discovery and select a shared repository")
    current = snapshot(True)
    for alias in (primary, replica):
        def host(data):
            return next((n for n in data["nodes"] if n["alias"] == alias), None)
        if host(info) != host(current):
            raise ValueError("Server details changed. Refresh Gitea discovery.")
    if selected not in pairs(current):
        raise ValueError("Repository no longer available")
    proc = sp.run([LU, "forge", "register", "--", *selected], capture_output=True, text=True)
    if proc.returncode:
        raise ValueError((proc.stdout + proc.stderr)[-400:])
    return "Verified read-only access to " + project


def clone(name, parent):
    import shlex
    from forge_setup import endpoint
    from urllib.parse import urlsplit

    if name not in caches():
        raise ValueError("Choose a registered repository")
    config = json.loads(forge.CONFIG.read_text())["repositories"][name]
    url = endpoint(config["primary"])
    project = urlsplit(url).path[1:-4]
    folder = forge.BASE / "forge-devices" / name
    if (folder.is_symlink() or (folder / "ssh_config").is_symlink()
            or not (folder / "ssh_config").is_file()
            or (folder / "repository").read_text().strip() != project):
        raise ValueError("Register this device for the selected project first")
    dest = parent.resolve(strict=True) / name
    if dest.exists() or dest.is_symlink():
        raise ValueError("Destination already exists. Choose another parent folder.")
    ssh = shlex.join(["ssh", "-F", str(folder / "ssh_config"), "-oBatchMode=yes",
                      "-oStrictHostKeyChecking=yes", "-oForwardAgent=no"])
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_SSH_COMMAND=ssh)
    proc = sp.run(["git", "clone", "--no-recurse-submodules", "-c", "core.sshCommand=" + ssh,
                   "-c", "remote.origin.pushurl=disabled://read-only", "--", url, str(dest)],
                  env=env, capture_output=True, text=True)
    if proc.returncode:
        raise ValueError("Clone failed. Check the primary connection and free disk space.")
    return "Cloned into " + str(dest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", nargs="?", choices=["status", "discover", "gui"], default="gui")
    args = parser.parse_args()
    if args.action == "gui":
        from infrastructure_panel import show
        show()
    else:
        info = snapshot(args.action == "discover")
        print(json.dumps(dict(info, registrations=list(pairs(info))), indent=2))


if __name__ == "__main__":
    os.umask(0o077)
    main()
