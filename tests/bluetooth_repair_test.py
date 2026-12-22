import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import bluetooth_repair as bt

PAIR="Device 11:22:33:44:55:66 Headset"
INFO="UUID: Audio Sink"

class Repair(unittest.TestCase):
    def test_stale_device(self):
        with patch.object(bt,"run",side_effect=[PAIR,INFO,ValueError("UnknownObject"),"","","Connected: yes"]) as run:
            self.assertIn("is connected",bt.reconnect())
            self.assertEqual(run.call_args_list[3].args[-2:],("scan","on"))

    def test_already_connected(self):
        with patch.object(bt,"run",side_effect=[PAIR,INFO+"\nConnected: yes"]) as run:
            self.assertIn("is connected",bt.recover("reconnect"))
            self.assertEqual(run.call_count,2)

    def test_ambiguous(self):
        with patch.object(bt,"run",side_effect=[PAIR+"\n"+PAIR.replace("11:","77:"),INFO,INFO]):
            with self.assertRaisesRegex(ValueError,"Choose"):
                bt.reconnect()

    def test_no_unpaired_connection(self):
        with patch.object(bt,"run",return_value=""):
            with self.assertRaisesRegex(ValueError,"No paired"):
                bt.reconnect()

    def test_reject_other_commands(self):
        with patch.object(bt,"run") as run:
            with self.assertRaises(ValueError):
                bt.recover("forget")
            run.assert_not_called()
