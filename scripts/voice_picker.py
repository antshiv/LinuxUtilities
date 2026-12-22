"""Small keyboard picker for Super+V. No audio or network activity here."""
import curses
import voice_models
from pathlib import Path
import os
import sys
from voice_ryzen import MODELS


def whisper_available():
    paths = (voice_models.HOME/"run", Path.home()/".cache/ck-engine-v8/models/whisper-base-local",
             Path.home()/".local/share/voice-cke/current")
    return any(all((path/role/"libmodel.so").is_file() for role in ("encoder", "decoder"))
               for path in paths)


def choices(allow_remote, query=""):
    rows = [("", "Whisper Base", "Voice note"),
            ("b", "Whisper Base", "Batch"),
            ("n", "Whisper Base", "Long narration")]
    installed = voice_models.installed()
    if installed and not whisper_available():
        rows = []
    rows.extend((key, voice_models.NAMES[name], "Live") for key, name in installed.items())
    if allow_remote:
        rows.extend((key, name, "Live") for key, name in MODELS.items())
    words = query.lower().split()
    return [row for row in rows if all(word in (
        ("ryzen ssh " if row[0] in MODELS else "local ") + " ".join(row[1:]).lower()
    ) for word in words)]


def _menu(screen, allow_remote, revision):
    curses.set_escdelay(80)
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    colors = [0] * 4
    if curses.has_colors() and "NO_COLOR" not in os.environ:
        try:
            curses.use_default_colors()
            for i, fg in enumerate((curses.COLOR_CYAN, curses.COLOR_GREEN, curses.COLOR_MAGENTA), 1):
                curses.init_pair(i, fg, -1)
                colors[i] = curses.color_pair(i)
        except curses.error:
            pass
    _, cyan, green, purple = colors
    bold = curses.A_BOLD
    pos, query = 0, None
    while True:
        h, w = screen.getmaxyx()
        rows = choices(allow_remote, query or "")
        screen.erase()

        def line(y, text, style=0):
            if y < h and w > 1:
                try:
                    screen.addnstr(y, 0, text, w-1, style)
                except curses.error:
                    pass

        if h < 6 or w < 30:
            line(0, "Enlarge pane or Esc to exit")
        else:
            line(0, "  CKE  /  VOICE   " + revision, cyan | bold)
            line(1, "  /" + query + "▏" if query is not None else
                 ("  ↑ ↓  Browse   /  Search   Enter  Choose" if w >= 43 else "  ↑↓ Move   / Find   Enter"), cyan)
            count = h - 4
            first = max(0, pos-count+1)
            for i, (key, name, purpose) in enumerate(rows[first:first+count], first):
                remote = key in MODELS
                label = name if remote or key in voice_models.KEYS else ("Whisper · " + purpose)
                if w < 40:
                    label = {"m": "Cohere 2 Nano", "c": "Cohere 2 (2B)",
                             "n": "Long narration", "": "Whisper Base"}.get(key, label)
                host = "Ryzen" if remote else "Local"
                text = f"{'›' if i == pos else ' '} {key.upper() or '↵'}  {host}  {label}"
                style = purple if remote else green
                if i == pos:
                    style |= curses.A_REVERSE | bold
                line(i-first+2, text.ljust(min(48, w-1)), style)
            if not rows:
                line(2, "  No match. Backspace to edit")
            if rows:
                remote = rows[pos][0] in MODELS
                line(h-2, "  Audio → Ryzen via SSH" if remote else "  Audio stays on laptop",
                     (purple if remote else green) | bold)
            line(h-1, "  Esc clears   ↑↓ move   Enter chooses" if query is not None
                 else "  Esc cancels   Ctrl+C exits", curses.A_DIM)
        screen.refresh()
        k = screen.getch()
        if k == 27:
            # CSI arrows also occur when a terminal ignores application mode.
            screen.timeout(40)
            try:
                nxt = screen.getch()
                if nxt in (ord("["), ord("O")):
                    k = {65: curses.KEY_UP, 66: curses.KEY_DOWN}.get(screen.getch(), -1)
                    if k == -1:
                        continue
                elif nxt != -1:
                    curses.ungetch(nxt)
            finally:
                screen.timeout(-1)
            if k == 27:
                if query is None:
                    raise KeyboardInterrupt
                query, pos = None, 0
                continue
        if k in (3, 4):
            raise KeyboardInterrupt
        if h < 6 or w < 30:
            continue
        if k in (10, 13, curses.KEY_ENTER):
            if rows:
                return rows[pos][0]
        elif k in (curses.KEY_UP, curses.KEY_DOWN, 9) and rows:
            pos = (pos + (-1 if k == curses.KEY_UP else 1)) % len(rows)
        elif k in (8, 127, curses.KEY_BACKSPACE) and query is not None:
            query, pos = query[:-1], 0
        elif k == ord("/"):
            query, pos = "", 0
        elif 32 <= k < 127:
            char = chr(k).lower()
            if query is not None:
                query, pos = (query + char)[:60], 0
            elif char in ("b", "n", *MODELS, *voice_models.KEYS):
                for index, row in enumerate(rows):
                    if row[0] == char:
                        pos = index
                        break


def pick(allow_remote, revision):
    if not (os.isatty(0) and sys.stdin.isatty() and sys.stdout.isatty() and os.getenv("TERM") not in (None, "", "dumb")):
        return None
    try:
        return curses.wrapper(_menu, allow_remote, revision)
    except curses.error:
        return None
