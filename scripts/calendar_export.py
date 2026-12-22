#!/usr/bin/python3
"""Export local hourly blocks as RFC 5545 floating times, without notes or files."""
import datetime as dt
from pathlib import Path
import os
import tempfile
from gi.repository import GLib


def fold(line):
    part = bytearray()
    for c in line:
        encoded = c.encode("utf8")
        if len(part)+len(encoded)>75:
            yield part.decode()
            part = bytearray(b" ")
        part.extend(encoded)
    yield part.decode()


def export(path):
    data = GLib.KeyFile.new()
    if path.exists():
        data.load_from_file(str(path), GLib.KeyFileFlags.NONE)
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//LinuxUtilities//Calendar//EN"]
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for key in data.get_groups()[0]:
        start = dt.datetime.strptime(key, "%Y-%m-%dT%H")
        end = start+dt.timedelta(hours=data.get_integer(key,"duration") if "duration" in data.get_keys(key)[0] else 1)
        title = data.get_string(key, "title")
        for a,b in [("\\","\\\\"), (";", "\\;"), (",","\\,"), ("\r",""), ("\n","\\n")]:
            title = title.replace(a,b)
        category = ["Focus","Meeting","Personal","Buffer"][data.get_integer(key,"category")]
        uid = data.get_string(key,"uid") if "uid" in data.get_keys(key)[0] else key
        lines.extend(["BEGIN:VEVENT", f"UID:{uid}@linuxutilities.local", f"DTSTAMP:{stamp}",
                      f"DTSTART:{start:%Y%m%dT%H%M%S}", f"DTEND:{end:%Y%m%dT%H%M%S}",
                      f"SUMMARY:{title}", f"CATEGORIES:{category}", "END:VEVENT"])
    lines.append("END:VCALENDAR")
    return "".join(chunk+"\r\n" for line in lines for chunk in fold(line))


def main():
    import gi
    gi.require_version("Gtk","3.0")
    from gi.repository import Gtk
    dialog = Gtk.FileChooserDialog(title="Export events for Thunderbird", action=Gtk.FileChooserAction.SAVE)
    dialog.add_buttons("Cancel",Gtk.ResponseType.CANCEL,"Save",Gtk.ResponseType.ACCEPT)
    dialog.set_do_overwrite_confirmation(True)
    dialog.set_local_only(True)
    dialog.set_current_name("LinuxUtilities.ics")
    try:
        if dialog.run()!=Gtk.ResponseType.ACCEPT:
            return
        target = Path(dialog.get_filename())
        text = export(Path(GLib.get_user_data_dir())/"linuxutilities/calendar/events.ini")
        with tempfile.NamedTemporaryFile(dir=target.parent,mode="w",encoding="utf8",delete=False) as f:
            f.write(text)
        os.replace(f.name,target)
    except (GLib.Error,OSError,ValueError,IndexError) as exc:
        msg = Gtk.MessageDialog(transient_for=dialog,message_type=Gtk.MessageType.ERROR,
                                buttons=Gtk.ButtonsType.CLOSE,text=str(exc))
        msg.run()
        msg.destroy()
    finally:
        dialog.destroy()


if __name__=="__main__":
    main()
