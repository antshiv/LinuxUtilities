import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import network_panel as panel


class Connections(unittest.TestCase):
    def test_wifi_and_ethernet(self):
        devices = "wifi:connected:wlan0:Studio:5G\nethernet:disconnected:eth0:"
        with patch.object(panel, "run", side_effect=["enabled", devices, devices]):
            self.assertEqual(panel.state("wifi"), ("on", "Connected", "Studio:5G   ·   wlan0"))
            self.assertEqual(panel.state("ethernet")[1], "Disconnected")

    def test_connected_devices(self):
        with patch.object(panel, "run", side_effect=["Powered: yes", "Device A Headset\nDevice B Keyboard"]):
            self.assertEqual(panel.state("bluetooth"), ("on", "On  ·  2 connected", "Headset\nKeyboard"))

    def test_invalid_actions(self):
        with patch.object(panel, "run") as command:
            for kind, action in [("ethernet","off"), ("wifi","toggle"), ("other","on")]:
                with self.assertRaises(ValueError):
                    panel.main(kind, action)
            command.assert_not_called()

    def test_failed_change(self):
        with patch.object(panel, "run", side_effect=["", "disabled"]):
            with self.assertRaisesRegex(ValueError, "not confirmed"):
                panel.main("wifi", "on")


if __name__ == "__main__":
    unittest.main()
