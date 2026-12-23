import http.client
import json
import socket
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

from .__main__ import replay
from .fixture import catalog
from .interface import Handler
from .storage import Store

class LoopbackTest(unittest.TestCase):
    def test_rotas_fixas_e_revisao_local(self):
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            farm = "fazenda-sintetica"
            with Store(data_dir, farm) as store:
                store.import_snapshot(catalog(farm))
                replay(store)
            # A regra de diretório fixo também vale se o nome do preview
            # apontar para um link simbólico.
            (data_dir / "preview.png").symlink_to("t1.sqlite")
            handler = type("LocalTestHandler", (Handler,), {"data_dir": data_dir})
            try:
                server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
            except PermissionError:
                self.skipTest("O sandbox bloqueou bind de loopback.")
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            self.addCleanup(worker.join)
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            port = server.server_port
            origin = f"http://127.0.0.1:{port}"

            def request(method, path, headers=None, value=None):
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
                try:
                    connection.request(method, path, json.dumps(value) if value is not None else None,
                                       headers=headers or {})
                    response = connection.getresponse()
                    return response.status, response.read()
                finally:
                    connection.close()

            self.assertEqual(request("GET", "/")[0], 200)
            self.assertEqual(request("GET", "/painel.js")[0], 200)
            self.assertEqual(request("GET", "/preview.png")[0], 404)
            self.assertEqual(request("GET", "/t1.sqlite")[0], 404)
            self.assertEqual(request("GET", "/api/state", {"Host": "externo.invalid"})[0], 400)
            status, body = request("GET", "/api/state")
            self.assertEqual(status, 200)
            self.assertEqual(len(json.loads(body)["cycles"]), 11)
            command = {"kind": "session_context", "payload": {"plan": "ambos", "shift": "manha"}}
            headers = {"Content-Type": "application/json", "Origin": "http://externo.invalid"}
            self.assertEqual(request("POST", "/api/action", headers, command)[0], 403)
            headers["Origin"] = origin
            self.assertEqual(request("POST", "/api/action", headers, command)[0], 201)
            self.assertEqual(json.loads(request("GET", "/api/state")[1])["session"]["plan"], "ambos")
