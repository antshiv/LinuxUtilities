"""Draw in image coordinates and flatten before OCR or export."""
import io
import math
import time
import cairo
from gi.repository import Gtk, Gdk, GdkPixbuf


class Canvas(Gtk.DrawingArea):
    def __init__(self, changed):
        super().__init__()
        self.changed = changed
        self.image = self.drag = None
        self.tool = "Arrow"
        self.shapes = []
        self.marks = []
        self.set_size_request(300, 180)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK |
                        Gdk.EventMask.BUTTON1_MOTION_MASK)
        self.connect("draw", self.draw)
        self.connect("button-press-event", self.press)
        self.connect("motion-notify-event", self.motion)
        self.connect("button-release-event", self.release)

    def load(self, data):
        loader = GdkPixbuf.PixbufLoader.new_with_type("png")
        loader.write(data)
        loader.close()
        self.image = loader.get_pixbuf()
        self.shapes.clear()
        self.marks.clear()
        self.loaded_ns = time.monotonic_ns()
        self.drag = None
        self.refresh()

    def refresh(self):
        self.changed()
        self.queue_draw()

    def undo(self):
        if self.shapes:
            self.shapes.pop()
            self.marks.pop()
            self.refresh()

    def fit(self):
        w, h = self.get_allocated_width(), self.get_allocated_height()
        iw, ih = self.image.get_width(), self.image.get_height()
        scale = min(w / iw, h / ih)
        return scale, (w-iw*scale)/2, (h-ih*scale)/2

    def point(self, e):
        s, x, y = self.fit()
        return (min(max((e.x-x)/s, 0), self.image.get_width()),
                min(max((e.y-y)/s, 0), self.image.get_height()))

    def press(self, _, e):
        if self.image and e.button == 1:
            self.begin_ns = time.monotonic_ns()
            self.drag = (self.tool, [self.point(e)])
            self.changed()
            return True

    def motion(self, _, e):
        if self.drag:
            self.drag[1].append(self.point(e))
            self.queue_draw()

    def release(self, _, e):
        if self.drag and e.button == 1:
            self.motion(None, e)
            self.shapes.append(self.drag)
            self.marks.append(dict(tool=self.drag[0], start_ns=self.begin_ns, end_ns=time.monotonic_ns(),
                                   points=self.drag[1]))
            self.drag = None
            self.refresh()

    def draw(self, _, ctx):
        ctx.set_source_rgb(.035, .065, .11)
        ctx.paint()
        if self.image:
            scale, x, y = self.fit()
            ctx.translate(x, y)
            ctx.scale(scale, scale)
            self.paint(ctx)
        else:
            ctx.set_source_rgb(.7, .81, .9)
            ctx.set_font_size(16)
            msg = "Select a region or open a PNG to start drawing"
            ctx.move_to((self.get_allocated_width()-ctx.text_extents(msg)[2])/2,
                        self.get_allocated_height()/2)
            ctx.show_text(msg)

    def paint(self, ctx):
        Gdk.cairo_set_source_pixbuf(ctx, self.image, 0, 0)
        ctx.paint()
        width = max(3, self.image.get_width()/330)
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        for tool, points in self.shapes + ([self.drag] if self.drag else []):
            x, y = points[0]
            a, b = points[-1]
            if tool == "Redact":
                ctx.set_source_rgb(0, 0, 0)
                left, top = math.floor(min(x,a)), math.floor(min(y,b))
                ctx.rectangle(left, top, math.ceil(max(x,a))-left, math.ceil(max(y,b))-top)
                ctx.fill()
                continue
            if tool == "Box":
                ctx.rectangle(x, y, a-x, b-y)
            elif tool == "Pen":
                ctx.move_to(x,y)
                for p in points[1:]:
                    ctx.line_to(*p)
            else:
                ctx.move_to(x,y)
                ctx.line_to(a,b)
                for sign in (-1,1):
                    angle = math.atan2(b-y, a-x) + sign*.52
                    ctx.move_to(a,b)
                    ctx.line_to(a-4*width*math.cos(angle), b-4*width*math.sin(angle))
            ctx.set_line_width(width+2)
            ctx.set_source_rgba(0,0,0,.6)
            ctx.stroke_preserve()
            ctx.set_line_width(width)
            ctx.set_source_rgb(1,.36,.25)
            ctx.stroke()

    def png(self):
        if not self.image or self.drag:
            raise ValueError("Load a screenshot and finish drawing first.")
        out = io.BytesIO()
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, self.image.get_width(), self.image.get_height())
        self.paint(cairo.Context(surface))
        surface.write_to_png(out)
        return out.getvalue()
