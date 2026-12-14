"""Temporary X11 shortcut. No changes to the user's window manager config."""
from pathlib import Path
import subprocess
import sys


class Shortcut:
    def __init__(self, port, model):
        from Xlib import X, XK, display
        self.x = X
        self.port = port
        self.model = model
        self.child = None
        self.display = display.Display()
        self.root = self.display.screen().root
        self.active = self.display.intern_atom("_NET_ACTIVE_WINDOW")
        key = self.display.keysym_to_keycode(XK.XK_v)
        if not key:
            self.close()
            raise ValueError("No V key found")
        failures = []
        def failed(exc, request):
            failures.append(exc)
            return True
        for mask in (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask):
            self.root.grab_key(key, X.Mod4Mask | mask, False, X.GrabModeAsync,
                               X.GrabModeSync, onerror=failed)
        self.display.sync()
        if failures:
            self.close()
            raise ValueError("Super+V already belongs to another application. Use cke-voice note instead.")

    def poll(self):
        from Xlib import error
        X = self.x
        if self.child and self.child.poll() is not None:
            self.child = None
        while self.display.pending_events():
            event = self.display.next_event()
            if event.type != X.KeyPress:
                continue
            xid = None
            try:
                active = self.root.get_full_property(self.active, X.AnyPropertyType)
                if active and len(active.value):
                    window = self.display.create_resource_object("window", active.value[0])
                    if "terminator" in (v.lower() for v in (window.get_wm_class() or ())):
                        xid = window.id
            except error.BadWindow:
                pass
            finally:
                self.display.allow_events(X.AsyncKeyboard if xid else X.ReplayKeyboard, event.time)
                self.display.flush()
            if xid and not self.child:
                self.child = subprocess.Popen([sys.executable, Path(__file__).with_name("voice_split.py"),
                                               "--active-window", str(xid), "--note",
                                               "--server-model", self.model, "--port", str(self.port)])

    def close(self):
        self.display.close()


def welcome(port, model, bound):
    """The first take is always a note, even when launched beside an agent."""
    import voice_models
    name = voice_models.NAMES.get(model, "Whisper Base")
    print("\n  \033[1;36mCKE VOICE\033[0m    /    LOCAL DICTATION\n")
    print(f"  \033[1;32m● Ready\033[0m    {name} on this computer")
    print("  Audio and text stay in ~/VoiceNotes.")
    print("\n  1   Press Enter to start speaking.")
    print("  2   Press Enter again to finish.")
    print("  3   Type COPY to paste elsewhere, or Enter to keep the file.\n")
    print("  Try saying    Write a short checklist for testing the new voice interface.")
    print("  Microphone    Open Pavucontrol to choose your input.\n", flush=True)
    status = subprocess.call([sys.executable, str(Path(__file__).with_name("voice_note.py")),
                              "--copy-note", "--allow-default-mic", "--live",
                              "--server-port", str(port), "--server-model", model])
    shortcut = "Super+V" if bound else f"cke-voice note --port {port} --model {model}"
    print(f"\n  Next time in Terminator, use {shortcut}.")
    print("  Keep the server terminal open while you work.")
    input("\n  Press Enter to close this introduction. ")
    return status


if __name__ == "__main__":
    try:
        sys.exit(welcome(int(sys.argv[1]), sys.argv[2], sys.argv[3] == "bound"))
    except (KeyboardInterrupt, EOFError):
        sys.exit(130)
