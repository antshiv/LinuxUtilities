"""One temporary X11 selection transfer to the verified client."""
import ctypes as ct
import time


def _client_mask(xid):
    """Identify one X client, including its invisible GTK selection requestor."""
    class Client(ct.Structure):
        _fields_ = [('base', ct.c_ulong), ('mask', ct.c_ulong)]

    x11 = ct.CDLL('libX11.so.6')
    res = ct.CDLL('libXRes.so.1')
    x11.XOpenDisplay.restype = ct.c_void_p
    display = ct.c_void_p(x11.XOpenDisplay(None))
    if not display:
        raise RuntimeError("Cannot open X display")
    clients = ct.POINTER(Client)()
    count = ct.c_int()
    try:
        if res.XResQueryClients(display, ct.byref(count), ct.byref(clients)):
            for i in range(count.value):
                if xid & ~clients[i].mask == clients[i].base:
                    return clients[i].mask
        raise RuntimeError("Unable to identify the target X11 client")
    finally:
        if clients:
            x11.XFree(clients)
        x11.XCloseDisplay(display)


def transfer(xid, text, check_focus, trigger, *, clipboard=False):
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("GdkX11", "3.0")
    from gi.repository import Gtk, Gdk, GdkX11, GLib

    mask = _client_mask(xid)
    owner = Gtk.Invisible()
    owner.realize()
    selection = Gdk.SELECTION_CLIPBOARD if clipboard else Gdk.SELECTION_PRIMARY
    for name in ("text/plain;charset=utf-8", "UTF8_STRING"):
        Gtk.selection_add_target(owner, selection, Gdk.Atom.intern(name, False), 0)

    served = False
    error = None

    def request(widget, event):
        # Never expose dictation to a clipboard manager or unrelated X client.
        return (not isinstance(event.requestor, GdkX11.X11Window)
                or (event.requestor.get_xid() ^ xid) & ~mask != 0)

    def supply(widget, data, info, timestamp):
        nonlocal served, error
        if served or error:
            return
        try:
            check_focus()
            if not data.set_text(text, -1):
                raise RuntimeError("Target did not accept UTF-8 text")
            served = True
        except Exception as exc:
            error = exc

    owner.connect("selection-request-event", request)
    owner.connect("selection-get", supply)
    try:
        check_focus()
        if not Gtk.selection_owner_set(owner, selection, Gdk.CURRENT_TIME):
            raise RuntimeError("Cannot reserve the X11 selection")
        Gdk.Display.get_default().sync()
        trigger()
        deadline = time.monotonic() + 1.5
        context = GLib.MainContext.default()
        while not served and not error and time.monotonic() < deadline:
            if not context.iteration(False):
                time.sleep(.005)
        if error:
            raise error
        if not served:
            raise RuntimeError("No paste request from target. Enter withheld")
        Gdk.Display.get_default().sync()
        # Let VTE consume the selection notification before the submit key.
        time.sleep(.08)
    finally:
        owner.destroy()
        Gdk.Display.get_default().flush()
