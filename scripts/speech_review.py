"""GTK3 waveform and bounded local playback for Start + V PCM recordings."""

import wave

import gi
import numpy as np

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk


def waveform(path):
    # Start + V stores signed 16-bit PCM. Limit each read even for long recordings.
    with wave.open(str(path)) as src:
        frames, rate, channels = (
            src.getnframes(),
            src.getframerate(),
            src.getnchannels(),
        )
        if src.getsampwidth() != 2 or not frames:
            raise ValueError("Waveform requires nonempty 16-bit PCM audio.")
        peaks = np.zeros(600)
        for i in range(600):
            remaining = (i + 1) * frames // 600 - src.tell()
            while remaining > 0:
                samples = np.frombuffer(
                    src.readframes(min(remaining, 65536)), dtype="<i2"
                )
                if not samples.size or samples.size % channels:
                    raise ValueError("Incomplete recording")
                peaks[i] = max(peaks[i], int(samples.max()), -int(samples.min()))
                remaining -= samples.size // channels
        return frames / rate, rate, channels, peaks / max(1, peaks.max())


def stamp(seconds):
    return f"{int(seconds) // 60:02d}:{seconds % 60:04.1f}"


class Review(Gtk.Box):
    def __init__(self, status, sink=None):
        self.sink = sink
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.status = status
        self.stream = None
        self.timer = None
        self.start = None
        self.canvas = Gtk.DrawingArea()
        self.canvas.set_size_request(200, 78)
        self.canvas.set_tooltip_text(
            "Click to seek. Drag to select a section for replay."
        )
        self.canvas.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.BUTTON1_MOTION_MASK
        )
        self.canvas.connect("draw", self.draw)
        for signal in (
            "button-press-event",
            "motion-notify-event",
            "button-release-event",
        ):
            self.canvas.connect(signal, self.pointer)
        self.pack_start(self.canvas, True, True, 0)
        row = Gtk.Box(spacing=5)
        self.pack_start(row, False, False, 0)

        def button(title, fn):
            b = Gtk.Button(label=title)
            b.connect("clicked", lambda _: fn())
            row.pack_start(b, False, False, 0)
            return b

        self.play = button("▶ Play", self.toggle)
        button("−5 s", lambda: self.skip(-5))
        button("+5 s", lambda: self.skip(5))
        button("Full clip", self.reset)
        self.rate = Gtk.ComboBoxText()
        for rate in ("0.75", "1", "1.25", "1.5"):
            self.rate.append(rate, rate + "×")
        self.rate.set_active(1)
        self.rate.connect("changed", lambda *_: self.seek())
        row.pack_start(self.rate, False, False, 0)
        self.volume = Gtk.VolumeButton()
        self.volume.set_value(0.8)
        self.volume.connect("value-changed", self.adjust)
        row.pack_start(self.volume, False, False, 0)
        self.clock = Gtk.Label(xalign=1)
        row.pack_start(self.clock, True, True, 0)
        self.load(None)

    def adjust(self, _, value):
        if self.stream:
            self.stream.set_property("volume", value)

    def load(self, path):
        self.stop()
        self.path = None
        self.duration = self.position = 0
        self.peaks = []
        self.start = None
        self.set_sensitive(False)
        self.reset()
        if not path:
            return "No recording"
        self.duration, rate, channels, self.peaks = waveform(path)
        self.path = path
        self.set_sensitive(True)
        self.reset()
        audio = "Mono" if channels == 1 else f"{channels} channels"
        return f"{stamp(self.duration)}   ·   {rate / 1000:g} kHz   ·   {audio}"

    def reset(self):
        self.lo, self.hi, self.position = 0, self.duration, 0
        self.seek()

    def update(self):
        end = stamp(self.duration)
        if self.lo or self.hi < self.duration:
            end = f"{self.hi - self.lo:.1f}s selected"
        self.clock.set_text(f"{stamp(self.position)}  /  {end}")
        self.canvas.queue_draw()

    def pointer(self, widget, event):
        time = max(
            0,
            min(self.duration, event.x / widget.get_allocated_width() * self.duration),
        )
        if event.type == Gdk.EventType.BUTTON_PRESS:
            if event.button != 1:
                return False
            self.stop()
            self.start = time
        if self.start is None:
            return False
        self.lo, self.hi = sorted((self.start, time))
        if self.hi - self.lo < 0.05:
            self.lo, self.hi = 0, self.duration
            self.position = time
        else:
            self.position = self.lo
        if event.type == Gdk.EventType.BUTTON_RELEASE:
            self.start = None
        self.update()
        return True

    def draw(self, widget, cr):
        w, h = widget.get_allocated_width(), widget.get_allocated_height()
        if not self.duration:
            return
        bars = min(300, max(1, w // 4))
        for i in range(bars):
            peak = max(self.peaks[i * 600 // bars : (i + 1) * 600 // bars])
            size = max(2, h * 0.9 * peak**0.72)
            cr.set_source_rgba(
                0.23,
                0.82 - i / bars * 0.22,
                1,
                0.96 if i / bars < self.position / self.duration else 0.63,
            )
            cr.rectangle(i * w / bars, (h - size) / 2, 2.4, size)
            cr.fill()
        k = w / self.duration
        if self.lo or self.hi < self.duration:
            cr.set_source_rgba(0.2, 0.9, 1, 0.17)
            cr.rectangle(self.lo * k, 1, (self.hi - self.lo) * k, h - 2)
            cr.fill_preserve()
            cr.set_source_rgb(0.36, 0.86, 0.97)
            cr.stroke()
        cr.set_source_rgb(0.66, 1, 0.93)
        cr.rectangle(self.position * k, 0, 2, h)
        cr.fill()

    def skip(self, seconds):
        self.position = max(self.lo, min(self.hi, self.position + seconds))
        self.seek()

    def seek(self):
        self.update()
        if not self.stream:
            return
        gst = self.gst
        if self.position >= self.hi:
            self.stop()
            return
        if not self.stream.seek(
            float(self.rate.get_active_id()),
            gst.Format.TIME,
            gst.SeekFlags.FLUSH | gst.SeekFlags.ACCURATE,
            gst.SeekType.SET,
            int(self.position * gst.SECOND),
            gst.SeekType.SET,
            int(self.hi * gst.SECOND),
        ):
            self.stop()
            self.status.set_text("Could not seek in this recording.")

    def toggle(self):
        if self.stream:
            self.stop()
            return
        try:
            gi.require_version("Gst", "1.0")
            from gi.repository import Gst

            Gst.init(None)
            self.gst = Gst
            self.stream = Gst.ElementFactory.make("playbin")
            if not self.stream:
                raise ValueError("Install GStreamer playback plugins.")
            if self.sink:
                self.stream.set_property("audio-sink", self.sink)
            self.stream.set_property("uri", self.path.resolve().as_uri())
            self.adjust(None, self.volume.get_value())
            tempo = Gst.ElementFactory.make("scaletempo")
            if tempo:
                self.stream.set_property("audio-filter", tempo)
            self.stream.set_state(Gst.State.PAUSED)
            self.ready = False
            self.play.set_label("Ⅱ Pause")
            self.timer = GLib.timeout_add(50, self.poll)
        except (ImportError, ValueError, GLib.Error) as exc:
            self.stop()
            self.status.set_text(str(exc))

    def poll(self):
        gst = self.gst
        msg = self.stream.get_bus().pop_filtered(
            gst.MessageType.EOS | gst.MessageType.ERROR | gst.MessageType.ASYNC_DONE
        )
        if msg and msg.type != gst.MessageType.ASYNC_DONE:
            if msg.type == gst.MessageType.ERROR:
                self.status.set_text(msg.parse_error()[0].message)
            else:
                self.position = self.lo
            self.stop()
            self.update()
            return False
        if not self.ready:
            if msg:
                self.ready = True
                if self.position >= self.hi:
                    self.position = self.lo
                self.seek()
                if self.stream:
                    self.stream.set_state(gst.State.PLAYING)
            return bool(self.stream)
        ok, pos = self.stream.query_position(gst.Format.TIME)
        if ok:
            self.position = pos / gst.SECOND
            self.update()
        return True

    def stop(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = None
        if self.stream:
            self.stream.set_state(self.gst.State.NULL)
            self.stream = None
        self.play.set_label("▶ Play")
