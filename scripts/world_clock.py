"""Offline world clocks and meeting-time comparison for LinuxUtilities."""

import json
import math
import os
import random
import re
import tempfile
from datetime import UTC, datetime, timedelta
from functools import cache
from pathlib import Path
from zoneinfo import ZoneInfo, available_timezones

DEFAULTS = [
    ("Vancouver", "America/Vancouver"),
    ("Mumbai", "Asia/Kolkata"),
    ("Darwin", "Australia/Darwin"),
    ("Brisbane", "Australia/Brisbane"),
]
ALIASES = {
    "Asia/Kolkata": "Mumbai|Bombay|New Delhi|Delhi|Bengaluru|Bangalore|Chennai|Hyderabad|Pune|Ahmedabad|Kochi|Goa",
    "America/Vancouver": "Victoria|Surrey|Burnaby",
    "America/Edmonton": "Calgary",
    "America/Toronto": "Ottawa|Montreal",
    "America/Los_Angeles": "Seattle|San Francisco|Portland|San Diego|Las Vegas",
    "America/New_York": "Boston|Washington DC|Miami|Philadelphia|Atlanta",
    "America/Chicago": "Austin|Houston|Dallas",
    "Europe/London": "Manchester|Edinburgh",
    "Europe/Berlin": "Munich|Frankfurt",
    "Asia/Shanghai": "Beijing|Shenzhen",
    "Asia/Dubai": "Abu Dhabi",
    "Asia/Tokyo": "Osaka",
    "Australia/Brisbane": "Gold Coast",
}
SETTINGS = (
    Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config")
    / "linuxutilities/world-clock.json"
)


def catalog():
    zones = available_timezones()
    cities = {
        (z.split("/")[-1].replace("_", " "), z)
        for z in zones
        if ("/" in z or z == "UTC")
        and not z.startswith(("posix/", "right/", "SystemV/"))
    }
    for zone, names in ALIASES.items():
        if zone in zones:
            cities.update((name, zone) for name in names.split("|"))
    return sorted(cities)


def search(cities, query):
    q = query.strip().lower().replace("_", " ")
    hits = [
        (name, z)
        for name, z in cities
        if q in (name + " " + z.replace("_", " ")).lower()
    ]
    return sorted(
        hits,
        key=lambda pair: (
            pair[0].lower() != q,
            not pair[0].lower().startswith(q),
            pair,
        ),
    )[:60]


def load(path, cities):
    if not path.exists():
        return DEFAULTS.copy(), False
    data = json.loads(path.read_text())
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("cities"), list)
        or type(data.get("use_24h")) is not bool
    ):
        raise ValueError("Invalid world clock settings")
    selected = []
    for entry in data["cities"]:
        if (
            not isinstance(entry, list)
            or tuple(entry) not in cities
            or tuple(entry) in selected
        ):
            raise ValueError("Check saved city names and installed time zones")
        selected.append(tuple(entry))
    return selected, data["use_24h"]


def save(path, cities, use_24h):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            json.dump({"cities": cities, "use_24h": use_24h}, f)
            f.flush()
            os.fsync(f.fileno())
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


def clock_text(local, use_24h):
    return (
        local.strftime("%H:%M") if use_24h else local.strftime("%I:%M %p").lstrip("0")
    )


def details(instant, zone, home_date):
    local = instant.astimezone(ZoneInfo(zone))
    days = (local.date() - home_date).days
    day = {-1: "Yesterday", 0: "Today", 1: "Tomorrow"}.get(days, f"{days:+} days")
    offset = local.strftime("%z")
    return (
        local,
        f"{day}  ·  {local:%a, %b} {local.day}",
        f"UTC{offset[:3]}:{offset[3:5]}",
    )


# City aliases have their own locations, even when their clocks share a zone.
LOCATIONS = {
    "Mumbai": (19.08, 72.88),
    "Bombay": (19.08, 72.88),
    "Delhi": (28.65, 77.23),
    "New Delhi": (28.61, 77.21),
    "Bengaluru": (12.97, 77.59),
    "Bangalore": (12.97, 77.59),
    "Chennai": (13.08, 80.27),
    "Hyderabad": (17.39, 78.49),
    "Pune": (18.52, 73.86),
    "Ahmedabad": (23.02, 72.57),
    "Kochi": (9.93, 76.27),
    "Goa": (15.49, 73.83),
    "Victoria": (48.43, -123.37),
    "Surrey": (49.19, -122.85),
    "Burnaby": (49.25, -122.98),
    "Calgary": (51.05, -114.07),
    "Ottawa": (45.42, -75.7),
    "Montreal": (45.5, -73.57),
    "Seattle": (47.61, -122.33),
    "San Francisco": (37.77, -122.42),
    "Portland": (45.52, -122.68),
    "San Diego": (32.72, -117.16),
    "Las Vegas": (36.17, -115.14),
    "Boston": (42.36, -71.06),
    "Washington DC": (38.91, -77.04),
    "Miami": (25.76, -80.19),
    "Philadelphia": (39.95, -75.17),
    "Atlanta": (33.75, -84.39),
    "Austin": (30.27, -97.74),
    "Houston": (29.76, -95.37),
    "Dallas": (32.78, -96.8),
    "Manchester": (53.48, -2.24),
    "Edinburgh": (55.95, -3.19),
    "Munich": (48.14, 11.58),
    "Frankfurt": (50.11, 8.68),
    "Beijing": (39.9, 116.41),
    "Shenzhen": (22.54, 114.06),
    "Abu Dhabi": (24.45, 54.38),
    "Osaka": (34.69, 135.5),
    "Gold Coast": (-28.02, 153.4),
    "Vancouver": (49.28, -123.12),
    "Brisbane": (-27.47, 153.03),
    "Darwin": (-12.46, 130.84),
}


@cache
def zone_locations():
    result = {}

    def degrees(value, digits):
        d, m, s = (
            value[1 : 1 + digits],
            value[1 + digits : 3 + digits],
            value[3 + digits :],
        )
        return (1 if value[0] == "+" else -1) * (
            int(d) + int(m) / 60 + int(s or 0) / 3600
        )

    for table in ("zone1970.tab", "zone.tab"):
        try:
            rows = (Path("/usr/share/zoneinfo") / table).read_text().splitlines()
        except OSError:
            continue
        for row in rows:
            fields = row.split()
            if len(fields) < 3 or row.startswith("#"):
                continue
            match = re.fullmatch(
                r"([+-][0-9]{4}(?:[0-9]{2})?)([+-][0-9]{5}(?:[0-9]{2})?)", fields[1]
            )
            if match:
                result[fields[2]] = (degrees(match[1], 2), degrees(match[2], 3))
    return result


def sunlight(local, location):
    """Return solar elevation and morning/evening at the displayed instant."""
    if location is None:
        # Fixed-offset zones and aliases without geographic coordinates.
        hour = local.hour + local.minute / 60
        return -50 * math.cos(math.pi * hour / 12), hour < 12
    # US Naval Observatory approximation https://aa.usno.navy.mil/faq/sun_approx
    lat, lon = location
    d = (local.timestamp() - 946728000) / 86400
    g = math.radians(357.529 + 0.98560028 * d)
    q = 280.459 + 0.98564736 * d
    e = math.radians(23.439 - 0.00000036 * d)
    longitude = math.radians(q + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g))
    ra = math.atan2(math.cos(e) * math.sin(longitude), math.cos(longitude))
    dec = math.asin(math.sin(e) * math.sin(longitude))
    hour = math.radians(360 * d + lon + q) - ra
    phi = math.radians(lat)
    sine = math.sin(phi) * math.sin(dec) + math.cos(phi) * math.cos(dec) * math.cos(
        hour
    )
    return math.degrees(math.asin(max(-1, min(1, sine)))), math.sin(hour) < 0


def phase(elevation, morning):
    if elevation < -6:
        return "Night"
    if elevation >= 5:
        return "Day"
    return "Dawn" if morning else "Dusk"


def landscape(widget, cr, city, light):
    import cairo

    w, h = widget.get_allocated_width(), widget.get_allocated_height()

    def color(hexcode, alpha=1):
        return (*(int(hexcode[i : i + 2], 16) / 255 for i in (0, 2, 4)), alpha)

    def fill(code, alpha=1):
        cr.set_source_rgba(*color(code, alpha))
        cr.fill()

    def disc(x, y, r, code, alpha=1):
        cr.arc(x, y, r, 0, math.tau)
        fill(code, alpha)

    def path(points):
        cr.move_to(*points[0])
        for point in points[1:]:
            cr.line_to(*point)

    def line(points, code, width=1):
        path(points)
        cr.set_source_rgba(*color(code))
        cr.set_line_width(width)
        cr.stroke()

    def rect(x, y, width, height, code):
        cr.rectangle(x, y, width, height)
        fill(code)

    elevation, morning = light
    night = elevation < -6
    twilight = (
        ("573a80", "e68798", "ffda99") if morning else ("47255f", "cc5356", "ffae54")
    )
    target = (
        ("14213b", "354d82", "727fa8")
        if elevation < 0
        else ("094960", "34a5ad", "b6ead8")
    )
    mix = min(1, abs(elevation) / (10 if elevation < 0 else 16))

    def blend(a, b):
        return "".join(
            f"{round((x * (1 - mix) + y * mix) * 255):02x}"
            for x, y in zip(color(a)[:3], color(b)[:3], strict=True)
        )

    sky = [blend(a, b) for a, b in zip(twilight, target, strict=True)]
    for i, (x, y) in enumerate(
        ((w - 17, 17), (w - 17, h - 17), (17, h - 17), (17, 17))
    ):
        cr.arc(x, y, 17, (i - 1) * math.pi / 2, i * math.pi / 2)
    cr.close_path()
    cr.clip()
    cr.scale(w / 440, h / 202)
    gradient = cairo.LinearGradient(0, 0, 0, 178)
    for i, c in enumerate(sky):
        gradient.add_color_stop_rgba((0, 0.68, 1)[i], *color(c))
    cr.set_source(gradient)
    cr.paint()
    rng = random.Random(city)
    if night:
        for _ in range(55):
            disc(
                rng.randrange(210, 436),
                rng.randrange(5, 130),
                rng.uniform(0.4, 1.2),
                "ffffff",
                rng.uniform(0.3, 0.9),
            )
    height = 66 if night else max(55, 110 - elevation * 1.55)
    x = 340 if night or city != "Mumbai" else 310
    for radius, alpha in [(66, 0.06), (46, 0.12), (22, 1)]:
        disc(x, height, radius, "fff2cc", alpha)
    if night:
        disc(350, 58, 19, sky[0])
    ink = "102635" if night else "16303a"
    rng.seed(city)
    if city in ("Vancouver", "Darwin"):
        path(
            [
                (0, 180),
                (150, 142),
                (213, 110),
                (236, 123),
                (268, 88),
                (295, 113),
                (309, 103),
                (352, 135),
                (396, 89),
                (440, 122),
                (440, 190),
            ]
        )
        fill("375067", 0.75)
        if city == "Vancouver":
            path(
                [(246, 112), (268, 88), (293, 111), (270, 101), (260, 108), (262, 101)]
            )
            fill("e5edef", 0.9)
            path([(378, 108), (396, 89), (423, 109), (395, 99)])
            fill("e5edef", 0.85)
    for i in range(2):
        x = 115
        while x < 442:
            width = rng.randint(7, 19)
            top = rng.randint(116 + i * 14, 165)
            if city == "Darwin":
                top += 18
            cr.rectangle(x, top, width, 185 - top)
            fill(ink, 0.55 if not i else 0.95)
            if night:
                for y in range(top + 4, 174, 6):
                    if rng.random() < 0.45:
                        rect(x + 3, y, 2, 2, "ffdba3")
            x += width + 1
    if city == "Mumbai":
        for x in (278, 368):
            rect(x, 112, 21, 60, ink)
            disc(x + 10, 111, 10, ink)
            rect(x + 9, 94, 2, 10, ink)
        rect(297, 121, 74, 48, ink)
        rect(295, 116, 78, 6, ink)
        for x in (299, 365):
            rect(x, 103, 4, 20, ink)
        disc(334, 148, 15, sky[2])
        rect(319, 148, 30, 21, sky[2])
    elif city == "Darwin":
        for x, y, s in [(364, 96, 1), (407, 119, 0.68)]:
            line([(x + 16, 177), (x + 8, y + 23), (x, y)], ink, 5 * s)
            for dx, dy in [
                (-58, 20),
                (-40, -5),
                (-22, 30),
                (28, -15),
                (56, 15),
                (34, 29),
            ]:
                cr.move_to(x, y)
                cr.rel_curve_to(
                    dx * 0.4 * s, -30 * s, dx * 0.9 * s, (dy - 20) * s, dx * s, dy * s
                )
                cr.rel_curve_to(
                    -dx * 0.35 * s,
                    -15 * s,
                    -dx * 0.6 * s,
                    (-dy - 9) * s,
                    -dx * s,
                    -dy * s,
                )
                fill(ink)
    elif city == "Brisbane":
        rect(212, 146, 228, 5, ink)
        line([(213, 146), (281, 99), (330, 130), (383, 99), (440, 146)], ink, 4)
        for x in (280, 383):
            rect(x - 3, 98, 7, 81, ink)
        for x in range(222, 431, 12):
            y = 102 + min(abs(x - 281), abs(x - 383)) * 0.60
            line([(x, 146), (x + 6, y), (x + 12, 146)], ink, 1.6)
    rect(0, 170, 440, 32, "162e3e")
    for _ in range(70):
        x = rng.randrange(200, 440)
        cr.rectangle(x, rng.randrange(172, 201), rng.randrange(2, 22), 1)
        fill(sky[2], rng.uniform(0.12, 0.55))
    shade = cairo.LinearGradient(0, 0, 335, 0)
    for x, a in [(0, 0.97), (0.46, 0.88), (0.73, 0.48), (1, 0)]:
        shade.add_color_stop_rgba(x, *color("101e27", a))
    cr.set_source(shade)
    cr.paint()


def main():
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    import network_brand
    from gi.repository import Gdk, GLib, Gtk, Pango

    win = Gtk.Window(title="LinuxUtilities · World Clock")
    network_brand.apply(win)
    win.set_default_size(950, 660)
    win.connect("destroy", Gtk.main_quit)
    css = Gtk.CssProvider()
    css.load_from_data(b"""
    #compute {background:#10181c}
    #compute label {color:#f3f6fc}
    #compute label.city {font-size:24px;font-weight:bold}
    #compute label.clock {font-size:49px;font-weight:bold}
    #compute label.offset {color:#aad9d4;font-size:15px;letter-spacing:1px}
    #compute label.date {font-size:17px;color:#e3eaf0}
    #compute label.meta {color:#adc2cb}
    #compute button {background:#25383e;box-shadow:none}
    #compute button:hover {background:#36545a}
    #compute button.primary {background:#99e3c4}
    #compute button.primary label {color:#0b2a27}
    #compute button.remove label {font-family:sans-serif;font-size:18px}
    #compute button.remove {background:rgba(10,24,40,.42);padding:2px;border-radius:14px;min-width:24px;min-height:24px}
    #compute button.remove:hover {background:#824653}
    #compute scale trough {background:#32464c;border:0;border-radius:4px;min-height:4px}
    #compute scale highlight {background:#83d7bc;border:0}
    #compute scale slider {background:#abebcd;border-radius:50%;min-height:14px;min-width:14px;border:2px solid #20383c}
    #compute entry {background:#233438;color:white}
    #compute list {background:#17262c}
    #compute row:selected {background:#335450}
    """)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, 800)

    def label(text, style="meta"):
        item = Gtk.Label(label=text, xalign=0)
        item.get_style_context().add_class(style)
        return item

    def btn(text, fn, style=None):
        b = Gtk.Button(label=text, valign=Gtk.Align.CENTER)
        if style:
            b.get_style_context().add_class(style)
        b.connect("clicked", fn)
        return b

    def error(message):
        dialog = Gtk.MessageDialog(
            transient_for=win,
            modal=True,
            message_type=Gtk.MessageType.ERROR,
            buttons=Gtk.ButtonsType.CLOSE,
            text=str(message),
        )
        dialog.run()
        dialog.destroy()

    cities = catalog()
    try:
        selected, use_24h = load(SETTINGS, cities)
    except (OSError, ValueError) as exc:
        error(f"{exc}\nReview {SETTINGS}")
        return
    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin=22, spacing=15)
    win.add(root)
    bar = network_brand.header(root, "WORLD CLOCK")

    def update(new, mode):
        nonlocal selected, use_24h
        try:
            save(SETTINGS, new, mode)
        except OSError as exc:
            error(exc)
            return False
        selected, use_24h = new, mode
        rebuild()
        return True

    def picker(_):
        dialog = Gtk.Dialog(title="Add city", transient_for=win, modal=True)
        dialog.set_default_size(465, 470)
        dialog.set_name("compute")
        box = dialog.get_content_area()
        box.set_margin_start(18)
        box.set_margin_end(18)
        box.set_margin_top(15)
        box.set_spacing(12)
        entry = Gtk.SearchEntry(placeholder_text="Search cities or time zones…")
        box.add(entry)
        box.add(label("Select a city or press Enter to add the first result."))
        view = Gtk.ScrolledWindow(vexpand=True)
        view.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        box.add(view)
        results = Gtk.ListBox()
        view.add(results)

        def refresh(*_):
            for row in results.get_children():
                row.destroy()
            hits = search(cities, entry.get_text())
            for pair in hits:
                row = Gtk.ListBoxRow()
                row.city = pair
                body = Gtk.Box(spacing=6, margin=8)
                body.pack_start(label(pair[0], "date"), True, True, 0)
                body.add(label("Added" if pair in selected else pair[1]))
                row.add(body)
                results.add(row)
                row.set_sensitive(pair not in selected)
            if not hits:
                results.add(
                    label("No matching city. Try a time zone such as Asia/Kolkata.")
                )
            results.show_all()
            view.get_vadjustment().set_value(0)

        def choose(_, row):
            if (
                row
                and hasattr(row, "city")
                and row.city not in selected
                and update([*selected, row.city], use_24h)
            ):
                dialog.response(Gtk.ResponseType.OK)

        results.connect("row-activated", choose)
        entry.connect("changed", refresh)
        entry.connect("activate", lambda _: choose(None, results.get_row_at_index(0)))
        entry.connect("stop-search", lambda _: dialog.response(Gtk.ResponseType.CANCEL))
        refresh()
        dialog.show_all()
        entry.grab_focus()
        if dialog.run() == Gtk.ResponseType.OK:
            GLib.idle_add(
                lambda: scroll.get_vadjustment().set_value(
                    scroll.get_vadjustment().get_upper()
                )
            )
        dialog.destroy()

    mode_button = btn("", lambda _: update(selected, not use_24h))
    bar.set_valign(Gtk.Align.CENTER)
    bar.add(mode_button)
    bar.add(btn("+  Add city", picker, "primary"))
    scroll = Gtk.ScrolledWindow(vexpand=True)
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    grid = Gtk.Grid(
        column_spacing=14,
        row_spacing=14,
        column_homogeneous=True,
        valign=Gtk.Align.START,
    )
    scroll.add(grid)
    root.pack_start(scroll, True, True, 0)
    controls = Gtk.Box(spacing=14)
    root.add(controls)
    reference = label("", "date")
    controls.pack_start(reference, True, True, 0)
    delta = label("", "offset")
    controls.add(delta)
    slider = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -720, 720, 15)
    slider.set_draw_value(False)
    slider.set_value(0)
    slider.set_round_digits(0)
    slider.get_accessible().set_name("Compare times in minutes from now")
    slider.add_mark(0, Gtk.PositionType.BOTTOM, None)
    controls.add(btn("Now", lambda _: slider.set_value(0)))
    track = Gtk.Box(spacing=8)
    root.add(track)
    track.add(label("−12h"))
    track.pack_start(slider, True, True, 0)
    track.add(label("+12h"))
    cards = []
    last = None

    def tick(*_, force=False):
        nonlocal last
        now = datetime.now(UTC)
        minutes = round(slider.get_value() / 15) * 15
        key = (int(now.timestamp() / 60), minutes, now.astimezone().utcoffset())
        if not force and last == key:
            return True
        last = key
        instant = now + timedelta(minutes=minutes)
        local = instant.astimezone()
        reference.set_text(
            f"Local   ·   {clock_text(local, use_24h)}   {local:%Z}     /     {local:%A, %b} {local.day}"
        )
        delta.set_text(
            "LIVE"
            if not minutes
            else f"PREVIEW   {'+' if minutes > 0 else '−'}{abs(minutes) // 60}h {abs(minutes) % 60:02d}m"
        )
        for zone, face, date, offset, art in cards:
            time, day, utc = details(instant, zone, local.date())
            face.set_text(clock_text(time, use_24h))
            date.set_text(day)
            art.light = sunlight(time, art.location)
            offset.set_text(utc + "   ·   " + phase(*art.light).upper())
            art.queue_draw()
        return True

    columns = 2

    def rebuild():
        mode_button.set_label("12 h" if use_24h else "24 h")
        mode_button.set_tooltip_text("Switch to " + mode_button.get_label() + " format")
        for child in grid.get_children():
            child.destroy()
        cards.clear()
        if not selected:
            grid.attach(label("Add a city to start comparing times."), 0, 0, columns, 1)
        for i, pair in enumerate(selected):
            city, zone = pair
            frame = Gtk.Overlay(hexpand=True)
            art = Gtk.DrawingArea(height_request=204)
            art.location = LOCATIONS.get(city, zone_locations().get(zone))
            art.connect("draw", lambda w, c, name=city: landscape(w, c, name, w.light))
            frame.add(art)
            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin=20, spacing=3)
            row = Gtk.Box(spacing=8)
            title = label(city, "city")
            title.set_ellipsize(Pango.EllipsizeMode.END)
            title.set_tooltip_text(f"{city}  ·  {zone}")
            row.pack_start(title, True, True, 0)
            close = btn(
                "×",
                lambda _, p=pair: update(
                    [item for item in selected if item != p], use_24h
                ),
                "remove",
            )
            close.set_valign(Gtk.Align.START)
            close.set_tooltip_text("Remove " + city)
            close.get_accessible().set_name("Remove " + city)
            row.add(close)
            info.add(row)
            face = label("", "clock")
            info.pack_start(face, True, True, 0)
            date = label("", "date")
            offset = label("", "offset")
            info.add(date)
            offset.set_tooltip_text(
                "Estimated from the local sun angle"
                if art.location
                else "Estimated from clock time. No coordinates available."
            )
            info.add(offset)
            frame.add_overlay(info)
            cards.append((zone, face, date, offset, art))
            grid.attach(frame, i % columns, i // columns, 1, 1)
        tick(force=True)
        grid.show_all()

    def resize(_, allocation):
        nonlocal columns
        count = max(1, min(4, allocation.width // 385))
        if count != columns:
            columns = count
            GLib.idle_add(rebuild)

    scroll.connect("size-allocate", resize)
    slider.connect("value-changed", tick)
    rebuild()
    GLib.timeout_add_seconds(1, tick)
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
