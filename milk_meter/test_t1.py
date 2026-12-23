import io
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from .__main__ import TIMEZONE, capture_lock, replay
from .adapters import ShadowWriter, simulate
from .detector import Detector
from .fixture import catalog
from .storage import Store

FARM = "fazenda-sintetica-t1"
START = datetime(2026, 1, 15, 8, tzinfo=timezone.utc)

class T1Test(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.data = Path(self.temp.name)

    def test_campo_dez_ciclos_sem_teclado_mais_sentinela(self):
        observed = []
        with Store(self.data, FARM) as store:
            store.import_snapshot(catalog(FARM))
            def check_progress(index, case):
                cycles = store.cycles()
                self.assertEqual(len(cycles), index)
                self.assertTrue(all(c["ended_at"] for c in cycles))
                observed.append((case, cycles[0]["id"]))
            with patch("socket.create_connection", side_effect=AssertionError("Captura tentou acessar rede")), (
                patch("builtins.input", side_effect=AssertionError("Captura exigiu teclado"))
            ):
                result = replay(store, after_cycle=check_progress)
            self.assertEqual(result["ciclos_do_aceite"], 10)
            self.assertTrue(result["decimo_primeiro_capturado"])
            self.assertEqual(len({key for _, key in observed}), 11)
            self.assertEqual(result["atividade"]["operador"]["actions"], 0)
            self.assertEqual(result["pendentes"], 11)
            self.assertEqual(result["envios_reais"], 0)
            self.assertEqual(result["sem_leitura_automatica"], 11)
            cases = dict(observed)
            for name, reason in (("espuma_alta", "sem_plato"), ("drenagem_parcial", "drenagem_parcial"),
                                 ("camera_desconectada", "camera_desconectada"), ("reinicio", "interrompido")):
                self.assertIn(reason, store.cycle(cases[name])["reasons"])
            self.assertIsNone(store.cycle(cases["vaga_2_vazia"])["position"])
            self.assertTrue(all(c["animal_id"] is None for c in store.cycles()))
            self.assertEqual(store.session()["remote_session_id"], "controle-demo")
            self.assertEqual({str(gap["motivo"]) for gap in store.snapshot()["gaps"]}, {"camera_desconectada", "reinicio"})
            self.assertTrue(all(c["sync"] == "sombra" for c in store.cycles()))

    def test_sem_cadastro_rede_ou_interface(self):
        with Store(self.data, FARM) as store:
            result = replay(store)
            self.assertEqual(result["total_salvo_local"], 11)
            self.assertEqual(store.snapshot()["animals"], [])
            self.assertIsNone(store.session()["remote_session_id"])

    def test_homonimos_correcao_desfazer_e_trabalho_de_revisao(self):
        with Store(self.data, FARM) as store:
            store.import_snapshot(catalog(FARM))
            replay(store)
            cycle_id = store.cycles()[6]["id"]
            args = {"cycle_id": cycle_id}
            self.assertEqual(len(store.snapshot()["animals"]), 2)
            with self.assertRaises(ValueError):
                store.action("identify", args | {"animal_id": "Iris"})
            store.action("identify", args | {"animal_id": "a-demo-01"})
            store.action("identify", args | {"animal_id": "a-demo-02"})
            store.action("undo", args)
            self.assertEqual(store.cycle(cycle_id)["animal_id"], "a-demo-01")
            store.action("identify", args | {"animal_id": "a-demo-02"})
            store.action("position", args | {"side": "E", "position": 3})
            store.action("reference", args | {"reference": 4.2, "unit": "kg"})
            store.action("accept", args)
            store.action("activity", {"role": "revisor", "actions": 7, "seconds": 21})
            current = store.cycle(cycle_id)
            self.assertEqual(current["review"], "aceito_sombra")
            self.assertEqual(current["unit"], "kg")
            self.assertIsNone(current["reading"])
            self.assertEqual(store.metrics()["revisor"], {"actions": 7, "seconds": 21})
            self.assertEqual(store.metrics()["operador"], {"actions": 0, "seconds": 0})
            self.assertEqual(store.db.execute("SELECT COUNT(*) FROM events WHERE kind='revisao'").fetchone()[0], 7)

    def test_rejeicao_individual_e_resposta_perdida_apos_commit(self):
        with Store(self.data, FARM) as store:
            replay(store)
            rejected, lost = [c["id"] for c in store.cycles()[:2]]
            path = self.data / "recibos-sombra.sqlite"
            writer = ShadowWriter(path, reject=[rejected], lose_reply=[lost])
            self.assertEqual(simulate(store, writer), {"simulado": 9, "retentar": 1, "rejeitado": 1})
            self.assertEqual(simulate(store, writer), {"simulado": 1, "retentar": 0, "rejeitado": 0})
            self.assertEqual(simulate(store, writer), {"simulado": 0, "retentar": 0, "rejeitado": 0})
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM receipts").fetchone()[0], 10)
            store.action("reference", {"cycle_id": rejected, "reference": None, "unit": "kg"})
            self.assertEqual(simulate(store, ShadowWriter(path))["simulado"], 1)
            self.assertEqual(len(store.cycles()), 11)

    def test_reabre_banco_durante_ciclo_e_nao_duplica_leite_residual(self):
        with Store(self.data, FARM) as store:
            store.ensure_session(TIMEZONE, START.isoformat(), mode="camera")
            detector = Detector(store)
            for offset in range(5):
                detector.sample(self.at(offset), 0.7)
        with Store(self.data) as store:
            detector = Detector(store)
            detector.recover(self.at(5))
            for offset in range(5, 9):
                detector.sample(self.at(offset), 0.7)
            for offset in range(9, 12):
                detector.sample(self.at(offset), 0.02)
            for offset in range(12, 15):
                detector.sample(self.at(offset), 0.7)
            for offset in range(15, 18):
                detector.sample(self.at(offset), 0.02)
            self.assertEqual(len(store.cycles()), 2)
            self.assertIn("interrompido", store.cycles()[1]["reasons"])
            self.assertIn("sem_identificacao", store.cycles()[0]["reasons"])

    def test_lavagem_pausa_e_subida_antes_de_confirmar_vazio(self):
        with Store(self.data, FARM) as store:
            store.ensure_session(TIMEZONE, START.isoformat(), mode="replay")
            detector = Detector(store)
            detector.mode(self.at(0), "lavagem")
            for offset in range(1, 5):
                detector.sample(self.at(offset), 0.8)
            detector.mode(self.at(5), "pausa")
            detector.mode(self.at(6), "captura")
            levels = [0.01, 0.01, 0.01, 0.8, 0.8, 0.8, 0.01, 0.8, 0.8, 0.01, 0.01, 0.01]
            for offset, level in enumerate(levels, 7):
                detector.sample(self.at(offset), level)
            cycles = store.cycles()
            self.assertEqual(len(cycles), 2)
            self.assertIn("limite_ambiguo", cycles[1]["reasons"])
            self.assertIn("segmento_provisorio", cycles[0]["reasons"])

    def test_sem_imagem_nao_significa_vazio(self):
        with Store(self.data, FARM) as store:
            store.ensure_session(TIMEZONE, START.isoformat(), mode="camera")
            detector = Detector(store)
            for offset in range(3):
                detector.sample(self.at(offset), 0.7)
            for offset in range(3, 8):
                detector.sample(self.at(offset), None)
            self.assertEqual(store.cycles()[0]["state"], "medindo")
            for offset in range(8, 11):
                detector.sample(self.at(offset), 0.02)
            self.assertIn("sem_imagem", store.cycles()[0]["reasons"])

    def test_cache_sqlite_export_e_isolamento(self):
        with Store(self.data, FARM) as store:
            with self.assertRaises(ValueError):
                store.import_snapshot(catalog("outra"))
            store.import_snapshot(catalog(FARM))
            replay(store)
            with capture_lock(self.data):
                with self.assertRaises(ValueError):
                    with capture_lock(self.data):
                        self.fail("Duas capturas na mesma pasta.")
            output = io.StringIO()
            store.export(output)
            self.assertEqual(len(output.getvalue().splitlines()), 12)
        with self.assertRaises(ValueError):
            Store(self.data, "outra")
        with Store(self.data / "outra", "outra") as store:
            store.import_snapshot(catalog("outra"))
            replay(store)
            self.assertEqual(store.snapshot()["animals"][0]["id"], "a-demo-01")
            self.assertEqual({c["farm_id"] for c in store.cycles()}, {"outra"})

    def test_troca_de_linha_com_tres_ciclos_anonimos_e_pendencias_intactas(self):
        with Store(self.data, FARM) as store:
            store.ensure_session(TIMEZONE, START.isoformat(), mode="camera")
            detector = Detector(store)
            self.assertEqual(store.snapshot()["line"]["value"], "cima")
            for index in range(3):
                self.cycle_frames(detector, index * 6)
            self.assertEqual(store.snapshot()["line"], {"value": "baixo", "source": "prevista", "count": 3})
            for offset in range(18, 21):
                detector.sample(self.at(offset), 0.7)
            snapshot = store.snapshot()
            self.assertEqual(snapshot["active"]["line_hint"], "baixo")
            self.assertIsNone(snapshot["active"]["physical_line"])
            self.assertEqual(snapshot["counts"], {"medindo": 1, "revisar": 3})
            self.assertTrue(all(cycle["animal_id"] is None for cycle in snapshot["cycles"]))
            detector.gap(self.at(21), "camera_indisponivel")
            self.assertEqual(store.snapshot()["line"]["source"], "incerta")

    def test_mudanca_de_turno_preserva_ciclo_ativo_e_sugere_lote_por_id(self):
        with Store(self.data, FARM) as store:
            store.import_snapshot(catalog(FARM))
            morning = store.ensure_session(TIMEZONE, START.isoformat(), mode="camera")
            store.action("session_context", {"plan": "ambos", "shift": "manha"})
            detector = Detector(store)
            for offset in range(3):
                detector.sample(self.at(offset), 0.7)
            active = store.snapshot()["active"]["id"]
            store.action("identify", {"cycle_id": active, "animal_id": "a-demo-01", "role": "observador"})
            self.assertEqual(store.action("session_context", {"plan": "ambos", "shift": "tarde"}),
                             {"ok": True, "depois_do_ciclo": True})
            for offset in range(3, 7):
                detector.sample(self.at(offset), 0.01)
            afternoon = store.session()
            self.assertNotEqual(morning["id"], afternoon["id"])
            self.assertEqual(afternoon["date"], morning["date"])
            self.assertEqual(store.cycle(active)["session_id"], morning["id"])
            self.cycle_frames(detector, 7)
            fresh = store.cycles()[0]["id"]
            store.action("identify", {"cycle_id": fresh, "animal_id": "a-demo-02"})
            self.assertEqual(store.snapshot()["lot_hints"], [])
            store.action("identify", {"cycle_id": fresh, "animal_id": "a-demo-01"})
            hint, = store.snapshot()["lot_hints"]
            self.assertEqual((hint["animal_id"], hint["state"]), ("a-demo-01", "sugerido"))
            store.action("lot_accept", {"animal_id": "a-demo-01"})
            self.assertEqual(store.snapshot()["lot_hints"][0]["state"], "aceito_sombra")
            self.assertIsNone(store.cycle(fresh)["reference"])
            store.action("undo", {"cycle_id": active})
            self.assertEqual(store.snapshot()["lot_hints"], [])

    def test_segmentacao_manual_preserva_origens_e_nao_soma_drenagem(self):
        with Store(self.data, FARM) as store:
            replay(store)
            original = next(cycle for cycle in store.cycles() if "drenagem_parcial" in cycle["reasons"])
            middle = datetime.fromisoformat(original["started_at"]) + timedelta(seconds=1)
            split = store.action("split", {"cycle_id": original["id"], "at": middle.isoformat()})
            self.assertEqual(store.cycle(original["id"])["state"], "substituido")
            self.assertEqual(len(split["cycles"]), 2)
            for key in split["cycles"]:
                replacement = store.cycle(key)
                self.assertEqual(replacement["source_cycle_ids"], [original["id"]])
                self.assertIsNone(replacement["reading"])

    def test_origem_por_lote_auditada_e_duracao_sem_inventar_lotacao(self):
        with Store(self.data, FARM) as store:
            store.import_snapshot(catalog(FARM))
            store.ensure_session(TIMEZONE, START.isoformat(), mode="camera")
            store.action("session_context", {"plan": "ambos", "shift": "manha",
                                             "first_group_id": "lote-demo-1", "second_group_id": "lote-demo"})
            self.assertEqual(store.snapshot()["pasture"]["suggested_origins"], {"lote-demo-1": "p-demo-1"})
            self.assertEqual(store.snapshot()["pasture"]["suggestions"], [])
            store.action("pasture_origin", {"slot": "primeiro", "pasture_id": "p-demo-1"})
            store.action("pasture_origin", {"slot": "segundo", "pasture_id": "p-demo-2"})
            context = store.snapshot()["pasture"]
            self.assertEqual(len(context["confirmed"]), 2)
            value, = context["suggestions"]
            self.assertEqual((value["animalId"], value["days"]), ("a-demo-01", 8))
            store.action("pasture_origin", {"slot": "primeiro", "pasture_id": "p-demo-2"})
            self.assertEqual(store.snapshot()["pasture"]["suggestions"], [])
            self.assertEqual(store.db.execute("SELECT COUNT(*) FROM events WHERE kind='pasto_origem'").fetchone()[0], 3)

    def test_tres_detectores_independentes_e_encerramento_preserva_abertos(self):
        with Store(self.data, FARM) as t1, Store(self.data, station="T2") as t2, Store(self.data, station="T3") as t3:
            t1.ensure_session(TIMEZONE, START.isoformat(), mode="camera")
            t1.action("milking_start", {})
            detectors = [Detector(store) for store in (t1, t2, t3)]
            for offset in range(3):
                for detector in detectors:
                    detector.sample(self.at(offset), 0.7)
            detectors[1].gap(self.at(3), "camera_indisponivel")
            for offset in range(4, 7):
                detectors[0].sample(self.at(offset), 0.01)
            stations = t1.snapshot()["stations"]
            self.assertIsNone(stations[0]["active"])
            self.assertIsNotNone(stations[1]["active"])
            self.assertIsNotNone(stations[2]["active"])
            self.assertNotIn("camera_indisponivel", stations[2]["active"]["reasons"])
            t1.action("milking_end", {})
            self.assertEqual(t1.milking()["phase"], "closed")
            self.assertEqual(len(t1.cycles()), 3)
            for offset in range(7, 10):
                detectors[2].sample(self.at(offset), 0.7)
            self.assertEqual(len(t1.cycles()), 3)

    def test_leitura_optica_estavel_permanece_estimativa_kg(self):
        with Store(self.data, FARM) as store:
            store.ensure_session(TIMEZONE, START.isoformat(), mode="camera")
            detector = Detector(store)
            reading = {"status": "provisorio", "unit": "kg", "value": 11.6, "calibration_status": "validada"}
            for offset in range(12):
                detector.sample(self.at(offset), 0.7, reading=reading)
            for offset in range(12, 15):
                detector.sample(self.at(offset), 0.01)
            cycle, = store.cycles()
            self.assertEqual(cycle["reading"]["value"], 11.6)
            self.assertEqual(cycle["reading"]["unit"], "kg")
            self.assertIsNone(cycle["reference"])

    @classmethod
    def cycle_frames(cls, detector, start):
        for offset in range(start, start + 6):
            detector.sample(cls.at(offset), 0.7 if offset < start + 3 else 0.01)

    @staticmethod
    def at(index):
        return (START + timedelta(milliseconds=200 * index)).isoformat()

if __name__ == "__main__":
    unittest.main()
