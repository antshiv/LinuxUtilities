#!/usr/bin/python3
"""Create missing Awesome workspaces from an opt-in desktop profile."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import time
import uuid
import sys

import workday_profile as profiles

HOME = Path.home()
SCRIPT = Path(__file__).resolve()
ROOT = SCRIPT.parents[1]
CONFIG = Path(os.getenv("XDG_CONFIG_HOME", HOME / ".config")) / "linuxutilities/workday.json"
STATE = Path(os.getenv("XDG_RUNTIME_DIR", HOME / ".cache")) / "linuxutilities/workday"
BOOT = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
TERMS = {"terminator", "x-terminal-emulator"}


def pane(label, spec):
    def identify(name):
        print(f"\033]0;{name}\007{name}", flush=True)
        token = os.getenv("TERMINATOR_UUID")
        if token:
            (STATE / str(uuid.UUID(token))).write_text(name)

    os.chdir(HOME)
    identify(label)
    if "ssh" in spec:
        host = spec["ssh"]
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", host):
            raise ValueError("Invalid SSH alias")
        for delay in (0, 5, 12):
            time.sleep(delay)
            start = time.monotonic()
            result = subprocess.call(["ssh", "-o", "BatchMode=yes", "-o",
                                      "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=6", host])
            if result != 255 or time.monotonic() - start > 10:
                break
        identify(f"Local shell · {host} disconnected")
    else:
        folder = Path(spec["folder"]).expanduser()
        if folder.is_dir():
            os.chdir(folder)
            if spec.get("copilot"):
                cli = shutil.which("copilot") or HOME / ".local/bin/copilot"
                if os.access(cli, os.X_OK):
                    subprocess.call([cli])
                else:
                    print("Copilot unavailable. Opening a shell here.")
        else:
            identify(f"Local home · missing {folder}")
    os.environ["PWD"] = os.getcwd()
    shell = os.getenv("SHELL") or "/bin/bash"
    os.execl(shell, shell, "-i")


def layout(panes, shape="grid"):
    def leaf(name):
        return {"command": "exec " + shlex.join(["/usr/bin/python3", str(SCRIPT), "--pane=" + name])}

    def column(names):
        return leaf(names[0]) if len(names) == 1 else {"children": list(map(leaf, names))}

    if not panes:
        raise ValueError("Specify a pane")
    if len(panes) == 1:
        return {"layout": {"Desk": [leaf(panes[0])]}}
    if shape in ("columns", "stack"):
        children = list(map(leaf, panes))
    else:
        split = len(panes) // 2
        children = [column(panes[:split]), column(panes[split:])]
    return {"layout": {"vertical": shape in ("rows", "stack"), "Desk": children}}


def awesome(code):
    result = subprocess.check_output(["awesome-client", code], text=True, timeout=4)
    match = re.fullmatch(r'\s*string "([^"]*)"\s*', result)
    if not match:
        raise RuntimeError(result)
    return match[1]


def windows(tag):
    data = awesome("""
        local s=screen.primary or screen[1]
        local target=s.tags[%d]
        if not target then return "missing" end
        local rows={}
        for _,c in ipairs(client.get()) do
            local here=0
            for _,t in ipairs(c:tags()) do if t==target then here=1 end end
            if c.type=="normal" then
                table.insert(rows,table.concat({c.window,here,(c.class or ""):lower(),c.pid or 0},":"))
            end
        end
        return table.concat(rows,",")
    """ % tag)
    if data == "missing":
        raise RuntimeError(f"No Awesome tag {tag}")
    return [row.split(":") for row in data.split(",") if row]


def launch(tag, item, plan, shape="grid"):
    before = windows(tag)
    if isinstance(item, dict):
        classes = TERMS
        names = list(item)
        title = f"Desk {tag} · " + " / ".join(names)
        path = STATE / f"layout-{tag}.json"
        cmd = ["terminator", "-T", title, "-j", str(path)]
        description = ", ".join(names)
    elif item == "firefox":
        classes = {"firefox", "firefox-esr"}
        cmd = ["firefox"]
        description = "Firefox"
    elif item == "utilities":
        classes = {"linux_control_center"}
        cmd = [str(HOME / "Programs/bin/linux_control_center"), str(ROOT)]
        description = "Linux Utilities"
    else:
        raise ValueError(item)
    exists = any(cls in classes and (here == "1" or classes != TERMS)
                 for _, here, cls, _ in before)
    print(tag, description, "· already open" if exists else "· would open" if plan else "· opening", flush=True)
    if plan or exists:
        return
    if classes == TERMS:
        path.write_text(json.dumps(layout(names, shape)))
    proc = subprocess.Popen(cmd, start_new_session=True, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    known = {row[0] for row in before}
    for _ in range(80):
        time.sleep(.2)
        for xid, _, cls, pid in windows(tag):
            if xid in known or cls not in classes:
                continue
            if classes == TERMS:
                guard = 'c.name==' + json.dumps(title, ensure_ascii=False)
            else:
                if int(pid) != proc.pid:
                    continue
                guard = 'c.pid==%d' % proc.pid
            if awesome("""
                for _,c in ipairs(client.get()) do
                    if c.window==%d and %s then
                        c:move_to_tag((screen.primary or screen[1]).tags[%d])
                        return "ok"
                    end
                end
                return "wait"
            """ % (int(xid), guard, tag)) == "ok":
                return
    raise RuntimeError(f"Could not identify the new window on {tag}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--plan", action="store_true")
    modes.add_argument("--login", action="store_true")
    modes.add_argument("--pane", help=argparse.SUPPRESS)
    modes.add_argument("--editor", choices=("load","previous","save"), help=argparse.SUPPRESS)
    parser.add_argument("--expected-version", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.editor:
        try:
            if args.editor == "save":
                print(profiles.editor_save(CONFIG, sys.stdin.read()))
            else:
                print("\n".join(profiles.editor_read(CONFIG, args.editor == "previous")))
        except (ValueError, OSError, KeyError, IndexError, StopIteration, TypeError) as error:
            sys.exit(str(error) or "Invalid layout.")
        return
    if not CONFIG.exists():
        if args.login:
            return
        parser.error(f"Create {CONFIG} first")
    data = CONFIG.read_bytes()
    if args.expected_version and profiles.version(data) != args.expected_version:
        sys.exit("Settings changed elsewhere. Reload before opening windows.")
    profile = profiles.parse(data)
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    if args.pane:
        for item in profile["tags"].values():
            if isinstance(item, dict) and args.pane in item:
                pane(args.pane, item[args.pane])
        raise ValueError(args.pane)
    with (STATE / "lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        marker = STATE / "boot"
        if args.login and (not profile.get("login") or
                           (marker.exists() and marker.read_text() == BOOT)):
            return
        if not args.plan:
            marker.write_text(BOOT)
        failed = False
        for tag, item in profile["tags"].items():
            try:
                launch(int(tag), item, args.plan, profile.get("layouts", {}).get(tag, "grid"))
            except (OSError, RuntimeError, subprocess.SubprocessError) as error:
                print(error)
                failed = True
        return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
