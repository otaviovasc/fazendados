import tempfile
import unittest
from pathlib import Path

from .detector import Detector
from .fixture import catalog
from .storage import Store


class OperationTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name), "fazenda-sintetica-t1")
        self.store.import_snapshot(catalog("fazenda-sintetica-t1"))
        self.store.ensure_session("America/Sao_Paulo", "2026-01-15T08:00:00+00:00", mode="camera")

    def tearDown(self):
        self.store.db.close()

    def test_preselecao_eh_um_disparo_unico_e_nao_reposiciona_ciclo(self):
        self.assertEqual(self.store.action("identify", {"station": "T1", "animal_id": "a-demo-01",
                                                         "expected_idle": True}),
                         {"ok": True, "pending_animal_id": "a-demo-01"})
        cycle = self.store.new_cycle("2026-01-15T08:00:01+00:00")
        self.assertEqual(self.store.cycle(cycle)["animal_id"], "a-demo-01")
        self.assertIsNone(self.store.state("T1").get("pending_animal_id"))
        self.store.close_cycle(cycle, "2026-01-15T08:00:04+00:00")
        next_cycle = self.store.new_cycle("2026-01-15T08:00:05+00:00")
        self.assertIsNone(self.store.cycle(next_cycle)["animal_id"])

    def test_preselecao_concorrente_falha_suave_e_cancelamento_nao_bloqueia(self):
        self.store.action("identify", {"station": "T1", "animal_id": "a-demo-01", "expected_idle": True})
        active = self.store.new_cycle("2026-01-15T08:00:01+00:00")
        t1_state = self.store.state("T1")
        t1_state["cycle_id"] = active
        self.store.save_state(t1_state, "T1")
        result = self.store.action("identify", {"station": "T2", "animal_id": "a-demo-01", "expected_idle": True})
        self.assertEqual(result["ok"], False)
        self.assertEqual(result["reason"], "animal_em_uso")
        self.assertEqual(self.store.action("identify", {"station": "T2", "animal_id": None,
                                                          "expected_idle": True})["ok"], True)
        self.assertIsNone(self.store.state("T2").get("pending_animal_id"))
        self.store.close_cycle(active, "2026-01-15T08:00:02+00:00")

    def test_drenagem_sustentada_exibe_finalizando_e_pronto(self):
        detector = Detector(self.store)
        for stamp in ("01.2", "01.4", "01.6"):
            detector.sample(f"2026-01-15T08:00:{stamp}+00:00", .7)
        self.assertEqual(self.store.state("T1")["station_state"], "medindo")
        detector.sample("2026-01-15T08:00:01.0+00:00", .1)
        self.assertEqual(self.store.state("T1")["station_state"], "finalizando")
        detector.sample("2026-01-15T08:00:01.2+00:00", .1)
        detector.sample("2026-01-15T08:00:01.4+00:00", .1)
        self.assertEqual(self.store.state("T1")["station_state"], "ocioso")

    def test_snapshot_soma_somente_referencia_l_em_estado_confirmado(self):
        cycle = self.store.new_cycle("2026-01-15T08:00:01+00:00")
        self.store.close_cycle(cycle, "2026-01-15T08:00:02+00:00")
        self.store.action("reference", {"cycle_id": cycle, "reference": 4.2, "unit": "L"})
        self.store.action("identify", {"cycle_id": cycle, "animal_id": "a-demo-01"})
        self.store.action("accept", {"cycle_id": cycle})
        operation = self.store.snapshot()["operation"]
        self.assertEqual(operation["finalized_count"], 1)
        self.assertEqual(operation["confirmed_l_total_l"], 4.2)

    def test_l_provisorio_no_demo_nao_entra_no_outbox(self):
        demo = Store(Path(self.temp.name) / "demo", "fazenda-sintetica-t1")
        self.addCleanup(demo.db.close)
        demo.import_snapshot(catalog("fazenda-sintetica-t1"))
        demo.ensure_session("America/Sao_Paulo", "2026-01-15T08:00:00+00:00", mode="demo")
        cycle = demo.new_cycle("2026-01-15T08:00:01+00:00")
        demo.update_cycle(demo.cycle(cycle), reading={"status": "provisorio", "unit": "L", "value": 3.1})
        demo.close_cycle(cycle, "2026-01-15T08:00:02+00:00")
        self.assertIsNone(demo.db.execute("SELECT 1 FROM outbox WHERE cycle_id=?", (cycle,)).fetchone())

