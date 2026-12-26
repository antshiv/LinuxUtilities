"""Interactive Cairo view of the same live destinations used by the workspace tree."""
from math import pi
import cairo
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gtk, Gdk, Pango, PangoCairo

CYAN = (0.24, 0.88, 1)
BLUE = (0.41, 0.67, 0.97)
MINT = (0.31, 0.94, 0.73)
GOLD = (1, 0.73, 0.31)
RED = (1, 0.43, 0.41)
INK = (0.89, 0.95, 1)
MUTED = (0.61, 0.72, 0.85)


def status(row):
    code = row.get("exit")
    if code is not None:
        return f"Exit {code}", MINT if code == 0 else RED
    state = row["status"]
    if state == "Exited":
        return state, RED
    if state == "Accessible":
        return "Accessible", BLUE
    if not row["tab"]:
        return "Open", MINT
    if not row["pid"]:
        return "Unknown", MUTED
    return state, MINT


def rounded(cr, x, y, width, height, radius):
    cr.new_sub_path()
    for i, (px, py) in enumerate(((x+width-radius, y+radius), (x+width-radius, y+height-radius),
                                   (x+radius, y+height-radius), (x+radius, y+radius))):
        cr.arc(px, py, radius, (i-1)*pi/2, i*pi/2)
    cr.close_path()


def glow(cr, color, strength=1):
    for line, alpha in ((19, .024), (12, .04), (7, .065), (4, .1)):
        cr.set_line_width(line)
        cr.set_source_rgba(*color, alpha*strength)
        cr.stroke_preserve()


def link(cr, x, y, right, end, color, active):
    cr.save()
    mid = (x+right)/2
    cr.move_to(x, y)
    cr.curve_to(mid, y, mid, end, right-6, end)
    glow(cr, color, 1.25 if active else .42)
    gradient = cairo.LinearGradient(x, 0, right, 0)
    gradient.add_color_stop_rgba(0, *(GOLD if active else CYAN), .94)
    gradient.add_color_stop_rgba(1, *color, .95)
    cr.set_source(gradient)
    cr.set_line_width(2.1 if active else 1.6)
    cr.set_dash([3, 4])
    cr.stroke()
    cr.move_to(right-8, end-4)
    cr.line_to(right, end)
    cr.line_to(right-8, end+4)
    cr.close_path()
    cr.fill()
    cr.restore()


def text(cr, x, y, width, title, color=INK, size=14, bold=False):
    layout = PangoCairo.create_layout(cr)
    font = Pango.FontDescription("Sans Bold" if bold else "Sans")
    font.set_absolute_size(size*Pango.SCALE)
    layout.set_font_description(font)
    layout.set_width(int(width * Pango.SCALE))
    layout.set_alignment(Pango.Alignment.CENTER)
    layout.set_ellipsize(Pango.EllipsizeMode.END)
    layout.set_single_paragraph_mode(True)
    layout.set_text(title, -1)
    cr.move_to(x, y-layout.get_pixel_size()[1]/2)
    cr.set_source_rgb(*color)
    PangoCairo.show_layout(cr, layout)


def node(cr, x, y, width, title, color, subtitle="", bright=False, tinted=False, factor=1):
    height = 56 if subtitle else 38
    top = y-height/2
    rounded(cr, x, top, width, height, 8)
    if bright or tinted:
        glow(cr, color, 1.6 if bright else .7)
    gradient = cairo.LinearGradient(x, top, x+width*.28, top+height)
    for stop, base, tint in [(0, .135, .22), (1, .055, .075)]:
        gradient.add_color_stop_rgb(stop, *(base + shift + c*(tint if tinted or bright else tint*.32)
                                           for c,shift in zip(color,(0,.033,.07))))
    cr.set_source(gradient)
    cr.fill_preserve()
    cr.set_source_rgba(*color, .96 if bright else .56)
    cr.set_line_width(1.65 if bright else 1)
    cr.stroke()
    text(cr, x+5, y-10 if subtitle else y, width-10, title, color if tinted else INK, 14*factor, bright)
    if subtitle:
        text(cr, x+5, y+11, width-10, subtitle, color if bright else MUTED, 12*factor)


class RouteGraph(Gtk.DrawingArea):
    WIDTH = 744
    STEP = 86

    def __init__(self, select, inspect, caption):
        super().__init__()
        self.select, self.inspect, self.caption = select, inspect, caption
        self.rows, self.hits = [], []
        self.text_scale = 1.25
        self.scope = self.selected = self.hover = self.drag = None
        self.zoom = None
        self.dx = self.dy = 0
        self.set_size_request(165, 140)
        self.get_accessible().set_name("Workspace routes. Select destinations in the workspace tree.")
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK |
                        Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.SCROLL_MASK |
                        Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect("draw", self.render)
        self.connect("motion-notify-event", self.motion)
        self.connect("button-press-event", self.press)
        self.connect("button-release-event", self.release)
        self.connect("leave-notify-event", self.leave)
        self.connect("scroll-event", self.scroll)

    def update(self, scope, rows, selected):
        if scope != self.scope:
            self.fit()
        if [r["uid"] for r in rows] != [r["uid"] for r in self.rows]:
            self.hits = []
        self.scope, self.rows, self.selected = scope, rows, selected
        self.queue_draw()

    def fit(self):
        self.zoom = None
        self.dx = self.dy = 0
        self.queue_draw()

    def geometry(self):
        w, h = self.get_allocated_width(), self.get_allocated_height()
        height = max(240, len(self.rows)*self.STEP+38)
        scale = self.zoom or min(1.5, w/self.WIDTH, h/height)
        return w,h,height,scale

    def magnify(self, factor):
        old = self.geometry()[-1]
        self.zoom = max(.35, min(3, old*factor))
        self.dx *= self.zoom/old
        self.dy *= self.zoom/old
        self.queue_draw()

    def scroll(self, _, event):
        if event.state & Gdk.ModifierType.CONTROL_MASK:
            self.magnify(1.18 if event.direction == Gdk.ScrollDirection.UP else 1/1.18)
            return True
        return False

    def hit(self, event):
        return next((r for x,y,w,h,r in self.hits if x <= event.x <= x+w and y <= event.y <= y+h), None)

    def press(self, _, event):
        if event.button != 1:
            return False
        row = self.hit(event)
        if row:
            if event.type == Gdk.EventType.DOUBLE_BUTTON_PRESS:
                self.select(row["uid"])
                self.inspect()
            else:
                self.select(row["uid"])
        else:
            self.drag = event.x-self.dx, event.y-self.dy
        return True

    def release(self, *_):
        self.drag = None

    def leave(self, *_):
        self.hover = None
        self.queue_draw()

    def motion(self, _, event):
        row = self.hit(event)
        if self.drag:
            self.dx, self.dy = event.x-self.drag[0], event.y-self.drag[1]
            self.queue_draw()
        uid = row["uid"] if row else None
        if uid != self.hover:
            self.hover = uid
            cursor = "pointer" if row else "grab"
            self.get_window().set_cursor(Gdk.Cursor.new_from_name(self.get_display(), cursor))
            self.queue_draw()

    def render(self, _, cr):
        w,h,height,scale = self.geometry()
        self.caption.set_text(f"{round(scale*100)}%")
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_source_rgb(.041,.075,.135)
        cr.paint()
        for length, extent, offset in ((w,self.WIDTH,"dx"),(h,height,"dy")):
            bound = max(0,(extent*scale-length)/2)
            setattr(self,offset,max(-bound,min(bound,getattr(self,offset))))
        ox,oy = w/2+self.dx-self.WIDTH*scale/2, h/2+self.dy-height*scale/2
        cr.set_line_width(1)
        cr.set_source_rgba(.36,.53,.72,.135)
        for i in range(int(ox%32),w,32):
            cr.move_to(i+.5,0)
            cr.line_to(i+.5,h)
        for j in range(int(oy%32),h,32):
            cr.move_to(0,j+.5)
            cr.line_to(w,j+.5)
        cr.stroke()
        self.hits = []
        if not self.rows:
            text(cr,0,h/2,w,"No windows on this workspace",MUTED)
            return
        cr.translate(ox,oy)
        cr.scale(scale,scale)
        cy = height/2
        halo = cairo.RadialGradient(95,cy,4,95,cy,155)
        halo.add_color_stop_rgba(0,*CYAN,.23)
        halo.add_color_stop_rgba(1,*CYAN,0)
        cr.set_source(halo)
        cr.paint()
        ys = [cy+(i-(len(self.rows)-1)/2)*self.STEP for i in range(len(self.rows))]
        for selected in (False, True):
            for row,y in zip(self.rows,ys):
                if (row["uid"] == self.selected) != selected:
                    continue
                link(cr,164,cy,264,y,GOLD if selected else CYAN,selected)
        def draw_node(*args, **kwargs):
            node(cr, *args, **kwargs, factor=self.text_scale)
        for row,y in zip(self.rows,ys):
            active = row["uid"] == self.selected
            hover = row["uid"] == self.hover
            state, tint = status(row)
            color = GOLD if active else CYAN if hover else BLUE
            link(cr,429,y,466,y,color,active)
            link(cr,583,y,617,y,tint,active)
            prefix = f"W{row['workspace']}  ·  " if self.scope is None else ""
            name = f"Pane {row['number']}" if row["tab"] else f"Window {row['window']}"
            detail = f"Terminal {row['window']}  /  Tab {row['tab']}" if row["tab"] else row["title"]
            draw_node(264,y,165,prefix+name,color,detail,active or hover)
            process = f"PID {row['pid']}" if row["pid"] else "Terminator" if row["tab"] else "Application"
            if row["pid"] and self.text_scale > 1.05:
                draw_node(466,y,117,str(row["pid"]),color,"PID",active)
            else:
                draw_node(466,y,117,process,color,bright=active)
            draw_node(617,y,110,state,tint,tinted=True)
            self.hits.append((ox+264*scale,oy+(y-29)*scale,463*scale,58*scale,row))
        for sign in (-1,1):
            for i in range(3):
                cr.set_source_rgba(*CYAN,.88-i*.26)
                cr.set_line_width(2.3)
                cr.new_path()
                cr.arc(91,cy,41+i*8,sign*pi/2-.42,sign*pi/2+.42)
                cr.stroke()
        root = "All workspaces" if self.scope is None else f"Workspace {self.scope}"
        draw_node(18,cy,146,root,CYAN,f"{len(self.rows)} destinations" if len(self.rows)!=1 else "1 destination",True)
