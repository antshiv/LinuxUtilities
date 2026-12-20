import sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import voice_route as route


class AdapterTest(TestCase):
    config = dict(
        source="jack",
        port="mic",
        sink="builtin",
        speaker="speaker",
        headset="bluez_output.TEST",
    )
    sources = [dict(name="jack", ports=[dict(name="mic", availability="available")])]
    speaker = dict(name="builtin", active_port="headphones")

    @patch.object(route, "pactl")
    def test_bluetooth_keeps_mic(self, cmd):
        route.route(
            self.config, self.sources, [self.speaker, dict(name="bluez_output.TEST.1")]
        )
        cmd.assert_any_call("set-default-sink", "bluez_output.TEST.1")
        cmd.assert_any_call("set-default-source", "jack")
        self.assertFalse(any(c.args[0] == "set-sink-port" for c in cmd.call_args_list))

    @patch.object(route, "pactl")
    def test_fallback_and_unplug(self, cmd):
        route.route(self.config, self.sources, [self.speaker])
        cmd.assert_any_call("set-sink-port", "builtin", "speaker")
        cmd.assert_any_call("set-default-sink", "builtin")
        cmd.reset_mock()
        self.assertFalse(
            route.route(
                self.config,
                [
                    dict(
                        name="jack",
                        ports=[dict(name="mic", availability="not available")],
                    )
                ],
                [self.speaker],
            )
        )
        cmd.assert_not_called()

    @patch.object(route, "pactl")
    def test_no_feedback_loop(self, cmd):
        cmd.side_effect = ["builtin", "jack"]
        route.route(
            self.config, self.sources, [dict(name="builtin", active_port="speaker")]
        )
        self.assertEqual(
            [c.args for c in cmd.call_args_list],
            [("get-default-sink",), ("get-default-source",)],
        )
