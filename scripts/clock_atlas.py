"""Offline daylight projection and interactive local-time bands."""

import json
import math
from datetime import timedelta
from functools import cache
from pathlib import Path
from zoneinfo import ZoneInfo


@cache
def coastlines():
    path = Path(__file__).resolve().parents[1] / "assets/clock/world.json"
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return []


def project(lat, lon, w, h):
    return w / 2 + lon / 360 * w * (1 - 0.26 * (lat / 90) ** 2), h * (0.5 - lat / 180)


def period(local):
    if 9 <= local.hour < 17:
        return "Weekend" if local.weekday() >= 5 else "Work"
    if 7 <= local.hour < 9:
        return "Morning"
    if 17 <= local.hour < 22:
        return "Evening"
    return "Night"


def common_slot(start, cities):
    """Earliest next half hour inside every city's weekday 09–17 window."""
    if not cities:
        return None
    zones = [ZoneInfo(z) for _, z in cities]
    t = start.replace(second=0, microsecond=0)
    if t < start:
        t += timedelta(minutes=1)
    t += timedelta(minutes=(-t.minute) % 15)
    for step in range(96):
        instant = t + timedelta(minutes=step * 15)
        if all(
            local.weekday() < 5 and 540 <= local.hour * 60 + local.minute <= 990
            for local in (instant.astimezone(z) for z in zones)
        ):
            return instant


def color(code, alpha=1):
    return tuple(int(code[i : i + 2], 16) / 255 for i in (0, 2, 4)) + (alpha,)


def paint(c, code, alpha=1):
    c.set_source_rgba(*color(code, alpha))


def panel(c, x, y, w, h, r=8):
    c.new_sub_path()
    for i, (cx, cy) in enumerate(
        ((x + w - r, y + r), (x + w - r, y + h - r), (x + r, y + h - r), (x + r, y + r))
    ):
        c.arc(cx, cy, r, (i - 1) * math.pi / 2, i * math.pi / 2)
    c.close_path()


def disk(c, x, y, r, code, alpha=1):
    c.new_sub_path()
    c.arc(x, y, r, 0, math.tau)
    paint(c, code, alpha)
    c.fill()


def glow(c, x, y, r, code, alpha):
    import cairo

    g = cairo.RadialGradient(x, y, 0, x, y, r)
    for at, p in [(0, alpha), (0.34, 0.34 * alpha), (1, 0)]:
        g.add_color_stop_rgba(at, *color(code, p))
    c.set_source(g)
    c.rectangle(x - r, y - r, 2 * r, 2 * r)
    c.fill()


def text(c, x, y, value, size, code="e9f5ff", center=False, bold=False, width=None):
    import cairo

    c.select_font_face(
        "DejaVu Sans",
        cairo.FONT_SLANT_NORMAL,
        cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL,
    )
    c.set_font_size(size)
    if width and c.text_extents(value)[2] > width:
        while value and c.text_extents(value + "…")[2] > width:
            value = value[:-1]
        value += "…"
    paint(c, code)
    c.move_to(x - c.text_extents(value)[2] / 2 if center else x, y)
    c.show_text(value)


def atlas(widget, c):
    import cairo

    W, H = widget.get_allocated_width(), widget.get_allocated_height()
    now = widget.instant
    w = min(W * 0.84, H * 4.15)
    h = min(H * 1.06, w * 0.5)

    def point(lat, lon):
        x, y = project(lat, lon, w, h)
        return x + (W - w) / 2, y + (H - h) / 2 + 6

    panel(c, 0.5, 0.5, W - 1, H - 1, 15)
    paint(c, "385772")
    c.stroke_preserve()
    c.clip()
    sky = cairo.LinearGradient(0, 0, W, H)
    for at, code in [(0, "101d34"), (0.46, "142b46"), (1, "113448")]:
        sky.add_color_stop_rgba(at, *color(code))
    c.set_source(sky)
    c.paint()
    # Foreground graticule and silhouettes share one projection.
    for lon in range(-180, 181, 30):
        for lat in range(-90, 91, 3):
            (c.move_to if lat == -90 else c.line_to)(*point(lat, lon))
    for lat in range(-75, 76, 15):
        c.move_to(*point(lat, -180))
        c.line_to(*point(lat, 180))
    paint(c, "6da9c9", 0.16)
    c.set_line_width(0.65)
    c.stroke()

    def land():
        for ring in coastlines():
            c.move_to(*point(*reversed(ring[0])))
            for lon, lat in ring[1:]:
                c.line_to(*point(lat, lon))
            c.close_path()
        c.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
        c.set_source(ground)
        c.fill_preserve()
        paint(c, "a6daee", 0.53)
        c.set_line_width(0.52)
        c.stroke()

    ground = cairo.LinearGradient(0, 0, 0, H)
    ground.add_color_stop_rgba(0, *color("547296"))
    ground.add_color_stop_rgba(1, *color("223959"))
    land()
    dec, sub = widget.sun
    # Solar altitude zero solves tan(latitude) = -cos(hour angle)/tan(declination).
    side = 90 if dec >= 0 else -90
    slope = math.tan(dec) or 1e-10
    c.save()
    c.move_to(*point(side, -180))
    edge = math.degrees(math.atan(-math.cos(math.radians(-180 - sub)) / slope))
    for i in range(1, 51):
        c.line_to(*point(side + (edge - side) * i / 50, -180))
    for lon in range(-180, 181):
        lat = math.degrees(math.atan(-math.cos(math.radians(lon - sub)) / slope))
        c.line_to(*point(lat, lon))
    for i in range(1, 51):
        c.line_to(*point(edge + (side - edge) * i / 50, 180))
    c.close_path()
    c.clip()
    paint(c, "52bed0", 0.18)
    c.paint()
    ground = cairo.LinearGradient(0, 0, 0, H)
    ground.add_color_stop_rgba(0, *color("4b959f"))
    ground.add_color_stop_rgba(0.58, *color("89b9b4"))
    ground.add_color_stop_rgba(1, *color("377c8d"))
    land()
    sx, sy = point(math.degrees(dec), sub)
    glow(c, sx, sy, w * 0.21, "ffd887", 0.52)
    c.restore()
    # Dim lights at real zone reference locations in the night hemisphere.
    for lat, lon in widget.locations:
        if (
            math.cos(math.radians(lon - sub)) + math.tan(math.radians(lat)) * slope
            < -0.04
        ):
            x, y = point(lat, lon)
            glow(c, x, y, 3.6, "ffc374", 0.44)
            disk(c, x, y, 0.73, "ffe29e", 0.86)
    glow(c, sx, sy, 34, "ffbf55", 0.97)
    disk(c, sx, sy, 6, "ffdc76")
    for i in range(12):
        a = i * math.pi / 6
        c.move_to(sx + 9 * math.cos(a), sy + 9 * math.sin(a))
        c.line_to(sx + 12 * math.cos(a), sy + 12 * math.sin(a))
    paint(c, "ffe6a0")
    c.set_line_width(1.3)
    c.stroke()
    markers = []
    for city, location, local, light in widget.points:
        if location is not None:
            x, y = point(*location)
            markers.append((x, y, city, local, "ffcb6e" if light >= 0 else "8abaff"))
    for i, ((x, y, *_), (u, v, *_)) in enumerate(zip(markers, markers[1:])):
        peak = max(7, min(y, v) - min(H * 0.42, abs(x - u) * 0.31))
        c.move_to(x, y)
        c.curve_to(x + (u - x) * 0.20, peak, x + (u - x) * 0.73, peak, u, v)
        g = cairo.LinearGradient(x, y, u, v)
        for t, col in ((0, markers[i][-1]), (1, markers[i + 1][-1])):
            g.add_color_stop_rgba(t, *color(col, 0.94))
        c.set_source(g)
        c.set_line_width(1.5)
        c.stroke()
    used = [(0, 0, 194, 42), (W - 156, 0, W, 37)]
    for x, y, city, local, accent in markers:
        glow(c, x, y, 26, accent, 0.94)
        disk(c, x, y, 7, accent, 0.32)
        disk(c, x, y, 4.7, accent)
        disk(c, x, y, 2.6, "11223a")
        bw = min(150, max(92, len(city) * 8 + 23))
        for dx, dy in [
            (12, -19),
            (-bw - 12, -19),
            (-bw / 2, 13),
            (-bw / 2, -58),
            (16, -58),
            (-bw - 12, -58),
            (16, 13),
            (-bw - 12, 13),
        ]:
            a, b = x + dx, y + dy
            if a < 4 or b < 4 or a + bw > W - 4 or b + 43 > H - 4:
                continue
            if any(
                a < r + 4 and a + bw > l - 4 and b < t + 4 and b + 43 > s - 4
                for l, s, r, t in used
            ):
                continue
            if any(
                a - 8 < px < a + bw + 8 and b - 8 < py < b + 51
                for px, py, *_ in markers
            ):
                continue
            used.append((a, b, a + bw, b + 43))
            panel(c, a, b, bw, 43, 7)
            paint(c, "0a172b", 0.92)
            c.fill_preserve()
            paint(c, accent, 0.54)
            c.set_line_width(0.9)
            c.stroke()
            text(c, a + bw / 2, b + 16, city, 12, center=True, bold=True, width=bw - 10)
            text(c, a + bw / 2, b + 33, local, 13, accent, True)
            break
    text(c, 18, 25, "DAYLIGHT MAP", 12, "abcee5", bold=True)
    text(c, W - 134, 25, now.strftime("%H:%M UTC"), 13, "c6e2f3")
    disk(c, W - 31, 20, 4, "61f4cf")
    return False


PALETTE = {
    "Weekend": ("234a57", "8ededa"),
    "Work": ("17565b", "62efd3"),
    "Evening": ("57402b", "ffbf6c"),
    "Night": ("1a3556", "97b9e8"),
    "Morning": ("423962", "dfc0ff"),
}


def bands(start, zone):
    """Walk UTC quarter hours to preserve local half-hour zones and DST jumps."""
    left = 0
    state = period(start.astimezone(zone))
    for minute in range(15 - start.minute % 15, 1440, 15):
        next_state = period((start + timedelta(minutes=minute)).astimezone(zone))
        if state != next_state:
            yield left, minute, state
            state = next_state
            left = minute
    yield left, 1440, state


def timeline(widget, c):
    width = widget.get_allocated_width()
    x0 = 132
    end = width - 14
    span = end - x0
    if span <= 0:
        return
    start = widget.base - timedelta(hours=12)
    interval = 60 if span >= 1060 else 120 if span >= 580 else 240
    first = (-start.astimezone().minute) % 60
    for minute in range(first, 1440, interval):
        x = x0 + minute * span / 1440
        if x > end - 18 or x < x0 + 15:
            continue
        hour = (start + timedelta(minutes=minute)).astimezone()
        value = (
            hour.strftime("%H:%M")
            if widget.use_24h
            else hour.strftime("%I:%M%p").lstrip("0").lower()
        )
        if span >= 1060 and not widget.use_24h:
            value = value.replace("am", "a").replace("pm", "p")
        text(c, x, 16, value, 10.5, "a6bfd6", True)
    text(c, 13, 16, "LOCAL TIME", 10.5, "8fb5d1", bold=True)
    step = max(
        widget.row_height,
        (widget.get_allocated_height() - 29) / max(1, len(widget.cities)),
    )
    expanded = step >= 57
    for row, (name, zone) in enumerate(widget.cities):
        y = 24 + row * step
        z = ZoneInfo(zone)
        mid = y + step / 2 + 1
        text(
            c,
            13,
            mid - 10 if expanded else mid,
            name,
            14 if expanded else 12.5,
            bold=True,
            width=112,
        )
        if expanded:
            selected = (widget.base + timedelta(minutes=widget.minutes)).astimezone(z)
            text(
                c,
                13,
                mid + 11,
                selected.strftime("%H:%M" if widget.use_24h else "%I:%M %p").lstrip("0")
                if not widget.use_24h
                else selected.strftime("%H:%M"),
                13,
                "7af4da",
            )

        for i, j, state in bands(start, z):
            left = x0 + span * i / 1440
            length = span * (j - i) / 1440
            bg, fg = PALETTE[state]
            panel(
                c, left + 0.7, y, max(1, length - 1.4), step - 6, min(5, length * 0.2)
            )
            paint(c, bg)
            c.fill_preserve()
            paint(c, fg, 0.48)
            c.set_line_width(0.8)
            c.stroke()
            if length > 70:
                text(
                    c,
                    left + length / 2,
                    mid - 10 if expanded else mid,
                    state,
                    14 if expanded else 12,
                    fg,
                    True,
                )
        if expanded:
            for m in range(first, 1440, 120 if span > 840 else 240):
                tick = x0 + m * span / 1440
                if x0 + 24 < tick < end - 24:
                    local = (start + timedelta(minutes=m)).astimezone(z)
                    value = (
                        local.strftime("%H:%M")
                        if widget.use_24h
                        else local.strftime("%I:%M%p").lstrip("0").lower()
                    )
                    text(c, tick, mid + 12, value, 11, "daebfa", True)
    x = x0 + span * (widget.minutes + 720) / 1440
    bottom = 23 + len(widget.cities) * step
    for w, a in [(12, 0.06), (6, 0.14), (2, 1)]:
        c.set_line_width(w)
        paint(c, "71ffdc", a)
        c.move_to(x, 21)
        c.line_to(x, bottom)
        c.stroke()
    disk(c, x, 22, 4, "88ffe2")
    return False
