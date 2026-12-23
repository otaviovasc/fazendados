from io import StringIO
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from .conversion import accepted_conversion, configure, estimate, validate
from .storage import Store

class ConversionTest(unittest.TestCase):
    def pairs(self):
        return StringIO("kg_waikato,litros_referencia\n" +
                        "".join(f"{1.03 * liters:.2f},{liters}\n" for liters in range(10,20)))

    def test_reference_conversion(self):
        self.assertEqual(estimate("11.6"), 11.3)
        self.assertEqual(estimate("10.3"), 10.0)

    def test_profiles_require_independent_checks_and_fit(self):
        with self.assertRaises(ValueError):
            validate("1.03", StringIO("kg_waikato,litros_referencia\n10.3,10\n"))
        with self.assertRaises(ValueError):
            validate("1.09", self.pairs())
        self.assertEqual(validate("1.030", self.pairs())["samples"], 10)

    def test_profile_is_scoped_to_device_date_and_validated_range(self):
        with TemporaryDirectory() as data, Store(data, "teste") as store:
            with patch("milk_meter.conversion.saved_bindings", return_value={"T1": {"device_id": "cam-1"}}):
                configure(store, self.pairs(), "1.030", "Frasco 1", "2026-01-01")
            cycle = {"unit": "kg", "station": "T1", "reference": 13.39, "capture_device_id": "cam-1",
                     "started_at": "2026-02-01"}
            self.assertEqual(accepted_conversion(store, cycle)["liters"], 13.0)
            for change in ({"capture_device_id": "cam-2"}, {"started_at": "2025-01-01"}, {"reference": 42}):
                self.assertIsNone(accepted_conversion(store, cycle | change))
