"""Codec selection and the XM5 connection-priority dialect.

PipeWire chooses the codec; the headphones only report it. Connection
priority is one setting with two wire dialects: subtype 0x02 on the
WH-1000XM6 and subtype 0x00 on the WH-1000XM5. Both are covered here
without a radio or a running PipeWire.
"""

import unittest
from unittest import mock

import support

sonyhp = support.sonyhp

ADDRESS = "AA:BB:CC:DD:EE:FF"


def pipewire_card(**profiles):
    return {
        "name": "bluez_card.AA_BB_CC_DD_EE_FF",
        "active_profile": "a2dp-sink",
        "properties": {"api.bluez5.address": ADDRESS},
        "profiles": {
            "a2dp-sink-sbc": {
                "description": "High Fidelity Playback (A2DP Sink, codec SBC)",
                "available": True,
            },
            "a2dp-sink-sbc_xq": {
                "description": "High Fidelity Playback (A2DP Sink, codec SBC-XQ)",
                "available": True,
            },
            "a2dp-sink": {
                "description": "High Fidelity Playback (A2DP Sink, codec LDAC)",
                "available": True,
            },
            "headset-head-unit": {
                "description": "Headset Head Unit (HSP/HFP, codec MSBC)",
                "available": True,
            },
            **profiles,
        },
    }


class TestPipeWireCodecs(unittest.TestCase):
    def test_codecs_come_from_playback_profiles_best_first(self):
        card = pipewire_card()
        with mock.patch.object(sonyhp, "bluez_card", return_value=card):
            self.assertEqual(
                sonyhp.audio_codecs(ADDRESS),
                {"codecs": ["LDAC", "SBC-XQ", "SBC"], "a2dp_codec": "LDAC"},
            )

    def test_an_unavailable_profile_and_the_headset_profile_are_skipped(self):
        card = pipewire_card(**{
            "a2dp-sink-aac": {"description": "(A2DP Sink, codec AAC)", "available": False},
        })
        with mock.patch.object(sonyhp, "bluez_card", return_value=card):
            codecs = sonyhp.audio_codecs(ADDRESS)["codecs"]
        self.assertNotIn("AAC", codecs)
        self.assertNotIn("MSBC", codecs)

    def test_anything_unreadable_means_no_codecs(self):
        with mock.patch.object(sonyhp, "bluez_card", return_value=None):
            self.assertEqual(sonyhp.audio_codecs(ADDRESS), {"codecs": [], "a2dp_codec": None})

    def test_switching_picks_the_profile_by_codec_name(self):
        card = pipewire_card()
        calls = []

        def fake_pactl(*args, **kwargs):
            calls.append(args)
            if args[:2] == ("set-card-profile", card["name"]):
                card["active_profile"] = args[2]
            return "{}"

        with mock.patch.object(sonyhp, "bluez_card", return_value=card), \
                mock.patch.object(sonyhp, "pactl", side_effect=fake_pactl):
            sonyhp.switch_codec(ADDRESS, "SBC-XQ", sleep=lambda _seconds: None)
            self.assertEqual(card["active_profile"], "a2dp-sink-sbc_xq")
        self.assertIn(("set-card-profile", card["name"], "a2dp-sink-sbc_xq"), calls)

    def test_a_codec_not_on_offer_is_refused_without_asking_pipewire(self):
        with mock.patch.object(sonyhp, "bluez_card", return_value=pipewire_card()), \
                mock.patch.object(sonyhp, "pactl") as pactl:
            with self.assertRaises(ValueError):
                sonyhp.switch_codec(ADDRESS, "aptX")
        pactl.assert_not_called()


class TestPrioritySettle(unittest.TestCase):
    def run_settle(self, codec_reads, codecs_before=("LDAC", "SBC-XQ", "SBC")):
        link = sonyhp.DemoLinkV2()
        link.answers_immediately = False
        reads = list(codec_reads)
        reconnect = mock.Mock()

        def read():
            link.state["codecs"] = list(reads.pop(0) if len(reads) > 1 else reads[0])

        link.read_audio_codecs = read
        link._codec_requests = lambda: []
        link.request = lambda *args, **kwargs: None
        link.pump = lambda *args, **kwargs: None
        clock = {"now": 0.0}

        def monotonic():
            clock["now"] += 0.5
            return clock["now"]

        with mock.patch.object(sonyhp, "reconnect_audio", reconnect), \
                mock.patch.object(sonyhp.time, "monotonic", monotonic):
            sonyhp.settle_priority(link, list(codecs_before))
        return reconnect, link.state["codecs"]

    def test_a_list_that_changes_on_its_own_is_not_reconnected(self):
        reconnect, codecs = self.run_settle([[], [], ["SBC"], ["SBC"]])
        self.assertEqual(codecs, ["SBC"])
        reconnect.assert_not_called()

    def test_a_list_that_never_moves_is_reconnected(self):
        stale = ["LDAC", "SBC-XQ", "SBC"]
        reconnect, codecs = self.run_settle([stale] * 20, codecs_before=list(stale))
        self.assertEqual(codecs, stale)
        reconnect.assert_called()

    def test_no_audio_to_begin_with_is_left_alone(self):
        reconnect, codecs = self.run_settle([[]], codecs_before=())
        self.assertEqual(codecs, [])
        reconnect.assert_not_called()


class TestXm5Dialect(unittest.TestCase):
    def test_priority_on_subtype_zero_is_the_xm5_command(self):
        _, payload = sonyhp.v2_connection_quality_request(
            "connection", sonyhp.V2_AUDIO_SUB_CONNECTION_MODE)
        self.assertEqual(list(payload), [0xE8, 0x00, 0x01])
        state = sonyhp.initial_state()
        state["features"] = ["connection-quality"]
        state["connection_quality_subtype"] = 0x00
        requests = sonyhp.setting_requests_v2(state, "priority", "connection")
        self.assertEqual(list(requests[0][1]), [0xE8, 0x00, 0x01])

    def test_the_xm6_command_stays_on_subtype_two(self):
        _, payload = sonyhp.v2_connection_quality_request("stable")
        self.assertEqual(list(payload), [0xE8, 0x02, 0x01])

    def test_a_subtype_zero_reply_is_connection_priority(self):
        state = sonyhp.initial_state()
        sonyhp.apply_payload_v2(state, sonyhp.MSG_COMMAND_1, bytes([0xE7, 0x00, 0x01]))
        self.assertEqual(state["connection_quality"], "stable")
        self.assertEqual(state["connection_quality_subtype"], 0x00)

    def test_the_xm5_equalizer_uses_the_classic_presets(self):
        _, payload = sonyhp.v2_eq_preset_request("vocal", 0x00)
        self.assertEqual(list(payload), [0x58, 0x00, 0x14, 0x00])
        _, bands = sonyhp.v2_eq_bands_request([2, 0, 1, 0, -1, 3], 0x00)
        self.assertEqual(list(bands)[:4], [0x58, 0x00, 0xA0, 0x06])
        state = sonyhp.initial_state()
        sonyhp.apply_payload_v2(
            state, sonyhp.MSG_COMMAND_1, bytes([0x57, 0x00, 0x14, 0x06, 12, 10, 11, 10, 9, 13]))
        self.assertEqual(state["eq_preset"], "vocal")
        self.assertEqual(state["eq_bass"], 2)
        self.assertEqual(state["eq_bands"], [0, 1, 0, -1, 3])
        self.assertEqual(state["eq_subtype"], 0)

    def test_xm5_demo_round_trips_priority_codec_and_touch(self):
        link = sonyhp.DemoLinkXM5()
        link.refresh()
        self.assertEqual(link.state["name"], "WH-1000XM5 (demo)")
        self.assertIn("touch-sensor", link.state["features"])
        self.assertEqual(link.state["touch_slot"], 0xD1)
        self.assertIs(link.state["touch_sensor"], True)
        self.assertEqual(link.state["connection_quality"], "sound-quality")
        self.assertEqual(link.state["connection_quality_subtype"], 0x00)
        self.assertEqual(link.state["eq_subtype"], 0)
        self.assertIn("LDAC", link.state["codecs"])
        self.assertNotIn("listening-mode", link.state["features"])

        sonyhp.apply_setting(link, "priority", "connection")
        self.assertEqual(link.state["connection_quality"], "stable")
        self.assertNotIn("LDAC", link.state["codecs"])

        sonyhp.apply_setting(link, "codec", "SBC")
        self.assertEqual(link.state["a2dp_codec"], "SBC")
        self.assertEqual(link.state["codec"], "SBC")

        sonyhp.apply_setting(link, "eq", "vocal")
        self.assertEqual(link.state["eq_preset"], "vocal")

        sonyhp.apply_setting(link, "touch-sensor", "off")
        self.assertIs(link.state["touch_sensor"], False)
        sonyhp.apply_setting(link, "touch-sensor", "on")
        self.assertIs(link.state["touch_sensor"], True)

    def test_xm5_demo_can_power_off_and_the_xm6_demo_cannot(self):
        with mock.patch.dict(__import__("os").environ, {"SONY_HEADPHONES_DEMO": "xm5"}):
            response = sonyhp.direct({"cmd": "power-off"}, None)
        self.assertTrue(response["ok"], response.get("error"))
        with mock.patch.dict(__import__("os").environ, {"SONY_HEADPHONES_DEMO": "v2"}):
            refused = sonyhp.direct({"cmd": "power-off"}, None)
        self.assertFalse(refused["ok"])
        self.assertIn("not supported", refused["error"])

    def test_demo_mode_names_the_xm5_stand_in(self):
        with mock.patch.dict(__import__("os").environ, {"SONY_HEADPHONES_DEMO": "xm5"}):
            self.assertEqual(sonyhp.demo_mode(), "xm5")
            self.assertIsInstance(sonyhp.demo_link(), sonyhp.DemoLinkXM5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
