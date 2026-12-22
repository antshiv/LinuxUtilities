"""Read available PulseAudio/PipeWire routes and select a specific endpoint."""
import json
import subprocess as sp
import sys


def pactl(*args):
    return sp.check_output(["pactl", *args], timeout=4, text=True).strip()


def routes(direction):
    for item in json.loads(pactl("-f", "json", "list", direction + "s")):
        if item["name"].endswith(".monitor"):
            continue
        ports = item.get("ports") or []
        if isinstance(ports, list) and ports and all(p.get("availability") in ("no", "not available") for p in ports):
            continue
        yield item


def report():
    for direction in ("sink", "source"):
        default = pactl("get-default-" + direction)
        for item in routes(direction):
            description = " ".join(item["description"].split()).split("High Definition Audio Controller ")[-1]
            print("ROUTE", direction, int(item["name"] == default), item["name"], description, sep="\t")
            if item["name"] == default and direction == "sink":
                print("FORMAT", item.get("sample_specification", ""))


def select(direction, name):
    available = {item["name"]: item["index"] for item in routes(direction)} if direction in ("sink","source") else {}
    if name not in available:
        raise ValueError("Device unavailable. Refresh and select a connected device.")
    pactl("set-default-" + direction, name)
    if direction == "sink":
        for stream in json.loads(pactl("-f", "json", "list", "sink-inputs")):
            if stream["sink"] != available[name]:
                pactl("move-sink-input", str(stream["index"]), name)


if __name__ == "__main__":
    try:
        if len(sys.argv) == 1:
            report()
        else:
            select(*sys.argv[1:])
    except (ValueError, OSError, sp.SubprocessError) as exc:
        sys.exit(str(exc))
