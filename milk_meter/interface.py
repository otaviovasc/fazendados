#!/usr/bin/env python3
"""Servidor loopback para o painel T1. A captura não depende deste processo."""
from __future__ import annotations

import argparse
import fcntl
import json
import logging
import signal
import stat
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .storage import STATIONS, Store, private_directory
from .sync import load_transport, run_boundary

ROOT = Path(__file__).resolve().parent

def boundary(data_dir, phase, sync_config=None, catalog=None):
    """Serializa eventos do painel e do NetworkManager fora da captura."""
    with Store(data_dir) as store, (store.data_dir / "sync.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        client = None
        session = store.session()
        if not session:
            return {}
        if session["mode"] == "demo":
            return run_boundary(store, phase, probe=lambda: False)
        if phase != "inicio":
            try:
                client = load_transport(sync_config, store.farm_id) if sync_config else (
                    catalog.transport if catalog and catalog.view(store)["connected"] else None
                )
            except (OSError, ValueError, KeyError):
                logging.warning("Configuração de homologação indisponível; os registros continuam locais.")
        return run_boundary(store, phase, client)

def background_boundary(data_dir, phase, sync_config, catalog=None):
    try:
        boundary(data_dir, phase, sync_config, catalog)
    except (OSError, sqlite3.Error, ValueError):
        logging.warning("Não foi possível concluir a rotina de envio; os registros continuam locais.")


class Handler(BaseHTTPRequestHandler):
    data_dir: Path
    panel = ROOT / "painel.html"
    photo_bytes = None
    photo_demo = None
    sync_config = None
    catalog = None
    publish_catalog = False

    def log_message(self, *_args):
        return

    def send_bytes(self, code: int, body: bytes, content_type: str):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, code: int, value: dict):
        self.send_bytes(code, json.dumps(value, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def local_host(self):
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def do_GET(self):
        if not self.local_host(): self.send_json(400, {"error": "host_loopback_obrigatorio"}); return
        url = urlparse(self.path)
        path = url.path
        if path == "/":
            self.send_bytes(200, self.panel.read_bytes(), "text/html; charset=utf-8"); return
        assets = {"/painel.js": "text/javascript", "/operation.js": "text/javascript",
                  "/pasture_board.js": "text/javascript", "/medidor.js": "text/javascript", "/painel.css": "text/css"}
        if path in assets:
            self.send_bytes(200, (ROOT / path[1:]).read_bytes(), assets[path] + "; charset=utf-8"); return
        if path == "/foto-demo.jpg" and self.photo_bytes:
            self.send_bytes(200, self.photo_bytes, "image/jpeg"); return
        if path == "/preview.png":
            station = parse_qs(url.query).get("station", ["T1"])[0]
            if station not in STATIONS:
                self.send_json(400, {"error": "posto_invalido"}); return
            preview = self.data_dir / ("preview.png" if station == "T1" else f"preview-{station}.png")
            try:
                metadata = preview.lstat()
                if stat.S_ISREG(metadata.st_mode) and metadata.st_size <= 1024 * 1024:
                    self.send_bytes(200, preview.read_bytes(), "image/png")
                    return
            except FileNotFoundError:
                pass
            self.send_json(404, {"error": "preview_indisponivel"})
            return
        if path == "/api/history":
            try:
                with Store(self.data_dir) as store, store.transaction(read_only=True):
                    self.send_json(200, {"cycles": store.cycles()})
            except (ValueError, sqlite3.OperationalError):
                self.send_json(503, {"error": "historico_indisponivel"})
            return
        if path == "/api/state":
            try:
                with Store(self.data_dir) as store:
                    live_catalog = self.catalog.view(store) if self.catalog else {
                        "can_connect": False, "can_register": False, "farm_name": store.cache().get("farm_name"),
                        "connected": False,
                    }
                    sync_configured = self.sync_config is not None or self.publish_catalog and live_catalog["connected"]
                    view = store.snapshot() | {"photo_demo": self.photo_demo, "sync_configured": sync_configured,
                                               "live_catalog": live_catalog}
                    self.send_json(200, view)
            except ValueError as exc: self.send_json(503, {"error": "sessao_indisponivel", "detail": str(exc)})
            except sqlite3.OperationalError: self.send_json(503, {"error": "banco_ocupado"})
            return
        if path == "/api/health": self.send_json(200, {"ok": True, "mode": "local-only"}); return
        self.send_json(404, {"error": "not_found"})

    def dispatch(self, kind, fields):
        with Store(self.data_dir) as store:
            if kind == "connect_catalog" and self.catalog:
                result = {"ok": True, **self.catalog.connect(store, fields.get("username"), fields.get("password"))}
            elif kind == "register_animal" and self.catalog:
                cycle = store.cycle(fields["cycle_id"]) if isinstance(fields.get("cycle_id"), str) else None
                session = store.session()
                date = session["date"]
                if cycle:
                    date = store.db.execute("SELECT date FROM sessions WHERE id=? AND farm_id=?",
                                            (cycle["session_id"], store.farm_id)).fetchone()["date"]
                result = self.catalog.register(store, {"name": fields.get("name"), "tag": fields.get("tag"),
                                                       "date": date})
                linked = False
                if cycle:
                    try:
                        store.action("identify", {"cycle_id": cycle["id"], "animal_id": result["animal"]["id"],
                                                  "role": fields.get("role")})
                        linked = True
                    except ValueError:
                        pass  # O cadastro seguiu o fluxo oficial; a associação pode ser revista.
                result = {"ok": True, "created": result["created"], "animal_id": result["animal"]["id"],
                          "linked": linked}
            else:
                result = store.action(kind, fields)
        return result

    def do_POST(self):
        if not self.local_host(): self.send_json(400, {"error": "host_loopback_obrigatorio"}); return
        if urlparse(self.path).path != "/api/action":
            self.send_json(404, {"error": "not_found"})
            return
        expected = f"http://127.0.0.1:{self.server.server_port}"
        if self.headers.get("Origin") != expected:
            self.send_json(403, {"error": "origin_local_obrigatoria"}); return
        if self.headers.get("Content-Type", "").split(";", 1)[0].strip() != "application/json":
            self.send_json(415, {"error": "content_type_json_obrigatorio"}); return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 64 * 1024:
                raise ValueError("payload muito grande")
            payload = json.loads(self.rfile.read(size).decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("ação inválida")
            kind = payload.get("kind")
            if not isinstance(kind, str) or not isinstance(payload.get("payload", {}), dict):
                raise ValueError("ação inválida")
            result = self.dispatch(kind, payload.get("payload", {}))
            if result.get("boundary"):
                threading.Thread(target=background_boundary, daemon=True,
                                 args=(self.data_dir, result["boundary"], self.sync_config,
                                       self.catalog if self.publish_catalog else None)).start()
            self.send_json(201, result)
        except (ValueError, KeyError, json.JSONDecodeError) as exc:
            self.send_json(400, {"error": "invalid_action", "detail": str(exc)})
        except sqlite3.OperationalError:
            self.send_json(503, {"error": "banco_ocupado"})


def serve(data_dir: str | Path, port: int = 8765, *, photo_demo=None, calibration_demo=None, sync_config=None,
          catalog_url=None, publish_catalog=False):
    """Serve somente em 127.0.0.1, com armazenamento local fornecido."""
    data_path = private_directory(data_dir)
    attributes = {"data_dir": data_path, "sync_config": sync_config}
    if catalog_url:
        from .catalog import CatalogConnection
        with Store(data_path) as store:
            attributes.update(catalog=CatalogConnection(catalog_url, store.farm_id), publish_catalog=publish_catalog)
    if photo_demo:
        from .gauge import load_calibration, read_photo
        source = private_directory(photo_demo)
        if source.stat().st_size > 8 * 1024 * 1024:
            raise ValueError("Foto de ensaio maior que 8 MiB.")
        photo = source.read_bytes()
        if not photo.startswith(b"\xff\xd8"):
            raise ValueError("A foto de ensaio deve ser JPEG.")
        gauge = load_calibration(calibration_demo or ROOT / "t1-gauge-demo.json")
        attributes["photo_bytes"] = photo
        attributes["photo_demo"] = {"calibration": gauge.as_dict(), "result": read_photo(source, gauge),
                                    "width": 480, "height": 640}
    handler = type("LocalHandler", (Handler,), attributes)
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    previous_signal = None
    if threading.current_thread() is threading.main_thread():
        def reconnected(_signum, _frame):
            if publish_catalog and handler.catalog:
                threading.Thread(target=background_boundary, daemon=True,
                                 args=(data_path, "reconectou", sync_config, handler.catalog)).start()
        previous_signal = signal.signal(signal.SIGUSR1, reconnected)
    try:
        print(f"Painel local em http://127.0.0.1:{port}/")
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if previous_signal is not None:
            signal.signal(signal.SIGUSR1, previous_signal)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Painel local do MilkMeter T1")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    serve(args.data_dir, args.port)


if __name__ == "__main__":
    main()
