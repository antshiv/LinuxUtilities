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
        return DEFAULTS.copy(), False, True
    data = json.loads(path.read_text())
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("cities"), list)
        or type(data.get("use_24h")) is not bool
        or type(data.get("analog", True)) is not bool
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
    return selected, data["use_24h"], data.get("analog", True)


def save(path, cities, use_24h, analog=True):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            json.dump({"cities": cities, "use_24h": use_24h, "analog": analog}, f)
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


def solar_position(local):
    # US Naval Observatory approximation https://aa.usno.navy.mil/faq/sun_approx
    d = (local.timestamp() - 946728000) / 86400
    g = math.radians(357.529 + 0.98560028 * d)
    q = 280.459 + 0.98564736 * d
    e = math.radians(23.439 - 0.00000036 * d)
    longitude = math.radians(q + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g))
    ra = math.atan2(math.cos(e) * math.sin(longitude), math.cos(longitude))
    dec = math.asin(math.sin(e) * math.sin(longitude))
    return dec, (math.degrees(ra) - 360 * d - q + 180) % 360 - 180


@cache
def solar_events(day, zone, location):
    """Find sunrise and sunset crossings on the local calendar day, including DST."""
    if location is None:
        return ()
    start = datetime.combine(day, datetime.min.time(), ZoneInfo(zone))
    end = (start + timedelta(days=1)).astimezone(UTC)
    a = start.astimezone(UTC)
    events = []

    def up(t):
        return sunlight(t, location)[0] >= -0.833

    while a < end:
        b = min(end, a + timedelta(minutes=20))
        if up(a) != up(b):
            rising = up(b)
            lo, hi = a, b
            for _ in range(8):
                mid = lo + (hi - lo) / 2
                if up(mid) == rising:
                    hi = mid
                else:
                    lo = mid
            events.append(
                (
                    "↑" if rising else "↓",
                    (hi + timedelta(seconds=30)).astimezone(ZoneInfo(zone)),
                )
            )
        a = b
    return tuple(events)


def sunlight(local, location):
    """Return solar elevation and morning/evening at the displayed instant."""
    if location is None:
        # Fixed-offset zones and aliases without geographic coordinates.
        hour = local.hour + local.minute / 60
        return -50 * math.cos(math.pi * hour / 12), hour < 12
    lat, lon = location
    dec, sub = solar_position(local)
    hour = math.radians(lon - sub)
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
    if elevation >= 5:
        target = {
            "Mumbai": ("307eb4", "84d6e0", "fff0ab"),
            "Darwin": ("346e8d", "f9bf79", "ffe7aa"),
            "Brisbane": ("4e5994", "dd93a0", "ffd197"),
        }.get(city, ("175588", "4cc1c8", "ffecb4"))
    if night:
        target = ("101d44", "343f83", "e59c86")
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
    water = cairo.LinearGradient(0, 170, 0, 202)
    water.add_color_stop_rgba(0, *color(sky[1]))
    water.add_color_stop_rgba(1, *color("112945"))
    cr.rectangle(0, 170, 440, 32)
    cr.set_source(water)
    cr.fill()
    for _ in range(70):
        x = rng.randrange(200, 440)
        cr.rectangle(x, rng.randrange(172, 201), rng.randrange(2, 22), 1)
        fill(sky[2], rng.uniform(0.12, 0.55))
    shade = cairo.LinearGradient(0, 0, 338, 0)
    for x, a in [(0, 0.96), (0.48, 0.87), (0.65, 0.68), (0.87, 0.12), (1, 0)]:
        shade.add_color_stop_rgba(x, *color("0b172a", a))
    cr.set_source(shade)
    cr.paint()

    # Paint the sun and moon above the contrast wash, compensating for wide cards.
    cr.save()
    x = 210 if widget.analog else 293
    height = 32 if widget.analog else 48
    cr.translate(x, height)
    cr.scale(1, (w / 440) / (h / 202))
    radius = 11 if widget.analog else 21
    halo = cairo.RadialGradient(0, 0, 0, 0, 0, radius * 3.3)
    halo.add_color_stop_rgba(0, *color("fff5ce", 0.53))
    halo.add_color_stop_rgba(1, *color("ffcd77", 0))
    cr.set_source(halo)
    cr.paint()
    disc(0, 0, radius, "ecf6ff" if night else "fff2c1")
    if night:
        disc(radius * 0.44, -radius * 0.3, radius * 0.92, "233355")
    cr.restore()
    if night:
        for _ in range(28):
            disc(
                rng.randrange(170, 438),
                rng.randrange(2, 88),
                rng.uniform(0.3, 1),
                "daf6ff",
                rng.uniform(0.25, 0.84),
            )


def hand_angles(local):
    """Clockwise angles from twelve. Include partial minutes and hours."""
    seconds = local.second + local.microsecond / 1_000_000
    minutes = local.minute + seconds / 60
    hours = local.hour % 12 + minutes / 60
    return math.tau * hours / 12, math.tau * minutes / 60, math.tau * seconds / 60


def dial(cr, hands=None, day=False):
    """Paint the static dial or just its moving hands in a 180-unit circle."""
    import cairo

    def circle(radius):
        cr.arc(0, 0, radius, 0, math.tau)
        cr.fill()

    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    if hands is not None:
        for angle, length, width, tail, tone in zip(
            hands,
            (36, 49, 72),
            (6, 3.7, 1.5),
            (6, 8, 15),
            ((0.16, 0.12, 0.13), (0.16, 0.12, 0.13), (0.87, 0.22, 0.07))
            if day
            else ((0.97, 0.99, 1), (0.97, 0.99, 1), (1, 0.42, 0.28)),
            strict=True,
        ):
            for dy, thickness, rgba in [
                (2, width + 1.6, (0, 0.02, 0.04, 0.36)),
                (0, width, (*tone, 1)),
            ]:
                cr.save()
                cr.translate(0, dy)
                cr.rotate(angle)
                cr.set_line_width(thickness)
                cr.set_source_rgba(*rgba)
                cr.move_to(0, tail)
                cr.line_to(0, -length)
                cr.stroke()
                cr.restore()
        cr.set_source_rgb(1, 0.42, 0.28)
        circle(4.5)
        cr.set_source_rgb(0.1, 0.16, 0.19)
        circle(2)
        return

    # Offset the soft shadow slightly below the bezel.
    cr.save()
    cr.translate(0, 4)
    shadow = cairo.RadialGradient(0, 0, 80, 0, 0, 99)
    for stop, alpha in [(0, 0.42), (0.45, 0.26), (0.75, 0.065), (1, 0)]:
        shadow.add_color_stop_rgba(stop, 0, 0.025, 0.05, alpha)
    cr.set_source(shadow)
    circle(99)
    cr.restore()
    rim = cairo.LinearGradient(-34, -86, 34, 86)
    for stop, luminance in [
        (0, 0.94),
        (0.32, 0.49),
        (0.6, 0.18),
        (0.91, 0.35),
        (1, 0.58),
    ]:
        rim.add_color_stop_rgb(stop, luminance * 0.87, luminance * 0.96, luminance)
    cr.arc(0, 0, 87.5, 0, math.tau)
    cr.set_source(rim)
    cr.set_line_width(3)
    cr.stroke()
    glass = cairo.LinearGradient(-18, -86, 25, 86)
    glass.add_color_stop_rgba(0, 0.06, 0.12, 0.17, 0.64)
    glass.add_color_stop_rgba(0.55, 0.03, 0.08, 0.13, 0.47)
    glass.add_color_stop_rgba(1, 0.02, 0.06, 0.11, 0.85)
    if day:
        glass = cairo.RadialGradient(-23, -30, 8, 0, 0, 87)
        glass.add_color_stop_rgba(0, 1, 1, 0.96, 0.98)
        glass.add_color_stop_rgba(0.85, 1, 0.9, 0.7, 0.96)
        glass.add_color_stop_rgba(1, 0.84, 0.6, 0.34, 0.97)
    cr.set_source(glass)
    circle(86)
    cr.select_font_face("Oswald", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
    for index in range(60):
        angle = index * math.tau / 60
        major = index % 5 == 0
        cr.save()
        cr.rotate(angle)
        cr.set_line_width(2.6 if major else 1.1)
        cr.set_source_rgba(
            *((0.17, 0.12, 0.11) if day else (0.94, 1, 1)), 1 if major else 0.62
        )
        cr.move_to(0, -80)
        cr.line_to(0, -73 if major else -77)
        cr.stroke()
        cr.restore()
        if major:
            text = str(index // 5 or 12)
            cr.set_font_size(16 if index % 15 == 0 else 13)
            bx, by, w, h, *_ = cr.text_extents(text)
            cr.move_to(
                math.sin(angle) * 60 - w / 2 - bx, -math.cos(angle) * 60 - h / 2 - by
            )
            cr.text_path(text)
            cr.set_source_rgba(0.01, 0.04, 0.08, 0.35)
            cr.set_line_width(2)
            cr.stroke_preserve()
            cr.set_source_rgb(*((0.18, 0.12, 0.09) if day else (0.95, 0.99, 1)))
            cr.fill()


def draw_card(widget, cr, city):
    import cairo

    width, height = widget.get_allocated_width(), widget.get_allocated_height()
    scale = widget.get_scale_factor()
    key = width, height, scale, widget.light

    def position(ctx):
        size = max(0.42, min(0.82, (width - 142) / 249, height / 350))
        ctx.translate(width - 25 - size * 90, 15 + size * 90)
        ctx.scale(size, size)

    # Cache the illustration and dial, so each tick paints only three hands.
    if getattr(widget, "layer_key", None) != key:
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width * scale, height * scale)
        surface.set_device_scale(scale, scale)
        ctx = cairo.Context(surface)
        ctx.save()
        landscape(widget, ctx, city, widget.light)
        ctx.restore()
        if widget.analog:
            position(ctx)
            dial(ctx, day=widget.light[0] >= 5)
        widget.layer = surface
        widget.layer_key = key
    cr.set_source_surface(widget.layer)
    cr.paint()
    if widget.analog:
        position(cr)
        dial(cr, widget.angles, widget.light[0] >= 5)


def main():
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    import network_brand
    import clock_atlas as atlas
    from gi.repository import Gdk, GLib, Gtk, Pango

    win = Gtk.Window(title="LinuxUtilities · World Clock")
    network_brand.apply(win)
    win.set_default_size(1300, 752)
    win.connect("destroy", Gtk.main_quit)
    css = Gtk.CssProvider()
    css.load_from_data(b"""
    #compute {background:linear-gradient(115deg,#091222,#101e30)}
    #compute label.brand {font-size:23px;font-weight:bold}
    #compute label.byline {font:11px "DejaVu Sans";color:#93abc3}
    #compute label.section {font:bold 12px "DejaVu Sans";letter-spacing:1.2px;color:#adc7de}
    #compute label.daylight {font:12px "DejaVu Sans";color:#ffe1a0}
    #compute .planner {background:#101f32;border-radius:13px;border:1px solid #294660;padding:9px 4px 3px}
    #compute .planner button {padding:4px 10px}
    #compute button:checked {background:#24526a;border:1px solid #54cacf}
    #compute button:checked label {color:#95f9ec}
    #compute button label {font: bold 12px "DejaVu Sans"}
    #compute label.city,#compute label.small-clock,#compute label.clock {text-shadow:0 2px 5px #0a1931}
    #compute label.title {font-size:22px;letter-spacing:1px}
    #compute .large label.city {font-size:30px}
    #compute .large label.small-clock {font-size:43px}
    #compute .large label.date {font-size:19px}
    #compute .large label.daylight,#compute .large label.tag,#compute .large label.offset {font-size:15px}
    #compute label.tag {font:bold 12px "DejaVu Sans";color:#77efcf}
    #compute label {color:#f3f6fc}
    #compute label.city {font-size:24px;font-weight:bold}
    #compute label.small-clock {font-size:33px;font-weight:bold}
    #compute label.clock {font-size:41px;font-weight:bold}
    #compute label.offset {color:#b7daf4;font:12px "DejaVu Sans"}
    #compute label.date {font-size:16px;color:#e3eaf0}
    #compute label.meta {color:#adc2cb}
    #compute button {background:#1b3048;border:1px solid #314d65;box-shadow:none}
    #compute button:hover {background:#36545a}
    #compute button.primary {background:linear-gradient(115deg,#78efd0,#71d9e8)}
    #compute button.primary label {color:#0b2a27}
    #compute button.remove label {font-family:sans-serif;font-size:18px}
    #compute button.remove {background:rgba(10,24,40,.42);padding:2px;border-radius:14px;min-width:24px;min-height:24px}
    #compute button.remove:hover {background:#824653}
    #compute scale trough {background:#35516b;border:0;border-radius:4px;min-height:4px}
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
        selected, use_24h, analog = load(SETTINGS, cities)
    except (OSError, ValueError) as exc:
        error(f"{exc}\nReview {SETTINGS}")
        return
    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin=16, spacing=11)
    win.add(root)
    bar = network_brand.header(root, "WORLD CLOCK")
    modes = Gtk.Box(spacing=4)
    bar.add(modes)

    def switch(b):
        if b.get_active():
            view = b.get_label()
            map_area.set_visible(view != "Planner")
            grid.set_visible(view != "Map")
            planner.set_vexpand(view == "Planner")
            chart.set_vexpand(view == "Planner")
            planner.set_visible(view != "Map" and bool(selected))
            map_area.set_size_request(-1, 165 if view == "Overview" else 290)
            scroll.get_vadjustment().set_value(0)

    for name in ("Overview", "Map", "Planner"):
        b = Gtk.RadioButton.new_with_label_from_widget(
            modes.get_children()[0] if modes.get_children() else None, name
        )
        b.set_mode(False)
        b.set_valign(Gtk.Align.CENTER)
        b.connect("toggled", switch)
        modes.add(b)
    bar.add(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))

    def update(new, mode, *, toggle=False):
        nonlocal selected, use_24h, analog
        view = not analog if toggle else analog
        try:
            save(SETTINGS, new, mode, view)
        except OSError as exc:
            error(exc)
            return False
        selected, use_24h, analog = new, mode, view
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
    view_button = btn("", lambda _: update(selected, use_24h, toggle=True))
    bar.add(view_button)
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
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    scroll.add(content)
    root.pack_start(scroll, True, True, 0)
    map_area = Gtk.DrawingArea(height_request=165)
    map_area.locations = tuple(zone_locations().values())
    map_area.connect("draw", atlas.atlas)
    map_area.get_accessible().set_name("Daylight map with selected city times")
    content.pack_start(map_area, True, True, 0)
    content.add(grid)
    planner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
    planner.get_style_context().add_class("planner")
    content.add(planner)
    line = Gtk.Box(spacing=12, margin_start=10, margin_end=10)
    planner.add(line)
    line.add(label("MEETING PLANNER", "section"))
    overlap = label("", "tag")
    overlap.set_ellipsize(Pango.EllipsizeMode.END)
    line.pack_start(overlap, True, True, 0)
    chart = Gtk.DrawingArea()
    chart.connect("draw", atlas.timeline)
    chart.get_accessible().set_description(
        "Click a time to preview it. Work hours assume 09:00–17:00 local time."
    )
    chart.add_events(
        Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON1_MOTION_MASK
    )

    def scrub(_, event):
        span = chart.get_allocated_width() - 146
        if (
            span > 0
            and event.x >= 132
            and (
                event.type == Gdk.EventType.BUTTON_PRESS
                or event.state & Gdk.ModifierType.BUTTON1_MASK
            )
        ):
            slider.set_value(round(((event.x - 132) / span - 0.5) * 96) * 15)

    chart.connect("button-press-event", scrub)
    chart.connect("motion-notify-event", scrub)
    planner.add(chart)

    def copy_meeting(b):
        instant = chart.base + timedelta(minutes=chart.minutes)
        rows = []
        for name, z in selected:
            local = instant.astimezone(ZoneInfo(z))
            rows.append(
                f"{name}  ·  {local:%a, %b %d}  ·  {clock_text(local, use_24h)} {local:%Z}"
            )
        cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        cb.set_text("\n".join(rows), -1)
        cb.store()
        b.set_label("Copied ✓")
        GLib.timeout_add(1700, lambda: b.set_label("Copy times"))

    def next_slot(_):
        if chart.slot:
            slider.set_value(round((chart.slot - chart.base).total_seconds() / 60))

    jump = btn("Preview overlap", next_slot)
    jump.set_no_show_all(True)
    line.add(jump)
    line.add(btn("Copy times", copy_meeting, "primary"))
    controls = Gtk.Box(spacing=12)
    root.add(controls)
    reference = label("", "date")
    controls.add(reference)
    delta = label("", "tag")
    controls.add(delta)
    slider = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -720, 720, 15)
    slider.set_draw_value(False)
    slider.set_value(0)
    slider.set_round_digits(0)

    def set_quarter(scale, kind, value):
        scale.set_value(round(value / 15) * 15)
        return True

    slider.connect("change-value", set_quarter)
    slider.get_accessible().set_name("Compare times in minutes from now")
    slider.add_mark(0, Gtk.PositionType.BOTTOM, None)
    controls.add(label("−12h"))
    controls.pack_start(slider, True, True, 0)
    controls.add(label("+12h"))
    controls.add(btn("Now", lambda _: slider.set_value(0)))
    cards = []
    last = None

    def tick(*_, force=False):
        nonlocal last
        now = datetime.now(UTC)
        minutes = round(slider.get_value())
        key = (int(now.timestamp() / 60), minutes, now.astimezone().utcoffset())
        base = now.replace(second=0, microsecond=0)
        instant = base + timedelta(minutes=minutes) if minutes else now
        if analog:
            for zone, _, _, _, art in cards:
                art.angles = hand_angles(instant.astimezone(ZoneInfo(zone)))
                art.queue_draw()
        if not force and last == key:
            return True
        last = key
        map_area.instant = instant
        map_area.sun = solar_position(instant)
        map_area.points = []
        chart.cities = selected
        chart.use_24h = use_24h
        chart.base = base
        chart.minutes = minutes
        chart.queue_draw()
        slot = atlas.common_slot(now, selected)
        chart.slot = slot
        jump.set_visible(bool(slot and slot <= base + timedelta(hours=12)))
        shared = (
            "Next shared half hour   ·   "
            + slot.astimezone().strftime("%a %H:%M local")
            if slot
            else "No shared weekday hours in the next 24h"
        )
        overlap.set_text(shared)
        overlap.get_accessible().set_description(
            shared + "   ·   09:00–17:00 in each city"
        )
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
            map_area.points.append(
                (art.city, art.location, clock_text(time, use_24h), art.light[0])
            )
            offset.set_text(utc + "  ·  " + phase(*art.light))
            state = atlas.period(time)
            art.badge.set_text("●  " + ("Work hours" if state == "Work" else state))
            events = solar_events(time.date(), zone, art.location)
            art.sun.set_text(
                "   ".join(f"{icon} {value:%H:%M}" for icon, value in events)
            )
        map_area.queue_draw()
        for *_, art in cards:
            art.queue_draw()
        return True

    columns = 2
    card_height = 194
    row_height = 30

    def rebuild():
        view_button.set_label("Digital" if analog else "Analog + digital")
        chart.row_height = row_height
        chart.set_size_request(-1, 29 + row_height * len(selected))
        planner.set_visible(bool(selected) and not modes.get_children()[1].get_active())
        map_area.set_size_request(
            -1, 290 if modes.get_children()[1].get_active() else 165
        )
        view_button.set_tooltip_text(
            "Switch to digital view" if analog else "Show analog wall clocks"
        )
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
            if card_height > 222 and scroll.get_allocated_width() / columns >= 395:
                frame.get_style_context().add_class("large")
            art = Gtk.DrawingArea(height_request=card_height)
            art.city = city
            art.location = LOCATIONS.get(city, zone_locations().get(zone))
            art.analog = analog
            art.connect("draw", lambda w, c, name=city: draw_card(w, c, name))
            frame.add(art)
            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin=13, spacing=1)
            row = Gtk.Box(spacing=8)
            title = label(city, "city")
            if analog:
                title.set_margin_end(90)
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
            face = label("", "small-clock" if analog else "clock")
            info.add(face)
            date = label("", "date")
            offset = label("", "offset")
            info.add(date)
            offset.set_tooltip_text(
                "Estimated from the local sun angle"
                if art.location
                else "Estimated from clock time. No coordinates available."
            )
            info.add(offset)
            art.badge = label("", "tag")
            info.pack_start(art.badge, True, False, 0)
            art.sun = label("", "daylight")
            art.sun.set_tooltip_text(
                "Approximate local sunrise and sunset • 24-hour time"
            )
            info.add(art.sun)
            frame.add_overlay(info)
            cards.append((zone, face, date, offset, art))
            grid.attach(frame, i % columns, i // columns, 1, 1)
        tick(force=True)
        grid.show_all()

    def resize(_, allocation):
        nonlocal columns, card_height, row_height
        count = max(1, min(4, allocation.width // 291))
        if count == 3 and len(selected) == 4:
            count = 2
        height = max(188, min(274, round(allocation.height * 0.31)))
        row = max(30, min(46, round(allocation.height * 0.05)))
        if (columns, card_height, row_height) != (count, height, row):
            columns, card_height, row_height = count, height, row
            GLib.idle_add(rebuild)

    scroll.connect("size-allocate", resize)
    slider.connect("value-changed", tick)
    rebuild()
    GLib.timeout_add_seconds(1, tick)
    win.show_all()
    planner.set_visible(bool(selected))
    Gtk.main()


if __name__ == "__main__":
    main()
