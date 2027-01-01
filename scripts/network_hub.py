"""Bootstrap a dedicated WireGuard hub. Never adopt or overwrite an existing VPN."""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess as sp
import sys

DEV = "luwg0"
BASE = Path("/etc/wireguard")
DIRECTORY = BASE / "linuxutilities-directory.json"
UNIT = "wg-quick@" + DEV
CONF = BASE / (DEV + ".conf")
RULES = BASE / (DEV + ".nft")
PRIVATE = tuple(map(ipaddress.IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))


def lan_addresses():
    info = json.loads(sp.check_output(["ip", "-j", "-4", "addr", "show", "up"], timeout=4))
    return [a["local"] for d in info if not d["ifname"].startswith(("docker", "br-", "veth", "lo"))
            for a in d["addr_info"] if any(ipaddress.IPv4Address(a["local"]) in n for n in PRIVATE)]


def networks():
    rows = json.loads(sp.check_output(["ip", "-j", "-4", "route", "show", "table", "all"], timeout=4))
    return [ipaddress.IPv4Network(r["dst"]) for r in rows if r.get("dst", "default") != "default"]


def suggest():
    routes = networks()
    for i in range(77, 255):
        net = ipaddress.IPv4Network(f"10.{i}.0.0/24")
        if not any(net.overlaps(r) for r in routes):
            return str(net)
    raise ValueError("Choose a non-overlapping private /24.")


def plan(name, lan, vpn, network, port, count):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}", name):
        raise ValueError("Invalid hub name")
    if not 2 <= count <= 254 or not 1024 <= port <= 65535:
        raise ValueError("Choose 2–254 computers and UDP port 1024–65535.")
    if lan not in lan_addresses():
        raise ValueError("Choose the hub's current private LAN address.")
    if vpn:
        # The installed roaming helper is standalone. Load its validator from
        # the same trusted package when running with Python isolated mode.
        import runpy
        validator = runpy.run_path(str(Path(__file__).with_name("wireguard_link.py")))
        validator["public_endpoint"](vpn)
    net = ipaddress.IPv4Network(network)
    if not 16 <= net.prefixlen <= 30 or not any(net.subnet_of(p) for p in PRIVATE):
        raise ValueError("Use a private subnet from /16 to /30.")
    if count > net.num_addresses - 2:
        raise ValueError("Choose a larger subnet for this many computers.")
    if any(net.overlaps(r) for r in networks()):
        raise ValueError("Network overlaps an existing route. Choose another /24.")
    return dict(interface=DEV, hub=str(net[1]), network=str(net), port=port,
                lan=lan, vpn=vpn, name=name, count=count)


def firewall(cfg, allow_ssh):
    ports = "22, 8787" if allow_ssh else "8787"
    return f"""create table inet lu_private
table inet lu_private {{
 chain input {{
  type filter hook input priority -10; policy accept;
  iifname "{DEV}" ct state established,related accept
  iifname "{DEV}" ip daddr {cfg['hub']} tcp dport {{ {ports} }} accept
  iifname "{DEV}" drop
 }}
 chain forward {{
  type filter hook forward priority -10; policy accept;
  iifname "{DEV}" drop
  oifname "{DEV}" drop
 }}
}}
"""


def configuration(cfg, secret):
    if not re.fullmatch("[A-Za-z0-9+/]{43}=", secret):
        raise ValueError("Key generation failed")
    return f"""[Interface]
# LinuxUtilities managed hub v1
PrivateKey = {secret}
Address = {cfg['hub']}/32
ListenPort = {cfg['port']}
PreUp = nft -f {RULES}
PostDown = nft delete table inet lu_private
"""


def create(path, body):
    with path.open("x") as f:
        f.write(body)


def install(cfg, allow_ssh):
    os.umask(0o077)
    if os.geteuid() != 0:
        raise ValueError("Administrator authentication required")
    if not all(shutil.which(c) for c in ("wg", "wg-quick", "nft", "systemctl")):
        raise ValueError("Install wireguard-tools and nftables first.")
    units = Path("/etc/systemd/system")
    if (any(p.exists() for p in (CONF, RULES, DIRECTORY, Path("/sys/class/net") / DEV,
                                 Path("/usr/local/libexec/linuxutilities-vpn-directory")))
            or list(units.glob("linuxutilities-vpn-*"))):
        raise ValueError("Existing hub or interface detected. No changes made.")
    if sp.run(["nft", "list", "table", "inet", "lu_private"], capture_output=True).returncode == 0:
        raise ValueError("Firewall table already exists.")
    # Check for collisions before installing the hook or enabling a service.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind(("0.0.0.0", cfg["port"]))
    BASE.mkdir(mode=0o700, parents=True, exist_ok=True)
    secret = sp.check_output(["wg", "genkey"], text=True).strip()
    conf = configuration(cfg, secret)
    create(RULES, firewall(cfg, allow_ssh))
    try:
        sp.run(["nft", "--check", "-f", RULES], check=True)
        create(CONF, conf)
    except Exception:
        RULES.unlink()
        raise
    # Keep the directory installer in charge of its own service definitions.
    try:
        sp.run(["systemctl", "enable", "--now", UNIT], check=True)
        sp.run(["bash", Path(__file__).with_name("install_vpn_directory.sh"), DEV,
                cfg["hub"], cfg["network"], cfg["name"], cfg["hub"]], check=True)
    except Exception:
        sp.run(["systemctl", "disable", "--now", "linuxutilities-vpn-snapshot.timer",
                "linuxutilities-vpn-directory.service"], check=False)
        sp.run(["systemctl", "disable", "--now", UNIT], check=False)
        if not (Path("/sys/class/net") / DEV).exists():
            sp.run(["nft", "delete", "table", "inet", "lu_private"], capture_output=True)
            for p in (CONF, RULES, DIRECTORY, Path("/usr/local/libexec/linuxutilities-vpn-directory"),
                      units / "linuxutilities-vpn-snapshot.service", units / "linuxutilities-vpn-snapshot.timer",
                      units / "linuxutilities-vpn-directory.service"):
                p.unlink(missing_ok=True)
            sp.run(["systemctl", "daemon-reload"])
        raise


if __name__ == "__main__":
    os.environ.clear()
    os.environ.update(PATH="/usr/sbin:/usr/bin:/sbin:/bin", LC_ALL="C")
    parser = argparse.ArgumentParser()
    for field in ("name", "lan", "vpn", "network", "port", "count"):
        parser.add_argument(field, type=int if field in ("port", "count") else str)
    parser.add_argument("--ssh", action="store_true")
    args = vars(parser.parse_args())
    if args["vpn"] == "-":
        args["vpn"] = ""
    ssh = args.pop("ssh")
    try:
        install(plan(**args), ssh)
    except (OSError, ValueError, sp.SubprocessError) as exc:
        sys.exit(str(exc))
