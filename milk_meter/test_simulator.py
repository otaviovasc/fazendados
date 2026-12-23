import unittest

from .commissioning import STATIONS
from .demo import DEMO_OFFSETS, demo_waveform


class DemoSimulatorTest(unittest.TestCase):
    def test_three_stations_start_at_different_times(self):
        states = [demo_waveform(station, 1.0) for station in STATIONS]
        self.assertGreater(states[0]["level"], 0.15)
        self.assertEqual(states[1]["level"], 0.01)
        self.assertEqual(states[2]["level"], 0.01)
        self.assertEqual(DEMO_OFFSETS, (0.0, 1.7, 3.4))

    def test_cycle_has_rise_plateau_and_drain(self):
        self.assertEqual(demo_waveform("T1", 0.2)["level"], 0.01)
        self.assertGreater(demo_waveform("T1", 2.0)["level"], 0.7)
        self.assertGreater(demo_waveform("T1", 5.0)["reading"]["value"], 10)
        self.assertLess(demo_waveform("T1", 6.3)["level"], 0.3)
        self.assertIsNone(demo_waveform("T1", 7.0)["reading"])

    def test_quality_events_are_explicit_and_deterministic(self):
        foam = demo_waveform("T2", 1.7 + 9.2 + 3.4)
        camera = demo_waveform("T3", 3.4 + 10.4 * 2 + 3.0)
        self.assertTrue(foam["foam"])
        self.assertEqual(foam["reason"], "espuma_alta")
        self.assertTrue(camera["camera_failure"])
        self.assertEqual(camera["reason"], "camera_indisponivel")
        self.assertIsNone(camera["level"])

    def test_known_and_anonymous_cycles_are_both_represented(self):
        known = demo_waveform("T1", 2.0)
        anonymous = demo_waveform("T1", 10.0)
        self.assertEqual(known["animal_id"], "a-demo-01")
        self.assertIsNone(anonymous["animal_id"])

    def test_invalid_station_is_rejected(self):
        with self.assertRaises(ValueError):
            demo_waveform("T4", 1.0)


if __name__ == "__main__":
    unittest.main()
