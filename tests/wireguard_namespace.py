"""Manual Linux integration test. All links and firewall rules live in throwaway namespaces."""
import json
import os
import socket
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import threading
import time
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import network_hub as hub
import network_setup as setup
import vpn_directory as directory


def run(*args, payload=None):
    return sp.check_output(args, input=payload, text=True, timeout=6).strip()


def exercise(root, children):
    run("ip", "link", "set", "lo", "up")
    run("ip", "addr", "add", "192.168.90.2/24", "dev", "lo")
    dev = hub.DEV
    cfg = dict(interface=dev, name="Hub", hub="10.77.0.1", network="10.77.0.0/24",
               port=51820, lan="192.168.90.2", vpn="1.1.1.1", protected=[], directory_probe=True)
    conf = root / (dev + ".conf")
    directory.SNAP = root / "snapshot"
    hub.RULES = root / "private.nft"
    hub.RULES.write_text(hub.firewall(cfg, False))
    conf.write_text(hub.configuration(cfg, run("wg", "genkey")))
    run("wg-quick", "up", str(conf))
    cfg["peer"] = run("wg", "show", dev, "public-key")
    rows = directory.inventory(cfg, conf.read_text())["devices"]
    for i in range(1, 4):
        child = sp.Popen(["unshare", "-n", "sleep", "50"])
        children.append(child)
        pid = str(child.pid)
        for _ in range(100):
            if os.stat(f"/proc/{pid}/ns/net").st_ino != os.stat("/proc/self/ns/net").st_ino:
                break
            time.sleep(.01)
        else:
            raise RuntimeError("Missing client namespace")
        ns = ["nsenter", "-n", "-t", pid]
        name = "peer" + str(i)
        setup.KEY = root / (name + ".key")
        req = setup.request(name)
        invite = setup.invitation(cfg, cfg, req, rows)
        _, _, addr = setup.check_invite(invite)
        change = SimpleNamespace(action="add", key=req["public"], name=name, ip=addr)
        directory.change(cfg, conf, conf.read_text(), change)
        rows = directory.inventory(cfg, conf.read_text())["devices"]
        run("ip", "link", "add", name, "type", "wireguard")
        run("ip", "link", "set", name, "netns", pid)
        run(*ns, "ip", "addr", "add", addr + "/32", "dev", name)
        run(*ns, "wg", "set", name, "private-key", str(setup.KEY), "peer", cfg["peer"],
            "allowed-ips", cfg["hub"] + "/32", "endpoint", "127.0.0.1:51820")
        run(*ns, "ip", "link", "set", name, "up")
        run(*ns, "ip", "route", "add", cfg["hub"], "dev", name)
    directory.SNAP.write_text(json.dumps(directory.inventory(cfg, conf.read_text())))
    threading.Thread(target=directory.serve, args=(dev, cfg["hub"]), daemon=True).start()
    time.sleep(.2)
    probe = ["curl", "-fsS", "--noproxy", "*", "--max-time", "4", "http://10.77.0.1:8787/devices.json"]
    for child in children:
        result = json.loads(run("nsenter", "-n", "-t", str(child.pid), *probe))
        assert len(result["devices"]) == 4
    current = directory.inventory(cfg, conf.read_text())
    assert all(row["seen"] for row in current["devices"] if row["role"] == "peer")
    # An authorized SSH jump opens a new TCP stream from the hub to a client.
    # Verify the return path without running an actual SSH daemon.
    responder = sp.Popen([*ns, sys.executable, "-c", """
import socket, sys
with socket.socket() as s:
    s.bind((sys.argv[1], 8022))
    s.listen()
    print("ready", flush=True)
    conn, _ = s.accept()
    with conn:
        conn.sendall(b"reply")
""", addr], stdout=sp.PIPE, text=True)
    children.append(responder)
    assert responder.stdout.readline().strip() == "ready"
    with socket.create_connection((addr, 8022), timeout=3) as client:
        assert client.recv(10) == b"reply"
    responder.wait(timeout=3)
    change.action = "remove"
    directory.change(cfg, conf, conf.read_text(), change)
    directory.SNAP.write_text(json.dumps(directory.inventory(cfg, conf.read_text())))
    assert sp.run([*ns, *probe], capture_output=True, timeout=6).returncode != 0
    assert len(json.loads(run("nsenter", "-n", "-t", str(children[0].pid), *probe))["devices"]) == 3
    run("wg-quick", "down", str(conf))
    assert "lu_private" not in run("nft", "list", "tables")
    print("PASS: 3 client handshakes, 4 directory entries, hub TCP replies, revoked client blocked, remaining client online.")


if __name__ == "__main__":
    namespaces = [str(os.stat("/proc/self/ns/" + kind).st_ino) for kind in ("net", "user")]
    if len(sys.argv) == 1 and os.getuid() != 0:
        sys.exit(sp.call(["unshare", "-Urn", sys.executable, __file__, *namespaces]))
    if (len(sys.argv) != 3 or os.getuid() != 0 or any(a == b for a, b in zip(namespaces, sys.argv[1:]))
            or len(json.loads(run("ip", "-j", "link"))) != 1):
        sys.exit("Run without arguments as an ordinary desktop user.")
    os.umask(0o077)
    children = []
    try:
        with tempfile.TemporaryDirectory() as tmp:
            exercise(Path(tmp), children)
    finally:
        for child in children:
            child.terminate()
            child.wait()
