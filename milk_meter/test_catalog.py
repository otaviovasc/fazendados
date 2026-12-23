import json
import tempfile
import unittest
from pathlib import Path

from .catalog import CatalogConnection, CatalogError
from .storage import Store


class Response:
    def __init__(self, body, cookie=None):
        self.body = json.dumps(body).encode()
        self.headers = {"Set-Cookie": f"fazendados_session={cookie}; Path=/"} if cookie else {}

    def __enter__(self): return self
    def __exit__(self, *_): return False
    def read(self, _=None): return self.body


class Opener:
    def __init__(self, state, cookie="session-token-123456"):
        self.state = state
        self.cookie = cookie
        self.calls = []

    def open(self, request, timeout=None):
        path = request.full_url.split(".test", 1)[-1]
        body = json.loads(request.data) if request.data else None
        self.calls.append((request.method, path, body, request.headers.get("Cookie")))
        if path == "/api/login":
            return Response({"ok": True}, self.cookie)
        if path == "/api/bootstrap":
            return Response({"authenticated": True, "state": self.state})
        if path == "/api/commands":
            action = body["action"]
            self.state["animals"].append({"id": "a-new", "name": action.get("name"), "tag": action.get("tag"), "status": "ativo"})
            return Response({"ok": True})
        raise AssertionError(path)


class Farm:
    farm_id = "farm-test"
    def __init__(self): self.imports = 0
    def import_snapshot(self, snapshot): self.imports += 1


def state(animals=None):
    return {"farm": {"id": "farm-test", "name": "Sítio Teste"}, "animals": animals or [], "groups": [], "sessions": []}


class CatalogTest(unittest.TestCase):
    def test_origem_eh_https_host_fixo(self):
        with self.assertRaises(ValueError): CatalogConnection("http://catalog.test", "farm-test", allowed_host="catalog.test")
        with self.assertRaises(ValueError): CatalogConnection("https://outro.test", "farm-test", allowed_host="catalog.test")
        with self.assertRaises(ValueError): CatalogConnection("https://catalog.test/path", "farm-test", allowed_host="catalog.test")

    def test_login_verifica_fazenda_e_atualiza_cache(self):
        opener = Opener(state())
        connection = CatalogConnection("https://catalog.test", "farm-test", allowed_host="catalog.test", opener=opener)
        view = connection.connect(Farm(), "operador", "senha-nao-registrada")
        self.assertEqual(view, {"can_connect": True, "can_register": True, "farm_name": "Sítio Teste", "connected": True})
        self.assertEqual(opener.calls[0][:3], ("POST", "/api/login", {"username": "operador", "password": "senha-nao-registrada"}))
        self.assertEqual(opener.calls[1][3], "fazendados_session=session-token-123456")

    def test_fazenda_diferente_nao_atualiza_cache(self):
        opener = Opener({"farm": {"id": "outra", "name": "Errada"}, "animals": []})
        connection = CatalogConnection("https://catalog.test", "farm-test", allowed_host="catalog.test", opener=opener)
        farm = Farm()
        with self.assertRaises(CatalogError): connection.connect(farm, "operador", "senha")
        self.assertEqual(farm.imports, 0)

    def test_identidade_ativa_existente_nao_cria_de_novo(self):
        opener = Opener(state([{"id": "a-test", "name": "Vaca-teste", "tag": None, "status": "ativo"}]))
        connection = CatalogConnection("https://catalog.test", "farm-test", allowed_host="catalog.test", opener=opener)
        farm = Farm(); connection.connect(farm, "operador", "senha")
        result = connection.register(farm, {"name": "vaca-teste", "groupId": "lote-1"})
        self.assertFalse(result["created"])
        self.assertEqual([call[1] for call in opener.calls], ["/api/login", "/api/bootstrap", "/api/bootstrap"])

    def test_novo_cadastro_usa_comando_idempotente_e_rele_estado(self):
        opener = Opener(state())
        connection = CatalogConnection("https://catalog.test", "farm-test", allowed_host="catalog.test", opener=opener)
        farm = Farm(); connection.connect(farm, "operador", "senha")
        result = connection.register(farm, {"name": "Nova", "tag": "007", "groupId": "lote-1", "date": "2026-12-23"})
        self.assertTrue(result["created"])
        command = next(call for call in opener.calls if call[1] == "/api/commands")
        self.assertEqual(command[2]["action"], {"type": "RegisterAnimal", "name": "Nova", "tag": "007", "groupId": "lote-1", "date": "2026-12-23"})
        self.assertTrue(command[2]["idempotencyKey"].startswith("milk-meter:animal:"))

