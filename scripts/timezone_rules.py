"""Compare system civil time with a bundled public-domain IANA snapshot."""
import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
import tempfile
from zoneinfo import ZoneInfo

SYSTEM = Path("/usr/share/zoneinfo")
REFERENCE = Path(__file__).with_name("timezones") / "tzdata.zi"


def local_key():
    try:
        return Path("/etc/localtime").resolve(strict=True).relative_to(SYSTEM).as_posix()
    except (OSError, ValueError):
        # Some systems copy the file instead of linking it.
        result = subprocess.run(["timedatectl", "show", "-p", "Timezone", "--value"],
                                capture_output=True, text=True, timeout=5, check=True)
        return result.stdout.strip()


def version(source):
    with source.open() as f:
        match = re.fullmatch(r"# version (\d{4}[a-z]+)", f.readline().strip())
    if not match:
        raise ValueError(f"Unknown rule version in {source}")
    return match[1]


def read_zone(root, key):
    if not key or key.startswith("/") or any(part in ("", ".", "..") for part in key.split("/")):
        raise ValueError("Use an IANA name such as America/Vancouver.")
    path = (root / key).resolve(strict=True)
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("Invalid time zone")
    with path.open("rb") as data:
        return ZoneInfo.from_file(data, key)


def reference_zone(key):
    # Only compile the shipped snapshot. Never download or install zone files here.
    with tempfile.TemporaryDirectory() as folder:
        subprocess.run(["/usr/sbin/zic", "-d", folder, str(REFERENCE)],
                       check=True, timeout=15, capture_output=True)
        return read_zone(Path(folder).resolve(), key)


def first_difference(installed, reference, now):
    # Sample UTC instants, including repeated and missing local hours.
    for hour in range(366 * 24 + 1):
        instant = now + timedelta(hours=hour)
        if instant.astimezone(installed).utcoffset() != instant.astimezone(reference).utcoffset():
            return instant
    return None


def display(instant, zone):
    local = instant.astimezone(zone)
    offset = local.strftime("%z")
    return f"{local:%H:%M} UTC{offset[:3]}:{offset[3:]}"


def check(key=None):
    local = key is None
    key = key or local_key()
    current = version(SYSTEM / "tzdata.zi")
    baseline = version(REFERENCE)
    installed = read_zone(SYSTEM, key)
    if local:
        with open("/etc/localtime", "rb") as data:
            installed = ZoneInfo.from_file(data, key)
    now = datetime.now(timezone.utc)
    print(f"{key}   ·   {display(now, installed)}")
    print(f"Installed {current}   ·   Reference {baseline}")
    # A newer distribution release takes precedence over our snapshot.
    expected = reference_zone(key) if current < baseline else read_zone(SYSTEM, key)
    diff = first_difference(installed, expected, now)
    if diff:
        print(f"Clock rules differ on {diff:%Y-%m-%d %H:%M} UTC.\n"
              f"System {display(diff, installed)}\nExpected {display(diff, expected)}")
        if current >= baseline:
            print("Check the system time zone selection and /etc/localtime.")
        return 1
    if current < baseline:
        print("Older data. Offsets match for the next 366 days.")
    else:
        print("System data meets or exceeds the bundled reference.")
    return 0


# Refresh existing GLib clocks and libc's cached local zone without restarting Awesome.
REFRESH = """
local g = require('lgi').GLib
local old = g.getenv('TZ')
g.setenv('TZ','UTC0',true)
os.time({year=2000,month=1,day=1})
if old then g.setenv('TZ',old,true) else g.unsetenv('TZ') end
os.time({year=2000,month=1,day=1})
for s in screen do
    local w = s.myclock
    if w and w._local_clock and w._vancouver_clock and w._mumbai_clock then
        for _, item in ipairs({{w._local_clock,'/etc/localtime'},
            {w._vancouver_clock,'/usr/share/zoneinfo/America/Vancouver'},
            {w._mumbai_clock,'/usr/share/zoneinfo/Asia/Kolkata'}}) do
            item[1]:set_timezone('UTC')
            item[1]:set_timezone(item[2])
        end
    end
end
return 'clocks refreshed'
"""


def update():
    if not sys.stdin.isatty():
        raise ValueError("Run the update in an interactive terminal.")
    print("Refresh APT indexes and request only the tzdata upgrade and required dependencies.")
    print("Your selected region and system clock will stay unchanged.")
    if input("Continue? [y/N] ").strip().lower() not in ("y", "yes"):
        print("Cancelled.")
        return 2
    before = version(SYSTEM / "tzdata.zi")
    apt = ["/usr/bin/sudo", "/usr/bin/apt-get"]
    subprocess.run(apt + ["update"], check=True)
    subprocess.run(apt + ["--no-remove", "install", "--only-upgrade", "tzdata"], check=True)
    if version(SYSTEM / "tzdata.zi") != before and os.environ.get("DISPLAY") and shutil.which("awesome-client"):
        try:
            result = subprocess.run(["awesome-client", REFRESH], capture_output=True,
                                    text=True, timeout=5, check=True)
            if "clocks refreshed" not in result.stdout:
                print("Reload Awesome if the panel clock is stale.")
        except (OSError, subprocess.SubprocessError):
            print("Reload Awesome if the panel clock is stale.")
    result = check()
    if result == 1:
        print("The installed rules still differ. Check your distribution's tzdata updates.")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "update"], default="check", nargs="?")
    parser.add_argument("--zone", help="Check another IANA region without switching to it")
    parser.add_argument("--hold", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.zone is not None and args.action != "check":
        parser.error("--zone is only for checks")
    try:
        return update() if args.action == "update" else check(args.zone)
    except (ValueError, OSError, subprocess.SubprocessError, EOFError) as exc:
        print(f"Time zone operation failed. {exc}", file=sys.stderr)
        return 2
    finally:
        if args.hold and sys.stdin.isatty():
            try:
                input("Press Enter to close.")
            except EOFError:
                pass


if __name__ == "__main__":
    sys.exit(main())
