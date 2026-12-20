"""Optional per-machine policy for a TRRS mic adapter with an empty headphone jack."""

import json
import os
from pathlib import Path
import subprocess as sp

CONFIG = (
    Path(os.getenv("XDG_CONFIG_HOME", Path.home() / ".config"))
    / "linuxutilities/mic-adapter.json"
)


def pactl(*args):
    return sp.check_output(["pactl", *args], text=True, timeout=3).strip()


def devices(kind):
    return json.loads(pactl("-f", "json", "list", kind))


def microphone(config, sources):
    for source in sources:
        if source["name"] == config["source"] and any(
            p["name"] == config["port"] and p["availability"] == "available"
            for p in source["ports"]
        ):
            return source["name"]


def preferred_mic():
    try:
        if CONFIG.exists():
            return microphone(json.loads(CONFIG.read_text()), devices("sources"))
    except (OSError, sp.SubprocessError, KeyError, ValueError, TypeError):
        return None


def route(config, sources, sinks):
    mic = microphone(config, sources)
    if not mic:
        return False
    speaker = next((s for s in sinks if s["name"] == config["sink"]), None)
    bluetooth = next(
        (s for s in sinks if s["name"].startswith(config["headset"] + ".")), None
    )
    output = bluetooth or speaker
    if output:
        if not bluetooth and speaker["active_port"] != config["speaker"]:
            pactl("set-sink-port", speaker["name"], config["speaker"])
        if pactl("get-default-sink") != output["name"]:
            pactl("set-default-sink", output["name"])
    if pactl("get-default-source") != mic:
        pactl("set-default-source", mic)
    return True


if __name__ == "__main__":
    if not CONFIG.exists():
        raise SystemExit(1)
    config = json.loads(CONFIG.read_text())
    if not route(config, devices("sources"), devices("sinks")):
        raise SystemExit(1)
