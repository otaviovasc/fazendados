import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from .commissioning import assigned_device, saved_bindings
from .demo import FARM_ID, prepare
from .storage import Store, utc_now


class CommissioningTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.data = Path(self.temp.name)
        self.available = [
            {"id": "connected-1", "label": "Webcam USB", "device": "/dev/v4l/by-path/usb1-video-index0", "simulated": False},
            {"id": "connected-2", "label": "Webcam USB 2", "device": "/dev/v4l/by-path/usb2-video-index0", "simulated": False},
        ]

    def test_lembrar_t1_sem_exigir_t2_e_t3(self):
        with patch("milk_meter.commissioning.inventory", return_value=self.available):
            with Store(self.data, "fazenda") as store:
                store.ensure_session("America/Sao_Paulo", utc_now(), mode="camera")
                store.action("camera_bindings", {"bindings": {"T1": "connected-1", "T2": None, "T3": None}})
                self.assertNotIn("device", store.snapshot()["camera_setup"]["devices"][0])
            with Store(self.data) as reopened:
                self.assertEqual(assigned_device(reopened), (self.available[0]["device"], "connected-1"))
                self.assertEqual(list(saved_bindings(reopened)), ["T1"])
        with patch("milk_meter.commissioning.inventory", return_value=self.available[1:]), Store(self.data) as reopened:
            self.assertFalse(reopened.snapshot()["camera_setup"]["bindings"]["T1"]["connected"])

    def test_duplicata_e_caminho_do_browser_sao_rejeitados(self):
        with patch("milk_meter.commissioning.inventory", return_value=self.available), Store(self.data, "fazenda") as store:
            store.ensure_session("America/Sao_Paulo", utc_now(), mode="camera")
            for values in ({"T1": "connected-1", "T2": "connected-1", "T3": None},
                           {"T1": "/etc/passwd", "T2": None, "T3": None}):
                with self.assertRaises(ValueError):
                    store.action("camera_bindings", {"bindings": values})
            self.assertEqual(saved_bindings(store), {})

    def test_demo_preconfigurada_e_isolada_dos_vinculos_reais(self):
        prepare(self.data)
        prepare(self.data)
        with Store(self.data) as store:
            self.assertEqual(store.farm_id, FARM_ID)
            self.assertEqual(store.session()["mode"], "demo")
            self.assertEqual(store.milking()["phase"], "setup")
            self.assertEqual(set(saved_bindings(store, demo=True)), {"T1", "T2", "T3"})
            self.assertEqual(saved_bindings(store), {})
            store.action("milking_start", {})
            with self.assertRaises(ValueError):
                store.action("camera_bindings", {"bindings": {"T1": None, "T2": None, "T3": None}})
