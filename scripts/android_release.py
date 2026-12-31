"""Pinned release shared by the desktop packager and Android installer."""

import hashlib
from pathlib import Path
import sys
from urllib.request import urlopen

VERSION = "1.2"
APK = "AntshivNetwork.apk"
URL = f"https://github.com/antshiv/LinuxUtilities/releases/download/android-v{VERSION}/{APK}"
SHA256 = "cf0fbc1d9dfdbfcd6f9ea05cccfb336fe677d9fb8f534c52443282003aeebf5b"
ROOT = Path(__file__).resolve().parents[1]
CACHED = ROOT / "build/android/releases" / VERSION / APK


def verified(data):
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("Android package checksum mismatch. Check the signed release.")
    return data


def bundled():
    for path in (ROOT / "assets/android" / APK, CACHED, ROOT / "build/android" / APK):
        if path.is_file():
            return verified(path.read_bytes())
    return None


def package(destination):
    data = bundled()
    if data is None:
        with urlopen(URL, timeout=30) as response:
            data = verified(response.read(10 * 1024 * 1024))
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(data)
    destination.chmod(0o644)


if __name__ == "__main__":
    package(CACHED if sys.argv[1] == "--cache" else Path(sys.argv[1]))
