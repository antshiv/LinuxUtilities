import sys
from pathlib import Path
import unittest
from unittest.mock import patch, call

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import audio_devices
import network_panel


class Devices(unittest.TestCase):
    def test_output_switch(self):
        with patch.object(audio_devices,"pactl",side_effect=[
                '[{"name":"speaker","index":1}]',"",
                '[{"index":13,"sink":2},{"index":14,"sink":1}]',""]) as command:
            audio_devices.select("sink","speaker")
            self.assertIn(call("set-default-sink","speaker"),command.call_args_list)
            self.assertEqual(command.call_args_list[-1],call("move-sink-input","13","speaker"))
            self.assertEqual(command.call_count,4)

    def test_no_monitor_sources(self):
        with patch.object(audio_devices,"pactl",return_value='[{"name":"sink.monitor"},{"name":"mic"}]'):
            self.assertEqual(list(audio_devices.routes("source")),[{"name":"mic"}])

    def test_disconnected_device(self):
        with patch.object(audio_devices,"pactl",return_value="[]") as cmd:
            with self.assertRaises(ValueError):
                audio_devices.select("source","old")
            self.assertEqual(cmd.call_count,1)

    def test_wireless(self):
        with patch.object(network_panel,"run",side_effect=[
                "*:76:5510 MHz:540 Mbit/s:WPA3","IP4.ADDRESS[1]:192.0.2.4/24\nIP6.ADDRESS[1]:2001:db8::2/64"]) as cmd:
            details=network_panel.describe("wifi","on","Connected","Desk   ·   wlan0")
            for value in ("76%","WPA3","5510 MHz","2001:db8::2/64","192.0.2.4"):
                self.assertIn(value,details)
            self.assertIn("--rescan",cmd.call_args_list[0].args)
