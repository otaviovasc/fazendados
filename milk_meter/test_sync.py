import tempfile
import unittest
from pathlib import Path

from .fixture import catalog
from .storage import Store
from .sync import ReplyLost, SyncRejected, run_boundary

class Client:
    def __init__(self, *, farm="farm-sync", reject=None, lose=None):
        self.calls = []
        self.committed = {}
        self.farm = farm
        self.reject = reject
        self.lose = lose

    def request(self, method, path, payload=None):
        self.calls.append((method, path, payload))
        if method == "GET":
            return catalog(self.farm)
        animal = payload["action"]["animalId"]
        if self.reject == animal:
            raise SyncRejected
        self.committed.setdefault(payload["idempotencyKey"], payload["action"])
        if self.lose == animal:
            self.lose = None
            raise ReplyLost
        return {"ok": True}

class SyncTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name), "farm-sync")
        self.addCleanup(self.store.db.close)
        self.store.import_snapshot(catalog("farm-sync"))
        self.store.ensure_session("America/Sao_Paulo", "2026-01-15T08:00:00+00:00",
                                  mode="camera", group_id="lote-demo", shift="unica")

    def reviewed(self, animal="a-demo-01", unit="L"):
        cycle = self.store.new_cycle("2026-01-15T08:00:01+00:00")
        self.store.close_cycle(cycle, "2026-01-15T08:00:02+00:00")
        self.store.action("identify", {"cycle_id": cycle, "animal_id": animal})
        self.store.action("reference", {"cycle_id": cycle, "reference": 4.2, "unit": unit})
        self.store.action("accept", {"cycle_id": cycle})
        return cycle

    def test_inicio_fim_uma_vez_e_recuperacao_por_evento(self):
        self.reviewed()
        client = Client()
        calls = []
        def wifi():
            calls.append(True)
            return False
        self.store.action("milking_start", {})
        self.assertEqual(run_boundary(self.store, "inicio", client, probe=wifi)["rede"], "offline")
        self.assertEqual(run_boundary(self.store, "inicio", client, probe=wifi), {})
        self.assertEqual(run_boundary(self.store, "reconectou", client, probe=wifi), {})
        self.store.action("milking_end", {})
        self.assertEqual(run_boundary(self.store, "fim", client, probe=wifi)["rede"], "offline")
        self.assertEqual(run_boundary(self.store, "fim", client, probe=wifi), {})
        self.assertEqual(len(calls), 2)
        self.assertEqual(client.calls, [])
        self.assertEqual(self.store.milking()["end_network"], "offline")
        result = run_boundary(self.store, "reconectou", client, probe=lambda: True)
        self.assertEqual(result["enviado"], 1)
        self.assertEqual(self.store.milking()["end_network"], "offline")
        self.assertEqual(run_boundary(self.store, "reconectou", client, probe=lambda: True), {})

    def test_corpo_autenticado_em_litros_e_rejeicao_isolada(self):
        cycle = self.reviewed()
        self.reviewed("a-demo-02")
        client = Client(reject="a-demo-02")
        self.store.action("milking_end", {})
        report = run_boundary(self.store, "fim", client, probe=lambda: True)
        self.assertEqual((report["enviado"], report["rejeitado"]), (1, 1))
        self.assertEqual(client.calls[0], ("GET", "/api/bootstrap", None))
        method, path, payload = client.calls[1]
        self.assertEqual((method, path), ("POST", "/api/commands"))
        self.assertEqual(payload["action"], {"type": "RecordIndividualMilkMeasurement",
                                             "sessionId": "controle-demo", "animalId": "a-demo-01", "liters": 4.2})
        self.assertIn(cycle, payload["idempotencyKey"])

    def test_perda_de_resposta_reutiliza_idempotencia(self):
        self.reviewed()
        client = Client(lose="a-demo-01")
        self.store.action("milking_end", {})
        self.assertEqual(run_boundary(self.store, "fim", client, probe=lambda: True)["retentar"], 1)
        self.assertEqual(run_boundary(self.store, "reconectou", client, probe=lambda: True)["enviado"], 1)
        self.assertEqual(len(client.committed), 1)

    def test_kg_e_duplicata_ficam_locais(self):
        self.reviewed(unit="kg")
        self.reviewed("a-demo-02")
        self.reviewed("a-demo-02")
        client = Client()
        self.store.action("milking_end", {})
        report = run_boundary(self.store, "fim", client, probe=lambda: True)
        self.assertEqual(report["mantido_local"], 3)
        self.assertEqual(client.calls, [])

    def test_fazenda_remota_diferente_impede_post(self):
        self.reviewed()
        client = Client(farm="outra")
        self.store.action("milking_end", {})
        report = run_boundary(self.store, "fim", client, probe=lambda: True)
        self.assertEqual(report["erro"], "fazenda_ou_sessao_nao_verificada")
        self.assertEqual(len(client.calls), 1)
