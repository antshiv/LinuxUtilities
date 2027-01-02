import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from scripts import world_clock as clock


class WorldClockTests(unittest.TestCase):
    def test_search(self):
        cities = clock.catalog()
        for city, zone in clock.DEFAULTS:
            self.assertEqual(clock.search(cities, city.lower())[0], (city, zone))
        self.assertIn(
            ("New York", "America/New_York"), clock.search(cities, "new york")
        )
        self.assertEqual(clock.search(cities, "no-such-city"), [])

    def test_new_year(self):
        instant = datetime(2026, 12, 31, 19, tzinfo=UTC)
        for zone, expected, offset in [
            ("Asia/Kolkata", "00:30", "UTC+05:30"),
            ("Australia/Darwin", "04:30", "UTC+09:30"),
            ("Australia/Brisbane", "05:00", "UTC+10:00"),
        ]:
            local, day, utc = clock.details(instant, zone, instant.date())
            self.assertEqual(utc, offset)
            self.assertTrue(day.startswith("Tomorrow"))
            self.assertEqual(clock.clock_text(local, True), expected)
        self.assertEqual(clock.clock_text(instant, False), "7:00 PM")

    def test_dst_and_previous_date(self):
        instant = datetime(2025, 3, 9, 4, tzinfo=UTC)
        _, day, offset = clock.details(instant, "America/Vancouver", instant.date())
        self.assertTrue(day.startswith("Yesterday"))
        self.assertEqual(offset, "UTC-08:00")
        after = instant.replace(hour=10)
        self.assertEqual(
            clock.details(after, "America/Vancouver", instant.date())[2], "UTC-07:00"
        )

    def test_preferences(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "user" / "world-clock.json"
            cities = clock.catalog()
            self.assertEqual(clock.load(path, cities), (clock.DEFAULTS, False, True))
            for selected in [clock.DEFAULTS[::-1], []]:
                clock.save(path, selected, True)
                self.assertEqual(clock.load(path, cities), (selected, True, True))
            path.write_text('{"cities":[["Invalid","Bad/Zone"]],"use_24h":false}')
            with self.assertRaises(ValueError):
                clock.load(path, cities)

    def test_four_light_phases_and_seasons(self):
        for hour, expected in [(0, "Night"), (6, "Dawn"), (12, "Day"), (18, "Dusk")]:
            instant = datetime(2026, 3, 20, hour, tzinfo=UTC)
            self.assertEqual(clock.phase(*clock.sunlight(instant, (0, 0))), expected)
        for month, expected in [(6, "Day"), (12, "Night")]:
            instant = datetime(2026, month, 21, 12, tzinfo=UTC)
            self.assertEqual(clock.phase(*clock.sunlight(instant, (80, 0))), expected)
        self.assertEqual(clock.phase(*clock.sunlight(instant, None)), "Day")

    def test_shared_zone_different_light(self):
        instant = datetime(2026, 1, 1, 1, 10, tzinfo=UTC)
        west = clock.sunlight(instant, clock.LOCATIONS["Mumbai"])
        east = clock.sunlight(instant, (22.53, 88.37))
        self.assertLess(west[0], east[0] - 9)

    def test_analog_hands_follow_local_time(self):
        import math

        instant = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
        self.assertEqual(clock.hand_angles(instant), (0, 0, 0))
        hour, minute, second = clock.hand_angles(
            instant.replace(hour=15, minute=15, second=30)
        )
        self.assertAlmostEqual(math.degrees(hour), 97.75)
        self.assertAlmostEqual(math.degrees(minute), 93)
        self.assertAlmostEqual(math.degrees(second), 180)

    def test_wall_clock_view_persists_and_reads_older_settings(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "clock.json"
            path.write_text('{"cities":[["Mumbai","Asia/Kolkata"]],"use_24h":true}')
            cities = clock.catalog()
            chosen, format24, analog = clock.load(path, cities)
            self.assertTrue(analog)
            self.assertTrue(format24)
            clock.save(path, chosen, format24, False)
            self.assertEqual(
                clock.load(path, cities), ([("Mumbai", "Asia/Kolkata")], True, False)
            )


class PlannerTests(unittest.TestCase):
    def test_subsolar_point_matches_sunlight(self):
        import math

        for month in (3, 6, 9, 12):
            time = datetime(2027, month, 20, 13, 25, tzinfo=UTC)
            dec, lon = clock.solar_position(time)
            self.assertAlmostEqual(
                clock.sunlight(time, (math.degrees(dec), lon))[0], 90, places=4
            )

    def test_shared_weekday_window(self):
        from scripts.clock_atlas import common_slot

        t = datetime(2027, 1, 4, 8, 53, tzinfo=UTC)
        cities = [("London", "Europe/London"), ("Paris", "Europe/Paris")]
        self.assertEqual(common_slot(t, cities), t.replace(hour=9, minute=0))
        self.assertIsNone(common_slot(t.replace(day=2), cities))
        self.assertIsNone(common_slot(t, clock.DEFAULTS))
        self.assertIsNone(common_slot(t, []))

    def test_half_hour_zone(self):
        from scripts.clock_atlas import bands
        from zoneinfo import ZoneInfo

        t = datetime(2027, 1, 4, 3, 11, tzinfo=UTC)
        spans = list(bands(t, ZoneInfo("Asia/Kolkata")))
        self.assertIn((19, 499, "Work"), spans)
        self.assertEqual(sum(end - start for start, end, _ in spans), 1440)

    def test_solar_crossings(self):
        t = datetime(2027, 6, 20, tzinfo=UTC)
        events = clock.solar_events(
            t.date(), "America/Vancouver", clock.LOCATIONS["Vancouver"]
        )
        self.assertEqual([icon for icon, _ in events], ["↑", "↓"])
        for _, stamp in events:
            self.assertEqual(stamp.date(), t.date())
            self.assertAlmostEqual(
                clock.sunlight(stamp, clock.LOCATIONS["Vancouver"])[0],
                -0.833,
                delta=0.2,
            )
        self.assertFalse(clock.solar_events(t.date(), "UTC", (85, 0)))
