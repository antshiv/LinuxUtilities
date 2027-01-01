"""Antshiv Network identity shared by the GTK windows."""

import ctypes
import os
from pathlib import Path

from gi.repository import Gdk, GLib, Gtk

BRAND = Path(__file__).resolve().parents[1] / "assets/antshiv"


def apply(window):
    # Register Oswald in this process only. Do not change the desktop font.
    fc = ctypes.CDLL("libfontconfig.so.1")
    fc.FcConfigAppFontAddFile.argtypes = (ctypes.c_void_p, ctypes.c_char_p)
    for font in ("oswald.ttf", "oswald_bold.ttf"):
        fc.FcConfigAppFontAddFile(None, os.fsencode(BRAND / font))
    try:
        window.set_icon_from_file(str(BRAND / "antshiv-robotics-icon-on-dark.svg"))
    except GLib.Error:
        # Minimal desktops may lack the GdkPixbuf SVG loader during setup.
        window.set_icon_name("network-workgroup")
    window.set_name("compute")
    css = Gtk.CssProvider()
    css.load_from_data(b"""
    #compute {background:#171b1a;color:#ffffff}
    #compute label, #compute entry {font-family:Oswald,sans-serif;font-size:16px}
    #compute label.title {font-size:25px;font-weight:bold;letter-spacing:1px}
    #compute .node {background:#232c29;border-radius:10px;padding:8px 12px}
    #compute .meta {color:#c8cdcc}
    #compute .ready {color:#93dbba}
    #compute .err {color:#ff9d91}
    #compute button {background:#35473f;color:#ffffff;border:0;border-radius:8px;padding:7px 12px}
    #compute button:hover {background:#426453}
    #compute button.primary {background:#ffffff;color:#171b1a}
    #compute button.primary label {font-weight:bold}
    """)
    Gtk.StyleContext.add_provider_for_screen(
        Gdk.Screen.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )


def header(parent, title):
    bar = Gtk.Box(spacing=14)
    parent.pack_start(bar, False, False, 0)
    from gi.repository import GdkPixbuf

    try:
        mark = Gtk.Image.new_from_pixbuf(
            GdkPixbuf.Pixbuf.new_from_file_at_scale(
                str(BRAND / "antshiv-robotics-on-dark.svg"), 224, 36, True
            )
        )
    except GLib.Error:
        mark = Gtk.Label(label="ANTSHIV ROBOTICS")
        mark.get_style_context().add_class("title")
    mark.get_accessible().set_name("Antshiv Robotics")
    bar.pack_start(mark, False, False, 0)
    bar.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 0)
    text = Gtk.Label(label=title, xalign=0)
    text.get_style_context().add_class("title")
    bar.pack_start(text, True, True, 0)
    return bar
