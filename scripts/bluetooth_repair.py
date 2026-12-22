"""Explicit headset recovery. Never pair, forget, or change device trust."""
from pathlib import Path
import fcntl
import os
import re
import subprocess as sp
import sys
import time

HERE = Path(__file__).resolve().parent


def run(*cmd, timeout=20):
    result = sp.run(cmd, text=True, capture_output=True, timeout=timeout,
                    env=dict(os.environ, LC_ALL="C"))
    if result.returncode:
        error = (result.stderr or result.stdout).strip().splitlines()
        raise ValueError(error[-1] if error else f"{cmd[0]} did not finish successfully.")
    return result.stdout


def scan():
    run("bluetoothctl", "--timeout", "8", "scan", "on")


def reconnect():
    paired = run("bluetoothctl", "devices", "Paired")
    candidates = []
    for row in paired.splitlines():
        match = re.fullmatch(r"Device ([0-9A-Fa-f:]{17}) (.+)", row)
        if not match:
            continue
        mac, name = match.groups()
        info = run("bluetoothctl", "info", mac)
        if re.search(r"UUID: (Audio Sink|Headset|Handsfree)\b", info):
            if "Connected: yes" in info:
                return f"{name} is connected."
            candidates.append((mac, name))
    if len(candidates) != 1:
        raise ValueError("Choose a headset in Pair or connect." if candidates else
                         "No paired headset found. Put it in pairing mode and choose Pair or connect.")
    mac, name = candidates[0]
    for attempt in range(2):
        try:
            run("bluetoothctl", "connect", mac)
        except ValueError:
            if attempt:
                break
            scan()
            continue
        if "Connected: yes" in run("bluetoothctl", "info", mac):
            return f"{name} is connected."
        if not attempt:
            scan()
    raise ValueError(f"Could not connect to {name}. Wake it, then use Pair or connect.")


def recover(action):
    if action == "reconnect":
        return reconnect()
    if action == "ui":
        run(str(HERE / "bluetooth_refresh.sh"), "ui")
        return "Reopened Bluetooth Manager. Select the current device entry."
    if action == "scan":
        scan()
        return "Scan complete. Choose Pair or connect to see nearby devices."
    if action == "audio":
        run(str(HERE / "audio_bt_profile.sh"), "repair", timeout=60)
        return "Audio repair completed. " + reconnect()
    if action == "driver":
        if not Path("/sys/module/btusb").exists():
            raise ValueError("This adapter does not have an active btusb driver.")
        # Fixed system binaries only. One authentication prompt covers unload and reload.
        run("/usr/bin/pkexec", "/bin/sh", "-ec",
            "/usr/sbin/modprobe -r btusb && /usr/sbin/modprobe btusb", timeout=100)
    elif action == "power":
        run("bluetoothctl", "power", "off")
    else:
        raise ValueError("Unknown recovery action.")
    for _ in range(8):
        time.sleep(1)
        try:
            run("bluetoothctl", "power", "on", timeout=4)
            if "Powered: yes" in run("bluetoothctl", "show"):
                break
        except (ValueError, sp.TimeoutExpired):
            continue
    else:
        raise ValueError("Bluetooth did not come back on. Check the hardware switch.")
    return "Adapter restarted. " + reconnect()


if __name__ == "__main__":
    try:
        folder = Path(os.getenv("XDG_RUNTIME_DIR", Path.home() / ".cache")) / "linuxutilities"
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / "bluetooth.lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            print(recover(sys.argv[1] if len(sys.argv)>1 else ""))
    except BlockingIOError:
        sys.exit("Bluetooth recovery is already running.")
    except sp.TimeoutExpired:
        sys.exit("Bluetooth timed out. Check the headset and try again.")
    except (ValueError, OSError) as exc:
        sys.exit(str(exc))
