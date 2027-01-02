#!/usr/bin/python3
"""One session-wide break clock, shared by both Linux Utilities windows."""
import fcntl
import math
import os
import sys
import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
import json
from pathlib import Path
import subprocess
import time
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib, Gdk, Gio

BUS = "org.linuxutilities.Breaks"
OBJECT = "/org/linuxutilities/Breaks"
TIPS = ("Take a sip of water.", "Stand up and stretch.", "Take a short walk.",
        "Pause for a few easy breaths.", "Have some fruit if you are hungry.")
PREFS = Path(GLib.get_user_config_dir()) / "linuxutilities/breaks.json"


MODES = {"continuous": "Continuous", "active": "Active only", "adaptive": "Adaptive"}
DELAYS = (1, 2, 5, 10, 15, 20, 30)


VOICE_LOCK = Path(GLib.get_user_runtime_dir()) / "cke-voice-overlay.lock"


def voice_active():
    # The lock file remains after exit. Only a live exclusive owner counts.
    try:
        with VOICE_LOCK.open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except OSError:
        pass
    return False


class IdleMonitor:
    """Read only the X server's idle duration, at most once per second."""
    def __init__(self):
        self.display = None
        self.next_check = 0
        self.seconds = None

    def read(self, now):
        if now >= self.next_check:
            try:
                if self.display is None:
                    from Xlib.display import Display
                    self.display = Display()
                self.seconds = self.display.screen().root.screensaver_query_info().idle / 1000
                self.next_check = now + 1
            except Exception as error:
                # Missing extension or disconnected display. Keep reminders running.
                print(f"Idle detection unavailable: {error}", file=sys.stderr)
                self.display = self.seconds = None
                self.next_check = now + 60
        return self.seconds


class Clock:
    def __init__(self, now):
        self.last = now
        self.elapsed = 0
        self.snooze = 0

        self.away = False

    def tick(self, now, minutes, mode="continuous", idle=None, threshold=600):
        delta, self.last = now-self.last, now
        # Count through the grace period, then freeze until input resumes.
        was_away = self.away
        self.away = bool(minutes and mode != "continuous" and idle is not None and idle >= threshold)
        if self.away:
            if mode == "adaptive":
                self.elapsed = self.snooze = 0
            elif not was_away:
                self.elapsed += max(0, delta - (idle - threshold))
            return False
        if was_away:
            return False
        # Monotonic time excludes system suspend.
        if minutes and delta > 0:
            self.elapsed += delta
        return minutes and self.elapsed >= (self.snooze or minutes*60)


class Breaks:
    def __init__(self, publish):
        self.publish = publish
        self.dialog = None
        self.comfort = False
        self.last_status = ""
        self.last_publish = 0
        self.testing = False
        self.last_voice = -math.inf
        self.pending = False
        self.obscured = False
        self.clock = Clock(time.monotonic())
        self.mode, self.delay = "continuous", 10
        self.monitor = IdleMonitor()
        self.resting_since = None
        self.popup = None
        self.covers = []
        self.index = 0
        self.minutes, self.dark, self.voice = 20, False, False
        try:
            settings = json.loads(PREFS.read_text())
            if settings["minutes"] in (0,10,15,20,30,45,60):
                self.minutes = settings["minutes"]
            self.dark = settings["dark"] is True
            self.voice = settings["voice"] is True
            if settings.get("mode") in tuple(MODES):
                self.mode = settings["mode"]
            if type(settings.get("delay")) is int and settings["delay"] in DELAYS:
                self.delay = settings["delay"]
        except (OSError, ValueError, TypeError, KeyError):
            pass
        self.tick()
        self.timer = GLib.timeout_add(250, self.tick)

    def settings(self, *_):
        if self.dialog:
            self.dialog.present()
            return
        dialog = self.dialog = Gtk.Dialog(title="Linux Utilities · Break settings")
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Save", Gtk.ResponseType.OK).get_style_context().add_class("suggested-action")
        box = dialog.get_content_area()
        box.set_border_width(22)
        box.set_spacing(14)
        self.countdown = Gtk.Label(label=self.last_status)
        self.countdown.set_name("break-countdown")
        box.add(self.countdown)
        actions = Gtk.Box(spacing=8)
        box.add(actions)
        for name, callback in (("Rest now", self.blank), ("Restart interval", self.finish),
                               ("Test reminder", self.test)):
            btn = Gtk.Button(label=name)
            btn.connect("clicked", lambda _,cb=callback: self.dialog_action(cb))
            actions.pack_start(btn,True,True,0)
        interval = Gtk.ComboBoxText()
        for n in (0,10,15,20,30,45,60):
            interval.append(str(n), f"Remind every {n} min" if n else "Reminders off")
        interval.set_active_id(str(self.minutes))
        row = Gtk.Box(spacing=12)
        row.add(Gtk.Label(label="Reminder interval"))
        row.pack_end(interval, False, False, 0)
        box.add(row)
        box.add(Gtk.Separator())
        modes = Gtk.Box(homogeneous=True)
        modes.get_style_context().add_class("linked")
        buttons = {}
        for key, title in MODES.items():
            button = Gtk.RadioButton.new_with_label_from_widget(buttons.get("continuous"), title)
            button.set_mode(False)
            modes.add(button)
            buttons[key] = button
        buttons[self.mode].set_active(True)
        box.add(modes)
        hint = Gtk.Label(xalign=0)
        hint.set_line_wrap(True)
        hint.set_max_width_chars(48)
        box.add(hint)
        idle_row = Gtk.Box(spacing=12)
        idle_row.add(Gtk.Label(label="No keyboard or mouse input for"))
        delay = Gtk.ComboBoxText()
        for n in DELAYS:
            delay.append(str(n), f"{n} min")
        delay.set_active_id(str(self.delay))
        idle_row.pack_end(delay, False, False, 0)
        box.add(idle_row)

        def selected():
            return next(key for key, button in buttons.items() if button.get_active())

        def preview(*_):
            key = selected()
            enabled = interval.get_active_id() != "0"
            modes.set_sensitive(enabled)
            idle_row.set_sensitive(enabled and key != "continuous")
            hint.set_text({
                "continuous": "Keep counting while you read, watch a video or step away.",
                "active": "Pause after the idle time below. Resume where you left off on your next input.",
                "adaptive": "Count a long pause as a break. Start a full interval on your next input.",
            }[key] if enabled else "Choose a reminder interval to enable breaks.")

        for button in buttons.values():
            button.connect("toggled", preview)
        interval.connect("changed", preview)
        preview()
        box.add(Gtk.Separator())
        dark = Gtk.CheckButton(label="After a 10-second warning, darken screens for 20 seconds")
        dark.set_active(self.dark)
        voice = Gtk.CheckButton(label="Speak reminders through the current audio output")
        voice.set_active(self.voice)
        box.add(dark)
        box.add(voice)
        box.add(Gtk.Label(label="All workspaces  ·  System sleep pauses the timer"))
        if self.comfort:
            box.add(Gtk.Label(label="Eye Comfort temporarily enables spoken reminders."))
        dialog.show_all()
        dialog.present()
        if dialog.run() == Gtk.ResponseType.OK:
            old = self.minutes
            self.minutes = int(interval.get_active_id())
            self.mode, self.delay = selected(), int(delay.get_active_id())
            self.monitor.next_check = 0
            self.dark, self.voice = dark.get_active(), voice.get_active()
            if self.minutes != old:
                self.finish()
            try:
                PREFS.parent.mkdir(parents=True,exist_ok=True)
                GLib.file_set_contents(str(PREFS), json.dumps(dict(minutes=self.minutes,
                    dark=self.dark, voice=self.voice, mode=self.mode, delay=self.delay)).encode())
            except (OSError,GLib.Error) as exc:
                print(f"Cannot save break settings: {exc}", file=sys.stderr)
        dialog.destroy()
        self.dialog = None

    def dialog_action(self, callback):
        self.dialog.response(Gtk.ResponseType.CANCEL)
        GLib.idle_add(lambda: (callback(), False)[1])

    def test(self):
        if not self.popup and not self.covers:
            self.remind(test=True)

    def status_text(self, now):
        if self.testing:
            return "Test reminder"
        if self.pending:
            return "Break pending"
        if self.covers or self.popup:
            left = max(0,math.ceil(self.until-now))
            return f"Resting · {left}s" if self.covers else f"Break due · {left}s"
        if not self.minutes:
            return "Breaks off"
        seconds = max(0,math.ceil((self.clock.snooze or self.interval()*60)-self.clock.elapsed))
        if self.resting_since is not None:
            return "Rest detected · Awaiting input"
        if self.clock.away:
            if self.mode == "adaptive":
                return "Ready · Awaiting input"
            return f"Paused · {seconds//60:02}:{seconds%60:02}"
        if self.mode != "continuous" and self.monitor.seconds is None:
            return f"No idle data · {seconds//60:02}:{seconds%60:02}"
        label = "Snoozed" if self.clock.snooze else "Break in"
        return f"{label} {seconds//60:02}:{seconds%60:02}"

    def interval(self):
        return min(self.minutes,20) if self.comfort else self.minutes

    def tick(self):
        now = time.monotonic()
        expired = self.popup and not self.testing and now - self.shown_at >= 10
        if expired and self.monitor.seconds is not None:
            self.monitor.next_check = 0
        idle = self.monitor.read(now) if self.minutes else None
        self.monitor.seconds = idle
        if voice_active():
            self.last_voice = now
        # Dictation counts as activity, even without keyboard or mouse input.
        if idle is not None:
            idle = min(idle, now - self.last_voice)
        if self.resting_since is not None:
            self.clock.last = now
            if idle is None or idle < self.resting_since or not self.minutes:
                self.resting_since = None
            else:
                self.resting_since = idle
        if expired and now - self.last_voice >= 10:
            if idle is None or idle >= 10:
                self.finish()
                self.resting_since = idle
            elif self.obscured or not self.popup.get_mapped() or (self.auto_dark and not self.popup.is_active()):
                self.finish(300)
        due = self.clock.tick(now, self.interval(), self.mode, idle, self.delay * 60)
        blocked = now - self.last_voice < 2 or bool(Gtk.grab_get_current())
        if self.popup and not self.testing and (blocked or self.clock.away):
            # Destroy only the warning. finish() would consume the reminder.
            self.popup.destroy()
            self.popup = None
        was_pending = self.pending
        self.pending = bool(due and blocked and not self.covers and not self.testing)
        if self.popup and not self.testing and (
                self.obscured or not self.popup.get_mapped()
                or (self.auto_dark and not self.popup.is_active())):
            self.pending = True
            self.until = now + (10 if self.auto_dark else 30)
            if self.auto_dark:
                self.warning.set_text("Waiting for focus  ·  Click to resume")
        elif self.popup and was_pending:
            self.until = now + (10 if self.auto_dark else 30)
        text = self.status_text(now)
        if text != self.last_status or now-self.last_publish >= 1:
            self.last_status = text
            self.last_publish = now
            self.publish(text)
            if self.dialog:
                self.countdown.set_text(text)
        if self.covers:
            if now >= self.until:
                self.finish()
        elif self.pending:
            return True
        elif self.popup:
            left = self.until-now
            if left <= 0:
                # A hidden or missed warning must never trigger a surprise blackout.
                if self.auto_dark:
                    if left <= -2:
                        self.until = now + 10
                    elif not self.defer_for_voice():
                        self.blank()
                else:
                    self.finish()
            elif self.auto_dark:
                self.warning.set_text(f"Screens darken in {math.ceil(left)} seconds  ·  Esc skips")
        elif due and not blocked:
            self.remind()
        return True

    def visibility(self, popup, event):
        if popup is self.popup:
            self.obscured = event.state == Gdk.VisibilityState.FULLY_OBSCURED
        return False

    def defer_for_voice(self):
        # Dictation can start after tick's first check, during status publication.
        if not voice_active():
            return False
        self.last_voice = time.monotonic()
        self.pending = True
        if self.popup:
            self.popup.destroy()
            self.popup = None
        return True

    def remind(self, test=False):
        if not test and self.defer_for_voice():
            return
        self.pending = self.obscured = False
        self.testing = test
        self.shown_at = time.monotonic()
        self.auto_dark = self.dark and not test
        self.until = time.monotonic() + (10 if self.auto_dark else 30)
        popup = self.popup = Gtk.Window()
        popup.add_events(Gdk.EventMask.VISIBILITY_NOTIFY_MASK)
        popup.connect("visibility-notify-event", self.visibility)
        popup.set_title("Linux Utilities · Eye break")
        popup.set_keep_above(True)
        popup.set_skip_taskbar_hint(True)
        popup.set_type_hint(Gdk.WindowTypeHint.DIALOG if self.auto_dark else Gdk.WindowTypeHint.NOTIFICATION)
        popup.set_accept_focus(self.auto_dark)
        popup.set_decorated(False)
        popup.set_position(Gtk.WindowPosition.CENTER)
        popup.connect("delete-event", lambda *_: self.finish())
        popup.connect("key-press-event", lambda _,e: self.finish() if e.keyval == Gdk.KEY_Escape else False)
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        panel.set_border_width(20)
        popup.add(panel)
        tip = TIPS[self.index%len(TIPS)]
        self.index += 1
        if test:
            panel.add(Gtk.Label(label="Test reminder · Your countdown continues"))
        panel.add(Gtk.Label(label="Look across the room for 20 seconds. Blink gently."))
        panel.add(Gtk.Label(label=tip))
        self.warning = Gtk.Label(label="Screens darken in 10 seconds  ·  Esc skips" if self.auto_dark else "Auto-dismiss after 10 seconds idle")
        panel.add(self.warning)
        row = Gtk.Box(spacing=10)
        panel.add(row)
        controls = [("Dismiss test", self.finish)] if test else [
            ("Rest now", self.blank), ("In 5 min", lambda:self.finish(300)), ("Skip",self.finish)]
        for title, fn in controls:
            b = Gtk.Button(label=title)
            b.connect("clicked",lambda _,fn=fn:fn())
            row.pack_start(b,True,True,0)
        popup.show_all()
        if self.auto_dark:
            popup.present()
        if self.voice or self.comfort:
            try:
                subprocess.Popen(["spd-say","Look into the distance for twenty seconds. "+tip+
                                  (" Screens darken in ten seconds." if self.auto_dark else "")])
            except OSError:
                self.warning.set_text("Speech unavailable. Check the speech dispatcher.")

    def finish(self, snooze=0):
        self.pending = False
        screens, self.covers = self.covers, []
        if self.popup:
            self.popup.destroy()
            self.popup = None
        for cover in screens:
            cover.destroy()
        if self.testing:
            self.testing = False
            return True
        self.resting_since = None
        self.clock.away = False
        self.clock.last = time.monotonic()
        self.clock.elapsed = 0
        self.clock.snooze = snooze
        return True

    def blank(self):
        self.testing = False
        self.finish()
        self.until = time.monotonic()+20
        screen = Gdk.Screen.get_default()
        for monitor in range(screen.get_n_monitors()):
            cover = Gtk.Window()
            cover.set_title("Linux Utilities · Rest")
            cover.set_decorated(False)
            cover.set_keep_above(True)
            cover.set_skip_taskbar_hint(True)
            cover.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
            for event in ("key-press-event","button-press-event","delete-event"):
                cover.connect(event,lambda *_:self.finish())
            cover.connect("draw",self.paint)
            self.covers.append(cover)
            cover.fullscreen_on_monitor(screen,monitor)
            cover.show_all()
        if self.covers:
            self.covers[0].present()

    @staticmethod
    def paint(_,cr):
        cr.set_source_rgb(0,0,0)
        cr.paint()
        return True


class Service(dbus.service.Object):
    def __init__(self, bus):
        name = dbus.service.BusName(BUS, bus=bus, do_not_queue=True)
        super().__init__(name, OBJECT)
        self.breaks = Breaks(self.Tick)
        bus.add_signal_receiver(self.owner_changed, "NameOwnerChanged", "org.freedesktop.DBus",
                                arg0="org.linuxutilities.WorkspaceCenter")

    def owner_changed(self, name, old, new):
        if not new:
            self.breaks.comfort = False

    @dbus.service.signal(BUS, signature="s")
    def Tick(self, text):
        pass

    @dbus.service.method(BUS, in_signature="s", out_signature="s")
    def Control(self, action):
        b = self.breaks
        if action in ("comfort-on", "comfort-off"):
            b.comfort = action == "comfort-on"
        elif action in ("settings", "rest", "test"):
            fn = {"settings":b.settings, "rest":b.blank, "test":b.test}[action]
            GLib.idle_add(lambda: (fn(), False)[1])
        elif action == "restart":
            b.testing = False
            b.finish()
        elif action not in ("status","start"):
            raise ValueError("Unknown timer action")
        return b.status_text(time.monotonic())


def launch(action):
    return subprocess.Popen([sys.executable, str(Path(__file__).resolve()), action])


class BreakControls:
    """Client only. Neither window owns the countdown."""
    def __init__(self, window, bar):
        self.status = Gtk.Button(label="Breaks starting…")
        self.status.connect("clicked",lambda *_:launch("settings"))
        bar.pack_start(self.status,False,False,0)
        rest = Gtk.Button(label="Rest now")
        rest.connect("clicked",lambda *_:launch("rest"))
        bar.pack_start(rest,False,False,0)
        self.last = time.monotonic()
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION,None)
        self.sub = self.bus.signal_subscribe(BUS,BUS,"Tick",OBJECT,None,Gio.DBusSignalFlags.NONE,self.update)
        self.watch = GLib.timeout_add_seconds(2,self.check)
        window.connect("destroy",self.close)
        launch("start")

    def update(self, bus, sender, path, iface, signal, args):
        self.last = time.monotonic()
        self.status.set_label(args.unpack()[0]+"  ▾")

    def check(self):
        if time.monotonic()-self.last > 4:
            self.status.set_label("Breaks offline · Retry")
        return True

    def close(self,*_):
        GLib.source_remove(self.watch)
        self.bus.signal_unsubscribe(self.sub)


def main(action):
    DBusGMainLoop(set_as_default=True)
    bus = dbus.SessionBus()
    if action == "serve":
        css = Gtk.CssProvider()
        css.load_from_data(b"""
            window, dialog {background:#101c2d; color:#ecf5ff}
            label {font-size:13pt; color:#dce9fa}
            #break-countdown {font-size:23pt; font-weight:bold; color:#67e3df}
            button {padding:8px; border-radius:8px; background:#213956; border:1px solid #416384; text-shadow:none}
            combobox, combobox *, menuitem * {color:#ecf5ff; font-size:13pt}
            combobox:disabled * {color:#92a7bf}
            button:checked {background:#116060; border-color:#67e3df}
            button:checked label {color:#aafff4; font-weight:bold}
            button:disabled label, label:disabled {color:#92a7bf}
            menu, menuitem {background:#213956}
            menuitem:hover {background:#13676e}
            button:hover, button.suggested-action {background:#13676e}
            checkbutton {padding:4px}
        """)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, 600)
        try:
            service = Service(bus)
        except dbus.exceptions.NameExistsException:
            return 0
        Gtk.main()
        return 0
    if action not in ("status","start","settings","test","rest","restart","comfort-on","comfort-off"):
        sys.exit("Usage: linuxutilities breaks [status|settings|start|test|rest|restart]")
    if not bus.name_has_owner(BUS):
        if action == "status":
            sys.exit("Breaks offline. Run linuxutilities breaks start")
        command = [sys.executable,str(Path(__file__).resolve()),"serve"]
        if bus.name_has_owner("org.freedesktop.systemd1"):
            # Use this login's display even if the systemd user manager predates X11.
            env = [f"--setenv={key}={os.environ[key]}" for key in
                   ("DISPLAY","XAUTHORITY","XDG_CONFIG_HOME") if key in os.environ]
            subprocess.run(["systemd-run","--user","--quiet","--collect","--unit=linuxutilities-breaks",
                            "--property=Restart=on-failure",*env,*command],timeout=5)
        else:
            subprocess.Popen(command,start_new_session=True,stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        for _ in range(100):
            if bus.name_has_owner(BUS):
                break
            time.sleep(.05)
        else:
            sys.exit("Break service did not start. Check the X11 session.")
    proxy = bus.get_object(BUS,OBJECT)
    status = dbus.Interface(proxy,BUS).Control(action,timeout=3)
    if action in ("status","restart"):
        print(status)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv)>1 else "status"))
