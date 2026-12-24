"""O painel do MilkMeter em uso diário, com webcams, leitura do frasco e login lembrado.

A pessoa abre e fecha o ciclo de cada vaca. Ao terminar, o programa propõe os kg
lidos na foto e só vira registro o que ela confirmar.
Tudo é gravado no notebook. Só o cadastro de vacas novas vai ao Fazendados.
"""
import json
import logging
import math
import os
import shutil
import signal
import sqlite3
import subprocess
import threading
import urllib.request
from datetime import datetime
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from uuid import uuid4
from zoneinfo import ZoneInfo

from .catalog import _TOKEN, CatalogConnection, CatalogError, CatalogOffline, same_identity
from . import leitor
from .commissioning import STATIONS, configure
from .fotos import CameraWorker, write_photo
from .interface import Handler
from .storage import Store, private_directory, utc_now

TIMEZONE = "America/Sao_Paulo"
PRODUCTION = "https://fazendados-production.up.railway.app"
MAX_KG = 100


def today(zone=TIMEZONE):
    return datetime.now(ZoneInfo(zone)).date().isoformat()


# ---------- Ciclo conduzido pela pessoa ----------

def start_cycle(store, station, animal_id):
    at = utc_now()
    with store.transaction():
        if store.milking()["phase"] != "active":
            raise ValueError("Comece a ordenha primeiro.")
        store.station = station
        if store.state().get("cycle_id"):
            raise ValueError("Termine a vaca atual antes de começar outra.")
        if animal_id is not None and all(a["id"] != animal_id for a in store.animals()):
            raise ValueError("Esta vaca não está no cadastro.")
        if animal_id and any((other := store.state(s).get("cycle_id")) and store.cycle(other)["animal_id"] == animal_id
                             for s in STATIONS if s != station):
            raise ValueError("Esta vaca já está em outra teteira.")
        cycle_id = store.new_cycle(at)
        store.update_cycle(store.cycle(cycle_id), animal_id=animal_id, capture_source="manual",
                           assignment_source="operador" if animal_id else None)
        store.save_state(store.state() | {"cycle_id": cycle_id, "station_state": "medindo"})
    return {"ok": True, "cycle_id": cycle_id}


def _release(store, cycle):
    state = store.state(cycle["station"])
    if state.get("cycle_id") == cycle["id"]:
        store.save_state(state | {"cycle_id": None, "station_state": "ocioso", "needs_empty": True}, cycle["station"])


def finish_cycle(store, cycle_id, photo=None, reading=None):
    """Fecha o ciclo com a foto do instante e a leitura proposta, que ainda não é referência."""
    cycle = store.cycle(cycle_id)
    if cycle["ended_at"]:
        return {"ok": True}
    with store.transaction():
        cycle = store.cycle(cycle_id)
        if not cycle["ended_at"]:
            if reading:
                store.update_cycle(cycle, reading=reading)
            store.close_cycle(cycle_id, utc_now())
            _release(store, cycle)
    if photo:
        try:
            write_photo(store, photo[0], kind="leitura", station=cycle["station"], cycle_id=cycle_id, at=photo[2])
        except OSError:
            logging.warning("A foto da leitura não foi gravada; o registro da vaca está salvo.")
    return {"ok": True}


def discard_cycle(store, cycle_id):
    """Tira da lista uma ordenha iniciada por engano. O histórico continua no banco."""
    at = utc_now()
    with store.transaction():
        cycle = store.cycle(cycle_id)
        if cycle["session_id"] != store.session()["id"]:
            raise ValueError("Só dá para apagar registros da ordenha atual.")
        if cycle["state"] == "substituido":
            return {"ok": True}
        store.event("ciclo_descartado", at, {"animal_id": cycle["animal_id"], "referencia": cycle["reference"],
                                              "estado": cycle["state"]}, cycle_id)
        store.update_cycle(cycle, state="substituido", ended_at=cycle["ended_at"] or at,
                           revision=cycle["revision"] + 1, discarded=True)
        store.db.execute("UPDATE outbox SET status='substituido' WHERE farm_id=? AND cycle_id=?",
                         (store.farm_id, cycle_id))
        _release(store, cycle)
    return {"ok": True}


def record_reading(store, cycle_id, kg):
    if type(kg) not in (int, float) or not math.isfinite(kg) or not 0 <= kg <= MAX_KG:
        raise ValueError(f"Digite um valor entre 0 e {MAX_KG} kg.")
    if not store.cycle(cycle_id)["ended_at"]:
        raise ValueError("Termine a vaca antes de anotar o frasco.")
    return store.action("reference", {"cycle_id": cycle_id, "reference": round(kg, 1), "unit": "kg", "role": "operador"})


# ---------- Vaca nova, com ou sem internet ----------

def create_animal(store, name, tag, group_id):
    if any(value is not None and not isinstance(value, str) for value in (name, tag, group_id)):
        raise ValueError("Cadastro inválido.")
    name, tag = " ".join((name or "").split()), (tag or "").strip() or None
    if not name and not tag:
        raise ValueError("Escreva o nome ou o brinco.")
    if len(name) > 60 or len(tag or "") > 30:
        raise ValueError("Nome ou brinco muito comprido.")
    if group_id and all(g["id"] != group_id for g in store.cache().get("groups", [])):
        raise ValueError("Lote indisponível.")
    at = utc_now()
    with store.transaction():
        twin = next((a for a in store.animals() if same_identity(a, name, tag)), None)
        if twin:
            label = " · ".join(filter(None, [twin["name"], twin["tag"] and f"brinco {twin['tag']}"]))
            raise ValueError(f"Já existe: {label}. Use essa ou informe um brinco diferente.")
        animal_id = f"local-{uuid4()}"
        store.db.execute("INSERT INTO local_animals VALUES (?,?,?,?,?,?,?,NULL,NULL)",
                         (animal_id, store.farm_id, name or tag, tag, group_id or None, today(store.session()["timezone"]), at))
        store.event("animal_criado_local", at, {"animal_id": animal_id})
    return {"ok": True, "animal_id": animal_id}


def adopt_remote(store, local_id, remote_id):
    """Troca o ID provisório pelo do Fazendados em todos os ciclos já registrados."""
    with store.transaction():
        store.db.execute("UPDATE local_animals SET remote_id=?,error=NULL WHERE id=? AND farm_id=?",
                         (remote_id, local_id, store.farm_id))
        store.db.execute("""UPDATE cycles SET data=json_set(data,'$.animal_id',?)
                            WHERE farm_id=? AND json_extract(data,'$.animal_id')=?""",
                         (remote_id, store.farm_id, local_id))
        store.event("animal_enviado", utc_now(), {"local": local_id, "remoto": remote_id})


def current_id(store, animal_id):
    """A vaca nova pode ter subido ao Fazendados e trocado de ID enquanto a tela ainda usava o provisório."""
    row = store.db.execute("SELECT remote_id FROM local_animals WHERE id=? AND farm_id=? AND remote_id IS NOT NULL",
                           (animal_id, store.farm_id)).fetchone() if isinstance(animal_id, str) else None
    return row["remote_id"] if row else animal_id


def push_animals(store, catalog, *, retry=False):
    """Cadastra no Fazendados as vacas criadas aqui. Repetir é seguro."""
    sent = 0
    rows = store.db.execute(
        "SELECT * FROM local_animals WHERE farm_id=? AND remote_id IS NULL" + ("" if retry else " AND error IS NULL")
        + " ORDER BY created_at", (store.farm_id,)).fetchall()
    for row in rows:
        named = row["name"] if row["name"] != row["tag"] else None
        try:
            result = catalog.register(store, {"name": named, "tag": row["tag"], "groupId": row["group_id"],
                                              "date": row["date"]})
        except CatalogOffline:
            break
        except CatalogError as error:
            if not catalog.view(store)["connected"]:
                break  # A sessão expirou: não é defeito do cadastro.
            with store.transaction():
                store.db.execute("UPDATE local_animals SET error=? WHERE id=?", (str(error), row["id"]))
            continue
        adopt_remote(store, row["id"], result["animal"]["id"])
        sent += 1
    return sent


def configured(data_dir):
    """Falso também se o primeiro acesso foi interrompido antes de gravar a Fazenda."""
    path = data_dir / "t1.sqlite"
    if not path.is_file():
        return False
    db = sqlite3.connect(path, timeout=10)
    try:
        return db.execute("SELECT 1 FROM farm JOIN sessions ON sessions.farm_id=farm.id").fetchone() is not None
    except sqlite3.OperationalError as error:
        if "no such table" in str(error):
            return False
        raise
    finally:
        db.close()


class SavedLogin:
    """Token da sessão, para não pedir login a cada abertura. A senha nunca é gravada."""

    def __init__(self, data_dir, origin):
        self.path, self.origin = data_dir / "sessao.json", origin

    def load(self, farm_id):
        try:
            if self.path.stat().st_mode & 0o077:
                return None
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            token = saved["token"]
            valid = saved["origin"] == self.origin and saved["farm_id"] == farm_id and _TOKEN.fullmatch(token)
            return token if valid else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def save(self, farm_id, token):
        temporary = self.path.with_name(f".sessao-{uuid4().hex}.tmp")
        with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as stream:
            json.dump({"origin": self.origin, "farm_id": farm_id, "token": token}, stream)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(self.path)

    def forget(self):
        self.path.unlink(missing_ok=True)


class Desk:
    """Estado que vive só enquanto o programa está aberto: sessão do Fazendados e câmera."""

    def __init__(self, data_dir, url=PRODUCTION, *, device=None, opener=None):
        self.data_dir = private_directory(data_dir)
        farm_id = None
        if configured(self.data_dir):
            with Store(self.data_dir) as store:
                farm_id = store.farm_id
                if store.session()["mode"] != "camera":
                    raise ValueError("Esta pasta é de demonstração. Use outra para a ordenha.")
        self.catalog = CatalogConnection(url, farm_id, opener=opener)
        self.ready = farm_id is not None
        self.saved = SavedLogin(self.data_dir, self.catalog.origin)
        if self.ready:
            self.catalog._cookie = self.saved.load(farm_id)
        self.cameras = {station: CameraWorker(self.data_dir, station, device=device if station == "T1" else None)
                        for station in STATIONS}
        self.scales = {station: leitor.load(self.data_dir, station) for station in STATIONS}
        self.frozen, self.readings = {}, {}
        self.remote = threading.Lock()
        self.stopping = threading.Event()

    def login(self, username, password):
        with self.remote:
            bootstrap = self.catalog.open_farm(username, password)
            with Store(self.data_dir, self.catalog.farm_id) as store:
                store.ensure_session(TIMEZONE, utc_now(), mode="camera")
                store.import_snapshot(bootstrap)
            self.ready = True
            try:
                self.saved.save(self.catalog.farm_id, self.catalog._cookie)
            except OSError:
                logging.warning("O login vale até fechar o programa: não foi possível guardar a sessão.")
        self.push_soon(retry=True)
        return {"ok": True}

    def logout(self):
        """Esquece a conta neste notebook e, se houver rede, revoga a sessão no servidor."""
        with self.remote:
            try:
                if self.catalog._cookie:
                    self.catalog._request("POST", "/api/logout", {}, authenticated=True)
            except CatalogError:
                logging.info("Sessão esquecida aqui; sem rede para revogar no servidor.")
            self.catalog._cookie, self.catalog._connected = None, False
            self.saved.forget()
        return {"ok": True}

    def sync(self, *, refresh=False, retry=False):
        """Reconecta com a sessão guardada, atualiza a lista e envia vacas novas."""
        with self.remote:
            if not self.ready or not self.catalog._cookie:
                return
            try:
                with Store(self.data_dir) as store:
                    if refresh or not self.catalog._connected:
                        self.catalog.refresh(store)
                    push_animals(store, self.catalog, retry=retry)
            finally:
                if not self.catalog._cookie:  # O servidor recusou: vencida ou revogada.
                    self.saved.forget()

    def push_soon(self, retry=False):
        def work():
            try:
                self.sync(retry=retry)
            except Exception:
                logging.warning("Envio de vacas novas adiado.")
        threading.Thread(target=work, daemon=True).start()

    def background(self):
        turn = 0
        while True:
            try:
                self.sync(refresh=turn % 10 == 0)
            except Exception:
                logging.info("Fazendados indisponível; tudo segue neste notebook.")
            turn += 1
            if self.stopping.wait(30):
                return

    # ---------- câmera e leitura ----------

    def rotation(self, station):
        scale = self.scales[station]
        return scale.rotation if scale else 0

    def picture(self, station, rotation=None):
        frame = self.cameras[station].latest()
        return frame and leitor.rotate(frame[0], self.rotation(station) if rotation is None else rotation)

    def read(self, station):
        """Proposta de leitura das fotos mais novas. Nunca impede a pessoa de terminar a vaca."""
        scale, frames = self.scales[station], self.cameras[station].recent()
        if not scale or not frames:
            return None
        try:
            images = [leitor.decode(leitor.rotate(frame[0], scale.rotation)) for frame in frames]
            return leitor.read(images, scale) | {"at": frames[-1][2]}
        except Exception:
            logging.exception("Leitura %s", station)
            return None

    def reader(self):
        """Leitura ao vivo enquanto há vaca na teteira."""
        while not self.stopping.wait(2):
            for station in STATIONS:
                try:
                    if not self.scales[station] or not self.cameras[station].latest():
                        self.readings.pop(station, None)
                        continue
                    with Store(self.data_dir) as store:
                        active = store.state(station).get("cycle_id")
                    if active:
                        self.readings[station] = self.read(station)
                    else:
                        self.readings.pop(station, None)
                except Exception:
                    logging.exception("Leitura ao vivo %s", station)

    def freeze(self, station, rotation):
        """Congela uma foto para a pessoa marcar a régua sem a imagem mudar embaixo do dedo."""
        if rotation not in leitor.ROTATIONS:
            raise ValueError("Giro da câmera inválido.")
        picture = self.picture(station, rotation)
        if not picture:
            raise ValueError("A câmera ainda não enviou imagem. Espere alguns segundos.")
        self.frozen[station] = picture, rotation
        return {"ok": True}

    def mark_scale(self, station, fields, *, save):
        if station not in self.frozen:
            raise ValueError("Tire a foto da régua de novo.")
        picture, rotation = self.frozen[station]
        image = leitor.decode(picture)
        scale = leitor.Scale.parse({"marks": fields.get("marks"), "center": fields.get("center"),
                                    "device_id": self.cameras[station].device_id, "rotation": rotation}, image)
        if save:
            leitor.save(self.data_dir, station, scale, picture)
            self.scales[station] = scale
            with Store(self.data_dir) as store, store.transaction():
                store.event("regua_marcada", utc_now(), {"posto": station} | scale.as_dict())
        return {"ok": True, "reading": leitor.read([image], scale)}

    def finish(self, station_cycle):
        with Store(self.data_dir) as store:
            cycle = store.cycle(station_cycle)
        station = cycle["station"]
        frame, reading = self.cameras[station].latest(), None
        if not cycle["ended_at"]:
            reading = self.read(station)
        photo = frame and (leitor.rotate(frame[0], self.rotation(station)), frame[1], frame[2])
        with Store(self.data_dir) as store:
            return finish_cycle(store, station_cycle, photo, reading) | {"cycle": store.cycle(station_cycle)}

    # ---------- o que a tela mostra ----------

    def view(self):
        base = {"live_catalog": {"can_connect": True, "can_register": self.ready, "connected": self.catalog._connected,
                                 "farm_name": None},
                "photo_demo": None, "sync_configured": False,
                "desk": {"ready": self.ready, "signed_in": bool(self.catalog._cookie), "today": today(), "stations": {}}}
        if not self.ready:
            return base
        with Store(self.data_dir) as store:
            state = store.snapshot() | {key: base[key] for key in ("photo_demo", "sync_configured")}
            waiting = store.db.execute("""SELECT COUNT(*) AS total, COUNT(error) AS failed FROM local_animals
                                          WHERE farm_id=? AND remote_id IS NULL""", (store.farm_id,)).fetchone()
            state["live_catalog"] = base["live_catalog"] | {"farm_name": store.cache().get("farm_name")}
        state["desk"] = base["desk"] | {"pending_animals": waiting["total"], "failed_animals": waiting["failed"]}
        for row in state["stations"]:
            station = row["station"]
            camera = self.cameras[station]
            frame = camera.latest()
            row["last_frame_at"] = frame and frame[2]
            row["reading"] = self.readings.get(station) if row["active"] else None
            scale = self.scales[station]
            state["desk"]["stations"][station] = {"camera": camera.status, "fixed": bool(camera.fixed_device),
                                                  "scaled": scale is not None, "rotation": self.rotation(station)}
        return state

    def bind_cameras(self, bindings):
        with Store(self.data_dir) as store, store.transaction():
            result = configure(store, bindings, demo=False, at=utc_now(), during_milking=True)
        for station, device in bindings.items():
            if device:
                self.cameras[station].aim()
        return result


class OperatorHandler(Handler):
    desk = None

    def do_GET(self):
        url = urlparse(self.path)
        query = {key: values[0] for key, values in parse_qs(url.query).items()}
        if not self.local_host() or url.path not in ("/api/state", "/preview.png", "/congelada.jpg", "/foto.jpg"):
            return super().do_GET()
        try:
            if url.path == "/api/state":
                return self.send_json(200, self.desk.view())
            station = query.get("station", "T1")
            if station not in STATIONS:
                raise ValueError("Teteira inválida.")
            if url.path == "/preview.png":
                rotation = int(query["rotation"]) if query.get("rotation") in ("0", "90", "180", "270") else None
                data = self.desk.picture(station, rotation)
            elif url.path == "/congelada.jpg":
                data = self.desk.frozen.get(station, (None,))[0]
            else:
                with Store(self.data_dir) as store:
                    row = store.db.execute(
                        "SELECT path FROM photos WHERE farm_id=? AND cycle_id=? AND kind='leitura' ORDER BY id DESC LIMIT 1",
                        (store.farm_id, query.get("cycle"))).fetchone()
                    path = (store.data_dir / row["path"]).resolve() if row else None
                    inside = path and path.is_relative_to(store.data_dir / "fotos") and path.is_file()
                data = path.read_bytes() if inside else None
            if data:
                return self.send_bytes(200, data, "image/jpeg")
            self.send_json(404, {"error": "sem_imagem"})
        except sqlite3.OperationalError:
            self.send_json(503, {"error": "banco_ocupado"})
        except (ValueError, OSError) as error:
            self.send_json(503, {"error": "indisponivel", "detail": str(error)})

    def dispatch(self, kind, fields):
        desk = self.desk
        if kind == "connect_catalog":
            return desk.login(fields.get("username"), fields.get("password"))
        if not desk.ready:
            raise ValueError("Entre no Fazendados para começar.")
        station, cycle = fields.get("station", "T1"), fields.get("cycle_id")
        if station not in STATIONS:
            raise ValueError("Teteira inválida.")
        if kind == "logout":
            return desk.logout()
        if kind == "refresh_catalog":
            desk.sync(refresh=True, retry=True)
            return {"ok": True}
        if kind == "aim":
            desk.cameras[station].aim()
            return {"ok": True}
        if kind == "camera_bindings":
            return desk.bind_cameras(fields.get("bindings"))
        if kind == "freeze":
            return desk.freeze(station, fields.get("rotation", 0))
        if kind in ("scale_try", "scale_save"):
            return desk.mark_scale(station, fields, save=kind == "scale_save")
        if kind in ("finish_cycle", "discard_cycle", "reading") and not isinstance(cycle, str):
            raise ValueError("Escolha um registro.")
        if kind == "finish_cycle":
            return desk.finish(cycle)
        with Store(self.data_dir) as store:
            if "animal_id" in fields:
                fields = fields | {"animal_id": current_id(store, fields["animal_id"])}
            if kind == "start_cycle":
                return start_cycle(store, station, fields.get("animal_id"))
            if kind == "register_animal":
                name, tag = fields.get("name"), fields.get("tag")
                if tag is None and isinstance(name, str) and name.strip().isdigit():
                    name, tag = None, name  # Só números digitados na busca: é o brinco.
                result = create_animal(store, name, tag, fields.get("group_id"))
                if isinstance(cycle, str):
                    store.action("identify", {"cycle_id": cycle, "animal_id": result["animal_id"], "role": fields.get("role")})
                desk.push_soon()
                return result
            if kind == "discard_cycle":
                return discard_cycle(store, cycle)
            if kind == "reading":
                return record_reading(store, cycle, fields.get("kg"))
            if kind == "milking_end" and store.any_active():
                raise ValueError("Termine a vaca que está na teteira antes de encerrar.")
        return super().dispatch(kind, fields)


def open_window(port, data_dir, *, wait):
    browser = shutil.which("chromium") or shutil.which("google-chrome")
    if not browser:
        print(f"Abra http://127.0.0.1:{port}/ no navegador.")
        return None
    args = [browser, f"--app=http://127.0.0.1:{port}/", "--start-fullscreen", "--no-first-run",
            "--no-default-browser-check", "--password-store=basic", "--disable-features=Translate",
            f"--user-data-dir={Path(data_dir) / 'navegador'}"]
    process = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=not wait)
    return process if wait else None


def serve(data_dir, port=8790, url=PRODUCTION, *, window=False, device=None):
    data_dir = private_directory(data_dir)
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1) as response:
            running = json.load(response).get("ok")
    except (OSError, ValueError):
        running = False
    if running:  # Segundo clique no atalho: só traz a janela de volta.
        if window:
            open_window(port, data_dir, wait=False)
        print(f"O MilkMeter já está aberto em http://127.0.0.1:{port}/")
        return
    data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    desk = Desk(data_dir, url, device=device)
    handler = type("LocalOperator", (OperatorHandler,), {"data_dir": data_dir, "desk": desk})
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    server.daemon_threads = True
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, signal.default_int_handler)
    for camera in desk.cameras.values():
        camera.start()
    threading.Thread(target=desk.reader, daemon=True).start()
    threading.Thread(target=desk.background, daemon=True).start()
    print(f"MilkMeter em http://127.0.0.1:{port}/")
    try:
        if window:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            process = open_window(port, data_dir, wait=True)
            process.wait() if process else threading.Event().wait()
        else:
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        desk.stopping.set()
        for camera in desk.cameras.values():
            camera.stopping.set()
        for camera in desk.cameras.values():
            camera.stop()
        server.server_close()
