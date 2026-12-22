"""Read network status or apply an explicit radio change. Never handle passwords."""
import os
import subprocess as sp
import sys


def run(*args):
    return sp.check_output(args, timeout=5, encoding="utf8", errors="replace",
                           env=dict(os.environ, LC_ALL="C"), stderr=sp.PIPE).strip()


def optional(*args):
    try:
        return run(*args)
    except (OSError, sp.SubprocessError):
        return ""


def describe(kind, power, label, description):
    if power == "off":
        return description
    if kind == "bluetooth":
        names = [row.split(" ", 2)[2] for row in optional("bluetoothctl","devices","Paired").splitlines()
                 if row.startswith("Device ") and len(row.split(" ",2)) == 3]
        if names:
            return description + "\nPaired   ·   " + ", ".join(names)
        return description
    if label != "Connected":
        return description
    device = description.splitlines()[0].rsplit("   ·   ",1)[-1]
    fields = []
    if kind == "wifi":
        rows = optional("nmcli","-t","-f","IN-USE,SIGNAL,FREQ,RATE,SECURITY","device","wifi","list",
                        "ifname",device,"--rescan","no")
        for row in rows.splitlines():
            parts = row.split(":",4)
            if len(parts)==5 and parts[0]=="*":
                _,signal,freq,rate,security=parts
                fields.append(f"Signal {signal}%    ·    {freq}    ·    {security or 'Open network'}    ·    AP rate {rate}")
                break
    addresses = optional("nmcli","-t","-e","no","-f","IP4.ADDRESS,IP6.ADDRESS",
                         "device","show",device)
    for prefix, caption in (("IP4.ADDRESS","IPv4"),("IP6.ADDRESS","IPv6")):
        value = next((r.partition(":")[2] for r in addresses.splitlines() if r.startswith(prefix)), "")
        if value and value not in ("--","unknown"):
            fields.append(caption+"    "+value)
    return "\n".join([description]+fields)


def state(kind):
    if kind == "bluetooth":
        info = run("bluetoothctl", "show")
        if "Powered: no" in info:
            return "off", "Off", "Turn on Bluetooth to connect headphones or a keyboard."
        if "Powered: yes" not in info:
            raise ValueError("No Bluetooth adapter detected.")
        devices = [s.split(" ", 2)[-1] for s in run("bluetoothctl", "devices", "Connected").splitlines()
                   if s.startswith("Device ")]
        return "on", f"On  ·  {len(devices)} connected", "\n".join(devices) or "No devices connected. Pair a device to get started."
    power = "none"
    if kind == "wifi":
        radio = run("nmcli", "radio", "wifi")
        if radio == "disabled":
            return "off", "Off", "Wi-Fi is off. Turn it on to join a network."
        if radio != "enabled":
            raise ValueError("Wi-Fi radio status unavailable.")
        power = "on"
    connections = []
    found = False
    for line in run("nmcli", "-t", "-e", "no", "-f", "TYPE,STATE,DEVICE,CONNECTION", "device", "status").splitlines():
        fields = line.split(":", 3)
        if len(fields) != 4 or fields[0] != kind:
            continue
        found = True
        _, status, device, profile = fields
        if status.startswith("connected"):
            connections.append(f"{profile or device}   ·   {device}")
    if connections:
        return power, "Connected", "\n".join(connections)
    hint = "Choose a nearby network to join." if kind == "wifi" else "Plug in a cable or USB Ethernet adapter."
    return power, ("Disconnected" if found else "No adapter"), hint


def main(kind, action="status"):
    if kind not in ("bluetooth", "ethernet", "wifi"):
        raise ValueError("Unknown network type")
    if action != "status":
        if action not in ("on", "off") or kind == "ethernet":
            raise ValueError("Unsupported radio action")
        cmd = ["bluetoothctl", "power"] if kind == "bluetooth" else ["nmcli", "radio", "wifi"]
        run(*cmd, action)
    power, label, details = state(kind)
    if action != "status" and power != action:
        raise ValueError("Radio change was not confirmed. Check the hardware switch or permissions.")
    print(power, label, describe(kind, power, label, details), sep="\n")


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except sp.CalledProcessError as exc:
        sys.exit(exc.stderr.strip() or "Check the network service and adapter.")
    except (OSError, ValueError, sp.TimeoutExpired) as exc:
        sys.exit(str(exc))
