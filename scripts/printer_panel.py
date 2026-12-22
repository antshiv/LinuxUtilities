"""Local CUPS operations for the GTK printer page. No shell or default destination."""
import configparser
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote

PAPER = {"Letter": "na_letter_8.5x11in", "A4": "iso_a4_210x297mm"}


def usb_media(uri, directory=Path("/var/ipp-usb/dev")):
    """CUPS often returns only the default. Match the USB service before querying the tray."""
    service = unquote(uri.split("://")[-1]).split("._ipp.")[0]
    for path in directory.glob("*.state"):
        try:
            state = configparser.ConfigParser(interpolation=None)
            state.read(path)
            device = state["device"]
            if service != device["dns-sd-override"].strip('"'):
                continue
            port = int(device["http-port"])
            if not 1 <= port <= 65535:
                continue
            output = subprocess.check_output(
                ["ipptool", "-tv", f"ipp://localhost:{port}/ipp/print", "get-printer-attributes.test"],
                text=True, timeout=3, stderr=subprocess.DEVNULL, env=dict(os.environ, LC_ALL="C"))
            match = re.search(r"(?m)^\s*media-ready \([^)]+\) = (.+)$", output)
            if match:
                return match[1].split(",")
        except (KeyError, ValueError, OSError, subprocess.SubprocessError, configparser.Error):
            continue
    return []


def inspect(conn, name, queue):
    attrs = conn.getPrinterAttributes(name)
    media = usb_media(queue.get("device-uri", "")) or attrs.get("media-ready", [])
    if isinstance(media, str):
        media = [media]
    ready = attrs.get("printer-is-accepting-jobs", False) and attrs.get("printer-state") in (3, 4)
    return attrs, media, ready


def report(conn):
    default = conn.getDefault()
    queues = conn.getPrinters()
    for name in sorted(queues, key=lambda n: (n != default, n)):
        if not name.isprintable():
            continue
        attrs, media, ready = inspect(conn, name, queues[name])
        status = {3: "Idle", 4: "Printing", 5: "Stopped"}.get(attrs.get("printer-state"), "Unknown")
        sizes = {v: k for k, v in PAPER.items()}
        sizes["oe_photo-l_3.5x5in"] = "3½ × 5 photo"
        tray = ", ".join(sizes.get(m, m) for m in media) or "unreported • check the printer"
        print(name, f"{status}   ·   Jobs  {attrs.get('queued-job-count', 0)}   ·   Tray  {tray}",
              int(ready), sep="\t")


def submit(conn, name, paper, color, filename):
    queue = conn.getPrinters().get(name)
    if queue is None:
        raise ValueError("Printer disconnected or renamed. Refresh and select it again.")
    attrs, media, ready = inspect(conn, name, queue)
    if not ready:
        raise ValueError("Queue stopped or unavailable. Check the printer and open the queue.")
    if paper not in PAPER or color not in ("Gray", "RGB"):
        raise ValueError("Invalid print options.")
    if media and PAPER[paper] not in media and paper not in media:
        raise ValueError(f"Paper mismatch. Set the printer tray to {paper}, then refresh.")
    supported = attrs.get("media-supported")
    if supported and PAPER[paper] not in supported and paper not in supported:
        raise ValueError(f"This queue does not list {paper} paper.")
    path = Path(filename)
    if not path.is_file():
        raise ValueError("Choose a local PDF.")
    with path.open("rb") as stream:
        if stream.read(5) != b"%PDF-":
            raise ValueError("Please choose a PDF document.")
    job = conn.printFile(name, str(path), "Linux Utilities document", {
        "media": paper, "copies": "1", "sides": "one-sided", "ColorModel": color,
        "print-color-mode": "monochrome" if color == "Gray" else "color", "print-scaling": "fit"})
    print(f"Submitted job {job} to {name}. Open the queue to check progress.")


if __name__ == "__main__":
    try:
        import cups
        connection = cups.Connection()
        if len(sys.argv) == 1:
            report(connection)
        else:
            submit(connection, *sys.argv[1:])
    except ImportError:
        sys.exit("Install python3-cups for printer discovery and printing.")
    except Exception as exc:
        sys.exit(str(exc))
