import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from . import operar
from .catalog import CatalogConnection, CatalogError, CatalogOffline, same_identity
from .fixture import catalog
from .fotos import CameraWorker, split_frames
from .storage import Store, utc_now
from .test_catalog import Opener, Response, state

FARM = "fazenda-sintetica-t1"
JPEG = b"\xff\xd8\xff\xe0corpo\xff\xd9"


class OperatorCycleTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        self.store = Store(self.data, FARM)
        self.addCleanup(self.store.db.close)
        self.store.import_snapshot(catalog(FARM))
        self.store.ensure_session("America/Sao_Paulo", utc_now(), mode="camera")

    def begin(self):
        self.store.action("milking_start", {})

    def records(self):
        return [c for c in self.store.cycles() if c["ended_at"] and c["state"] != "substituido"]

    def test_ciclo_manual_sem_calibracao(self):
        with self.assertRaises(ValueError):
            operar.start_cycle(self.store, "T1", "a-demo-01")
        self.begin()
        cycle = operar.start_cycle(self.store, "T1", "a-demo-01")["cycle_id"]
        with self.assertRaises(ValueError):
            operar.start_cycle(self.store, "T1", "a-demo-02")
        with self.assertRaises(ValueError):
            operar.record_reading(self.store, cycle, 11.6)
        operar.finish_cycle(self.store, cycle, (JPEG, 0, utc_now()), {"value": 11.4, "unit": "kg", "status": "provisorio"})
        # A proposta da câmera não é referência até a pessoa confirmar.
        self.assertEqual((self.store.cycle(cycle)["reference"], self.store.cycle(cycle)["state"]), (None, "revisar"))
        operar.finish_cycle(self.store, cycle, None)  # Toque duplo não muda nada.
        operar.record_reading(self.store, cycle, 11.6)
        saved = self.records()[0]
        self.assertEqual((saved["animal_id"], saved["reference"], saved["reading"]["value"]), ("a-demo-01", 11.6, 11.4))
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM photos WHERE kind='leitura'").fetchone()[0], 1)
        self.assertEqual(self.store.cycle(cycle)["state"], "salvo")
        # Quilos lidos no frasco ficam no notebook: nada foi aceito para envio.
        self.assertIsNone(self.store.cycle(cycle)["review"])

    def test_leitura_invalida_e_descarte(self):
        self.begin()
        cycle = operar.start_cycle(self.store, "T1", None)["cycle_id"]
        operar.finish_cycle(self.store, cycle)
        for value in (-1, 101, float("nan"), "11", True, None):
            with self.assertRaises(ValueError):
                operar.record_reading(self.store, cycle, value)
        operar.discard_cycle(self.store, cycle)
        self.assertEqual(self.records(), [])
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM outbox WHERE status='sombra'").fetchone()[0], 0)
        active = operar.start_cycle(self.store, "T1", "a-demo-02")["cycle_id"]
        operar.discard_cycle(self.store, active)
        operar.start_cycle(self.store, "T1", "a-demo-01")  # O posto ficou livre.

    def test_mesma_vaca_nao_fica_em_duas_teteiras(self):
        self.begin()
        operar.start_cycle(self.store, "T1", "a-demo-01")
        with self.assertRaisesRegex(ValueError, "outra teteira"):
            operar.start_cycle(self.store, "T2", "a-demo-01")
        operar.start_cycle(self.store, "T2", "a-demo-02")

    def test_vaca_nova_offline_e_depois_enviada(self):
        self.begin()
        new = operar.create_animal(self.store, " Estrela ", "77", "lote-demo-1")["animal_id"]
        with self.assertRaisesRegex(ValueError, "Já existe"):
            operar.create_animal(self.store, "estrela", None, None)
        with self.assertRaises(ValueError):
            operar.create_animal(self.store, " ", "", None)
        cycle = operar.start_cycle(self.store, "T1", new)["cycle_id"]

        class Remote:
            online = False
            def view(self, _): return {"connected": True}
            def register(self, _, payload):
                self.payload = payload
                if not self.online:
                    raise CatalogOffline("fora")
                return {"animal": {"id": "a-remoto"}}
        remote = Remote()
        self.assertEqual(operar.push_animals(self.store, remote), 0)
        self.assertEqual(self.store.cycle(cycle)["animal_id"], new)
        remote.online = True
        self.assertEqual(operar.push_animals(self.store, remote), 1)
        self.assertEqual((remote.payload["name"], remote.payload["tag"], remote.payload["groupId"]), ("Estrela", "77", "lote-demo-1"))
        self.assertEqual(self.store.cycle(cycle)["animal_id"], "a-remoto")
        self.assertEqual(operar.current_id(self.store, new), "a-remoto")
        self.assertEqual(operar.push_animals(self.store, remote), 0)

    def test_foto_a_cada_tres_segundos_somente_na_ordenha(self):
        worker = CameraWorker(self.data)
        worker._save(JPEG, utc_now())
        count = lambda: self.store.db.execute("SELECT COUNT(*) FROM photos").fetchone()[0]
        self.assertEqual(count(), 0)
        self.begin()
        worker._save(JPEG, utc_now())
        worker._save(JPEG, utc_now())  # Um segundo depois: só atualiza a tela.
        self.assertEqual(count(), 1)
        worker._saved_at = time.monotonic() - 3
        worker._save(JPEG, utc_now())
        self.assertEqual(count(), 2)

    def test_camera_sem_vinculo_ou_desconectada_nao_abre(self):
        self.begin()
        worker = CameraWorker(self.data)
        self.assertIsNone(worker._wanted())
        self.assertEqual(worker.status, "sem_camera")
        camera = [{"id": "usb", "label": "USB", "device": "/dev/v4l/by-path/usb", "simulated": False}]
        desk = operar.Desk(self.data)
        with patch("milk_meter.commissioning.inventory", return_value=camera):
            desk.bind_cameras({"T1": "usb", "T2": None, "T3": None})  # Trocar a porta USB no meio da ordenha é permitido entre vacas.
        with patch("milk_meter.fotos.inventory", return_value=camera):
            self.assertEqual(worker._wanted(), ("/dev/v4l/by-path/usb", "usb", True))
        with patch("milk_meter.fotos.inventory", return_value=[]):
            self.assertIsNone(worker._wanted())
        self.assertEqual(worker.status, "desconectada")


class LocalOpener(Opener):
    def open(self, request, timeout=None):
        request.full_url = request.full_url.replace("fazendados-production.up.railway.app", "catalog.test")
        return super().open(request, timeout)


class FirstAccessTest(unittest.TestCase):
    def test_fazenda_vem_da_sessao_e_outra_conta_eh_recusada(self):
        with tempfile.TemporaryDirectory() as temp:
            data = Path(temp)
            (data / "t1.sqlite").touch()  # Primeiro acesso interrompido.
            desk = operar.Desk(data, opener=LocalOpener(state([{"id": "a1", "name": "Mimosa", "tag": None, "status": "ativo"}])))
            self.assertFalse(desk.view()["desk"]["ready"])
            desk.login("operador", "senha")
            view = desk.view()
            self.assertEqual((view["live_catalog"]["farm_name"], view["milking"]["phase"], view["animals"][0]["name"]), ("Sítio Teste", "setup", "Mimosa"))
            other = state()
            other["farm"] = {"id": "outra", "name": "Outra"}
            again = operar.Desk(data, opener=LocalOpener(other))
            with self.assertRaisesRegex(ValueError, "outra Fazenda"):
                again.login("operador", "senha")
            self.assertEqual(again.view()["live_catalog"]["farm_name"], "Sítio Teste")
            self.assertNotIn(b"senha", (data / "t1.sqlite").read_bytes())

    def test_login_lembrado_sem_senha_e_esquecido_quando_vence(self):
        class Server(LocalOpener):
            mode = "ok"
            def open(self, request, timeout=None):
                if self.mode == "offline":
                    raise OSError
                if self.mode == "vencida" and request.full_url.endswith("/api/bootstrap"):
                    return Response({"authenticated": False})
                if request.full_url.endswith("/api/logout"):
                    self.left = request.headers["Cookie"]
                    return Response({"ok": True})
                return super().open(request, timeout)
        with tempfile.TemporaryDirectory() as temp:
            data, server = Path(temp), Server(state())
            operar.Desk(data, opener=server).login("operador", "senha-secreta")
            saved = data / "sessao.json"
            self.assertEqual(saved.stat().st_mode & 0o777, 0o600)
            self.assertNotIn("senha-secreta", saved.read_text())

            server.mode = "offline"
            desk = operar.Desk(data, opener=server)  # Reabriu sem internet.
            with self.assertRaises(CatalogOffline):
                desk.sync()
            self.assertEqual((desk.view()["desk"]["signed_in"], desk.view()["live_catalog"]["connected"]), (True, False))
            with Store(data) as store:
                operar.create_animal(store, "Nova", None, None)
            server.mode = "ok"
            desk.sync()  # A rede voltou: reconecta e envia sem pedir login.
            self.assertTrue(desk.view()["live_catalog"]["connected"])
            self.assertEqual(desk.view()["desk"]["pending_animals"], 0)

            with Store(data) as store:
                operar.create_animal(store, "Outra", None, None)
            server.mode = "vencida"
            with self.assertRaises(CatalogError):
                desk.sync(refresh=True)
            self.assertFalse(saved.exists())
            view = desk.view()
            self.assertEqual((view["desk"]["signed_in"], view["live_catalog"]["connected"], view["desk"]["failed_animals"]), (False, False, 0))

            server.mode = "ok"
            desk.login("operador", "senha-secreta")
            desk.logout()
            self.assertIn("fazendados_session=", server.left)
            self.assertFalse(saved.exists())

    def test_mesma_regra_de_identidade_do_fazendados(self):
        cow = {"name": "Mimósa", "tag": "001"}
        self.assertTrue(same_identity(cow, "mimosa", None))
        self.assertTrue(same_identity(cow, "Outra", "001"))
        self.assertFalse(same_identity(cow, "Mimosa", "002"))
        self.assertFalse(same_identity({"name": "Brinco 54", "tag": "54"}, "Banana", "55"))

    def test_http_somente_na_propria_maquina(self):
        CatalogConnection("http://127.0.0.1:3001", None)
        for origin in ("http://catalog.test", "https://outro.test", "http://127.0.0.1.evil.test"):
            with self.assertRaises(ValueError):
                CatalogConnection(origin, None)

    def test_separa_fotos_partidas_entre_leituras(self):
        stream, buffer, frames = JPEG * 3, bytearray(), []
        for index in range(0, len(stream), 5):
            found, buffer = split_frames(buffer + stream[index:index + 5])
            frames += found
        self.assertEqual(frames, [JPEG] * 3)
        self.assertFalse(buffer)


if __name__ == "__main__":
    unittest.main()
