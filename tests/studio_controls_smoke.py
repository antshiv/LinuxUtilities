"""Run with dbus-run-session -- xvfb-run -a /usr/bin/python3 tests/studio_controls_smoke.py."""

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
with tempfile.TemporaryDirectory() as tmp:
    os.environ["XDG_STATE_HOME"] = tmp
    import studio_prompter as studio
    from studio_camera import parse_controls

    controls = parse_controls("""
    auto_exposure 0x900 (menu) : min=0 max=3 default=3 value=3
        3: Aperture Priority
    exposure_time_absolute 0x901 (int) : min=1 max=500 value=100 flags=inactive
    """)
    assert controls["auto_exposure"]["choices"][3] == "Aperture Priority"
    assert not controls["exposure_time_absolute"]["enabled"]
    r = studio.Reader()
    assert r.register(None) and not r.get_is_remote()
    g = studio.Gdk.Rectangle()
    g.width, g.height = 1024, 600
    r.target = lambda: g
    r.build(hidden=True)

    def send(key, value):
        r.bridge.activate(studio.GLib.Variant("(ss)", (key, value)))

    send("text", "A short test script")
    send("alpha", "35")
    send("passthrough", "True")
    send("command", "toggle")
    send("passthrough", "False")
    send("passthrough", "True")
    send("command", "play")
    r.action("edit")
    r.pos = 27
    r.close()
    assert r.screen.get_visible() and r.playing and not r.panel.get_visible()
    r.action("edit")
    assert r.screen.get_visible() and r.pos == 27
    r.action("faster")
    r.action("play")
    state = json.loads(studio.path.read_text())
    assert state["reader_visible"] and state["speed"] == 62 and state["position"] == 27
    assert state["text"] == "A short test script" and state["passthrough"]
    surface = studio.cairo.ImageSurface(studio.cairo.FORMAT_ARGB32, 1024, 600)
    r.paint(r.screen, studio.cairo.Context(surface))
    assert 88 <= int.from_bytes(surface.get_data()[:4], sys.byteorder) >> 24 <= 90
    r.action("reset")
    r.toggle()
    assert not json.loads(studio.path.read_text())["reader_visible"]
    assert not r.screen.get_visible() and not r.playing and r.pos == 0
    print("Studio controls passed")
