from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import voice_desktop as d

ROWS = [("w1","p1","Window 1","Shell 1: first"), ("w1","p2","Window 1","Shell 2: second"),
        ("w2","p3","Window 2","Shell 1: third")]


class DesktopTest(unittest.TestCase):
    def setUp(self):
        self.cues = self.enterContext(patch.object(d, "navigation_cue"))
        self.enterContext(patch.object(d, "start_cue_preparation"))

    def test_window_navigation_uses_actual_active_window(self):
        with patch.object(d, "_x11_windows",return_value=["0x10","0x20"]), \
             patch.object(d.subprocess,"check_output",return_value="32"), \
             patch.object(d,"_focus_window") as focus, patch.object(d,"active_origin",return_value="p1"):
            self.assertEqual(d.navigate_window(1),"p1")
            focus.assert_called_once_with("0x10")

    def test_android_qr(self):
        self.assertEqual(d.parse_command("Install on Android."),("android_qr",()))
        self.assertIsNone(d.parse_command("install on Android and open terminal"))
        with patch.object(d,"hear",side_effect=["Install on Android","stop listening"]), patch.object(d,"say"), patch.object(d.subprocess,"Popen") as launch:
            d.hands_free()
            launch.assert_called_once_with(["/usr/bin/python3", str(Path(d.__file__).with_name("network_install_qr.py"))])

    def test_command_slots_and_extra_text(self):
        self.assertEqual(d.parse_command("Go to window two, shell three."),("window",(2,3)))
        self.assertEqual(d.parse_command("SSH to P three."),("ssh",()))
        self.assertEqual(d.parse_command("open three tabs"),("tabs",(3,)))
        self.assertIsNone(d.parse_command("open thirty tabs"))
        self.assertIsNone(d.parse_command("window one and then run a program"))
        self.assertIsNone(d.parse_command("SSH to P nine"))

    def test_stick_ignores_held_init_then_accepts_fresh_move(self):
        from io import BytesIO
        device = Mock()
        device.open.return_value = BytesIO(b"".join(d.JS_EVENT.pack(0,val,kind,1)
            for val,kind in [(32767,130),(32000,2),(0,2),(-32767,2)]))
        self.assertEqual(d.stick_event(device,{}, {0:"shell",1:"window"}),("window",-1))

    def test_only_confirmed_focus_is_applied(self):
        with patch.object(d,"rows_now",return_value=ROWS), patch.object(d,"describe",return_value="test pane"), \
             patch.object(d,"hear",side_effect=["window two","cancel","window one shell two","confirm","stop listening"]), \
             patch.object(d,"say"), patch.object(d,"focus_target") as focus:
            d.hands_free()
            focus.assert_called_once_with(ROWS[1])

    def test_tab_split_and_buttons_follow_physical_focus(self):
        self.enterContext(patch.object(d.subprocess, "run", side_effect=FileNotFoundError("wpctl")))
        actions = [("tab",1), ("shell",-1), "select", "summary", "talk", "exit"]
        with patch.object(d,"controller_layout",return_value=("Logitech",{},12,"test")), \
             patch.object(d,"button_map",return_value=[1,2,3,4]), patch.object(d,"describe",side_effect=d.label), \
             patch.object(d,"stick_event",side_effect=actions), patch.object(d,"active_terminator",return_value=(1,"p1")), \
             patch.object(d,"navigate_visible",side_effect=["p2","p3"]) as navigate, \
             patch.object(d,"focused_row",side_effect=[ROWS[0],ROWS[1],ROWS[2],ROWS[2],ROWS[1],ROWS[0]]), \
             patch.object(d,"request_summary") as summary, patch.object(d,"dictate") as dictate:
            device = Mock()
            d.joystick(device)
            self.assertEqual([c.args for c in navigate.call_args_list],[("tab",1),("shell",-1)])
            self.cues.assert_any_call("Next tab. Window 1, Shell 2")
            summary.assert_called_once_with(ROWS[1])
            dictate.assert_called_once_with(device,1,3,ROWS[0])

    def test_navigation_audio_is_local_even_on_cache_miss(self):
        import tempfile
        import wave
        import controller_cue as cue
        with tempfile.TemporaryDirectory() as tmp, patch.dict(d.os.environ, XDG_CACHE_HOME=tmp), \
             patch.object(cue, "make_reader", side_effect=AssertionError("Unexpected network synthesis")):
            text = "Next tab. Window 12, Shell 3. Codex."
            self.assertIsNone(cue.navigation_audio(text, Path(tmp)))
            for word in ["Next tab", "Window", "One", "Two", "Shell", "Three", "Codex"]:
                path = cue.cached_path(word + ".")
                path.parent.mkdir(parents=True, exist_ok=True)
                with wave.open(str(path), "wb") as wav:
                    wav.setparams((1, 2, 24000, 0, "NONE", ""))
                    wav.writeframes(b"\xfc\x01" * 100)
            with wave.open(str(cue.navigation_audio(text, Path(tmp)))) as wav:
                self.assertEqual(wav.getnframes(), 700)

    def test_outside_terminator_does_not_send_shortcuts(self):
        with patch.object(d,"active_terminator",side_effect=d.DeliveryError("Focus a Terminator pane first.")), \
             patch.object(d.subprocess,"run") as key:
            with self.assertRaises(d.DeliveryError):
                d.navigate_visible("tab",1)
            key.assert_not_called()

    def test_right_stick_sends_workspace_keys_only(self):
        with patch.object(d,"controller_layout",return_value=("Logitech",{2:"workspace"},12,"test")), \
             patch.object(d,"button_map",return_value=[1,2,3,4]), patch.object(d,"log_voice_error"), \
             patch.object(d,"focused_row",side_effect=d.DeliveryError("Focus a Terminator pane first.")), \
             patch.object(d.subprocess,"run") as run, \
             patch.object(d,"stick_event",side_effect=[("workspace",1),("workspace",-1),"summary","exit"]), \
             patch.object(d,"request_summary") as summary:
            run.return_value.stdout = ""
            d.joystick(Mock())
            self.assertEqual([c.args[0] for c in run.call_args_list[1:]],
                             [["xdotool","key","Super_L+Right"],["xdotool","key","Super_L+Left"]])
            summary.assert_not_called()

    def test_printers_without_terminal(self):
        with patch.object(d,"hear",side_effect=["open printers","cancel","open printers","confirm","stop listening"]), \
             patch.object(d,"say"), patch.object(d,"rows_now") as rows, patch.object(d.subprocess,"Popen") as launch:
            d.hands_free()
            rows.assert_not_called()
            launch.assert_called_once()
            self.assertEqual(launch.call_args.args[0][-2:], ["--panel","printers"])
            self.assertIsNone(d.parse_command("open printers and print"))

    def test_addressed_summary(self):
        with patch.object(d,"rows_now",return_value=ROWS), patch.object(d,"describe",return_value="agent"), \
             patch.object(d,"hear",side_effect=["window two panel one summary","confirm","stop listening"]), \
             patch.object(d,"say"), patch.object(d,"request_summary") as summary:
            d.hands_free()
            summary.assert_called_once_with(ROWS[2])

    def test_replaced_pane_during_confirmation(self):
        replaced = ROWS[:2] + [("w2","replacement","Window 2","Shell 1: third")]
        with patch.object(d,"rows_now",side_effect=[ROWS, replaced]), patch.object(d,"describe",return_value="agent"), \
             patch.object(d,"hear",side_effect=["window two pane one summary","confirm","stop listening"]), \
             patch.object(d,"say"), patch.object(d,"request_summary") as summary:
            d.hands_free()
            summary.assert_not_called()
