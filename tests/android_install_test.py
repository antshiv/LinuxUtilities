"""The download QR must work without a local VPN profile or Android SDK."""

import hashlib
from io import BytesIO
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import android_release as release
import network_install_qr as qr


class AndroidInstallTest(unittest.TestCase):
    def test_clean_build_fetches_and_checks_release(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(release, "ROOT", Path(tmp)),
            patch.object(release, "CACHED", Path(tmp) / "cache.apk"),
            patch.object(release, "urlopen") as get,
        ):
            dest = Path(tmp) / "assets/android" / release.APK
            self.assertIsNone(release.bundled())
            get.return_value = BytesIO(b"invalid download")
            with self.assertRaises(ValueError):
                release.package(dest)
            self.assertFalse(dest.exists())
            get.return_value = BytesIO(b"test apk")
            with patch.object(
                release, "SHA256", hashlib.sha256(b"test apk").hexdigest()
            ):
                release.package(dest)
                self.assertEqual(release.bundled(), b"test apk")
            self.assertEqual(get.call_count, 2)
            get.assert_called_with(release.URL, timeout=30)

    def test_prioritize_wifi_and_skip_tunnel_and_public(self):
        with tempfile.TemporaryDirectory() as root:
            rows = []
            for name, addr in [
                ("eth0", "172.20.1.5"),
                ("wlan0", "192.168.50.6"),
                ("asr0", "10.77.0.4"),
                ("eth1", "203.0.113.1"),
            ]:
                if name != "asr0":
                    (Path(root) / name / "device").mkdir(parents=True)
                if name == "wlan0":
                    (Path(root) / name / "wireless").mkdir()
                rows.append(
                    dict(
                        ifname=name,
                        operstate="UP",
                        addr_info=[
                            dict(
                                family="inet", scope="global", local=addr, prefixlen=24
                            )
                        ],
                    )
                )
            self.assertEqual(
                [r[1] for r in qr.interfaces(rows, Path(root))], ["wlan0", "eth0"]
            )
            rows[1]["operstate"] = "DOWN"
            self.assertEqual(qr.interfaces(rows, Path(root))[0][1], "eth0")
