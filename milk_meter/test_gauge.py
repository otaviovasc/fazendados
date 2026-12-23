import json
import tempfile
import unittest
from pathlib import Path

from .gauge import Calibration, GaugeError, find_liquid_boundary


class GaugeTest(unittest.TestCase):
    def setUp(self):
        self.calibration = Calibration.from_dict({
            "provisional": True, "version": "bancada-t1-1", "unit": "kg",
            "roi": [10, 10, 80, 180], "anchors": [[10, 42], [100, 30], [190, 18]],
        })

    def test_piecewise_scale_preserves_kg_without_conversion(self):
        self.assertEqual(self.calibration.value_at(10), 42)
        self.assertEqual(self.calibration.value_at(100), 30)
        self.assertEqual(self.calibration.value_at(190), 18)
        self.assertEqual(self.calibration.value_at(55), 36)
        self.assertIsNone(self.calibration.value_at(5))
        self.assertEqual(self.calibration.status, "provisoria")

    def test_rejects_unvalidated_or_non_monotonic_config(self):
        with self.assertRaises(GaugeError):
            Calibration.from_dict({"validated": False})
        with self.assertRaises(GaugeError):
            Calibration.from_dict({"validated": True, "unit": "L", "roi": [0, 0, 20, 20], "anchors": [[0, 1], [2, 0]]})

    def test_ambiguous_foam_is_a_gap(self):
        pixels = bytearray([180] * (100 * 200))
        # Two transitions near one another represent foam, not a chosen level.
        for row in range(98, 101):
            pixels[row * 100:row * 100 + 80] = bytes([30]) * 80
        for row in range(108, 111):
            pixels[row * 100:row * 100 + 80] = bytes([245]) * 80
        result = find_liquid_boundary(bytes(pixels), 100, 200, self.calibration)
        self.assertEqual(result["status"], "lacuna")
        self.assertEqual(result["reason"], "espuma_ou_borda_ambigua")

    def test_clean_boundary_is_provisional(self):
        pixels = bytearray([190] * (100 * 200))
        for row in range(120, 200):
            pixels[row * 100:row * 100 + 80] = bytes([40]) * 80
        result = find_liquid_boundary(bytes(pixels), 100, 200, self.calibration)
        self.assertEqual(result["status"], "provisorio")
        self.assertEqual(result["unit"], "kg")
        self.assertNotIn("liters", result)


if __name__ == "__main__":
    unittest.main()
