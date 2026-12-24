"""Persistência da Captura em sombra. Nenhuma dependência do backend."""
import csv
import fcntl
import json
import math
import os
import sqlite3
import shutil
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo
from .commissioning import STATIONS, configure, saved_bindings, setup_snapshot
from .conversion import accepted_conversion
from .pastures import pasture_context, project_pastures

SCHEMA = """
CREATE TABLE IF NOT EXISTS farm (id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS cache (farm_id TEXT PRIMARY KEY REFERENCES farm, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY, farm_id TEXT NOT NULL REFERENCES farm, timezone TEXT NOT NULL,
    date TEXT NOT NULL, shift TEXT, group_id TEXT, remote_session_id TEXT, mode TEXT NOT NULL,
    started_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS session_context (
    session_id TEXT PRIMARY KEY REFERENCES sessions, farm_id TEXT NOT NULL REFERENCES farm,
    plan TEXT NOT NULL, first_group_id TEXT, second_group_id TEXT
);
CREATE TABLE IF NOT EXISTS session_origins (
    session_id TEXT NOT NULL REFERENCES sessions, farm_id TEXT NOT NULL REFERENCES farm,
    slot TEXT NOT NULL, pasture_id TEXT NOT NULL, group_id TEXT,
    PRIMARY KEY(session_id, slot)
);
CREATE TABLE IF NOT EXISTS cycles (
    id TEXT PRIMARY KEY, farm_id TEXT NOT NULL REFERENCES farm, session_id TEXT NOT NULL REFERENCES sessions,
    state TEXT NOT NULL, started_at TEXT NOT NULL, ended_at TEXT, revision INTEGER NOT NULL,
    data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS cycle_session ON cycles(session_id, started_at);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY, farm_id TEXT NOT NULL REFERENCES farm, session_id TEXT NOT NULL REFERENCES sessions,
    at TEXT NOT NULL, cycle_id TEXT REFERENCES cycles, kind TEXT NOT NULL, data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS detector (
    session_id TEXT PRIMARY KEY REFERENCES sessions, farm_id TEXT NOT NULL REFERENCES farm, data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS station_state (
    session_id TEXT NOT NULL REFERENCES sessions, farm_id TEXT NOT NULL REFERENCES farm,
    station TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY(session_id, station)
);
CREATE TABLE IF NOT EXISTS milking_runs (
    session_id TEXT PRIMARY KEY REFERENCES sessions, farm_id TEXT NOT NULL REFERENCES farm,
    opened_at TEXT NOT NULL, closed_at TEXT, start_network TEXT, end_network TEXT
);
CREATE TABLE IF NOT EXISTS camera_bindings (
    farm_id TEXT NOT NULL REFERENCES farm, simulated INTEGER NOT NULL, station TEXT NOT NULL,
    device_id TEXT NOT NULL, device TEXT, label TEXT NOT NULL, configured_at TEXT NOT NULL,
    PRIMARY KEY(farm_id, simulated, station), UNIQUE(farm_id, simulated, device_id)
);
CREATE TABLE IF NOT EXISTS outbox (
    farm_id TEXT NOT NULL REFERENCES farm, cycle_id TEXT NOT NULL REFERENCES cycles, revision INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'sombra', error TEXT, PRIMARY KEY(farm_id, cycle_id, revision)
);
CREATE TABLE IF NOT EXISTS local_animals (
    id TEXT PRIMARY KEY, farm_id TEXT NOT NULL REFERENCES farm, name TEXT NOT NULL, tag TEXT,
    group_id TEXT, date TEXT NOT NULL, created_at TEXT NOT NULL, remote_id TEXT, error TEXT
);
CREATE TABLE IF NOT EXISTS photos (
    id INTEGER PRIMARY KEY, farm_id TEXT NOT NULL REFERENCES farm, session_id TEXT NOT NULL REFERENCES sessions,
    cycle_id TEXT REFERENCES cycles, station TEXT NOT NULL, kind TEXT NOT NULL, at TEXT NOT NULL, path TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS photo_cycle ON photos(cycle_id, kind);
"""

def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")

def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))

def private_directory(path):
    path = Path(path).expanduser().resolve()
    if any((parent / ".git").exists() for parent in (path, *path.parents)):
        raise ValueError("Use uma pasta de dados fora de qualquer checkout Git.")
    return path

class Store:
    def __init__(self, data_dir, farm_id=None, *, station="T1"):
        if station not in STATIONS:
            raise ValueError("Posto inválido.")
        self.station = station
        self.data_dir = private_directory(data_dir)
        if farm_id is None and not (self.data_dir / "t1.sqlite").is_file():
            raise ValueError("Inicie a captura ou o replay para preparar a pasta.")
        self.data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.data_dir.stat().st_mode & 0o077:
            raise ValueError("A pasta de dados deve ser privada (chmod 700).")
        self.db = sqlite3.connect(self.data_dir / "t1.sqlite", timeout=10, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        try:
            with (self.data_dir / "schema.lock").open("a") as setup_lock:
                fcntl.flock(setup_lock, fcntl.LOCK_EX)
                if self.db.execute("PRAGMA journal_mode").fetchone()[0] != "wal":
                    self.db.execute("PRAGMA journal_mode=WAL")
                self.db.execute("PRAGMA synchronous=FULL")
                self.db.execute("PRAGMA foreign_keys=ON")
                if self.db.execute(
                    """SELECT COUNT(*) FROM sqlite_master WHERE type='table'
                       AND name IN ('milking_runs','camera_bindings','local_animals','photos')"""
                ).fetchone()[0] != 4:
                    self.db.executescript(SCHEMA)
                    self.db.execute("""INSERT OR IGNORE INTO station_state
                                       SELECT session_id,farm_id,'T1',data FROM detector""")
                current = self.db.execute("SELECT id FROM farm").fetchone()
                if current is None:
                    if not isinstance(farm_id, str) or not farm_id.strip():
                        raise ValueError("Aguarde a configuração inicial da Fazenda.")
                    self.db.execute("INSERT INTO farm VALUES (?)", (farm_id,))
                elif farm_id is not None and current["id"] != farm_id:
                    raise ValueError("A pasta de dados pertence a outra Fazenda.")
                self.farm_id = current["id"] if current else farm_id
        except BaseException:
            self.db.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.db.close()

    @contextmanager
    def transaction(self, *, read_only=False):
        self.db.execute("BEGIN" if read_only else "BEGIN IMMEDIATE")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def cache(self):
        row = self.db.execute("SELECT data FROM cache WHERE farm_id=?", (self.farm_id,)).fetchone()
        return json.loads(row["data"]) if row else {}

    def animals(self):
        """Cadastro em cache mais os Animais criados aqui que ainda não chegaram ao Fazendados."""
        local = [{"id": row["id"], "name": row["name"], "tag": row["tag"], "local": True}
                 for row in self.db.execute(
                     "SELECT id,name,tag FROM local_animals WHERE farm_id=? AND remote_id IS NULL ORDER BY created_at",
                     (self.farm_id,))]
        return [*self.cache().get("animals", []), *local]

    def import_snapshot(self, snapshot):
        """Projeção do snapshot autorizado de /api/bootstrap, com escopo pré-configurado."""
        if not isinstance(snapshot, dict):
            raise ValueError("Snapshot inválido.")
        if "authenticated" in snapshot:
            if snapshot["authenticated"] is not True or not isinstance(snapshot.get("state"), dict):
                raise ValueError("Snapshot sem sessão autenticada.")
            snapshot = snapshot["state"]
        farm = snapshot.get("farm")
        if not isinstance(farm, dict) or farm.get("id") != self.farm_id:
            raise ValueError("O snapshot precisa pertencer à Fazenda configurada.")

        def project(collection, fields, allowed=lambda _: True):
            rows = snapshot.get(collection, [])
            if not isinstance(rows, list):
                raise ValueError("Coleção inválida no snapshot.")
            if any(not isinstance(row, dict) or row.get("farmId", self.farm_id) != self.farm_id for row in rows):
                raise ValueError("O snapshot contém registros fora da Fazenda configurada.")
            return [{key: row.get(key) for key in fields} for row in rows if allowed(row)]

        cache = {
            "farm_name": farm.get("name"),
            "farm_boundary": (snapshot.get("farmBoundary") or {}).get("polygon"),
            "animals": project("animals", ("id", "name", "tag"), lambda row: row["status"] == "ativo"),
            "groups": project("groups", ("id", "name", "milkingsPerDay")),
            "sessions": project("sessions", ("id", "date", "groupId", "shift", "status")),
            "imported_at": utc_now(),
            **project_pastures(snapshot, self.farm_id),
        }
        with self.transaction():
            self.db.execute("INSERT OR REPLACE INTO cache VALUES (?,?)", (self.farm_id, encode(cache)))

    def session(self):
        row = self.db.execute(
            """SELECT s.*, c.plan, c.first_group_id, c.second_group_id FROM sessions s
               LEFT JOIN session_context c ON c.session_id=s.id AND c.farm_id=s.farm_id
               WHERE s.farm_id=? ORDER BY s.rowid DESC LIMIT 1""", (self.farm_id,)
        ).fetchone()
        return dict(row) if row else None

    def ensure_session(self, timezone_name, at, *, mode, group_id=None, shift=None, operational_date=None, new=False):
        zone = ZoneInfo(timezone_name)
        day = date.fromisoformat(operational_date).isoformat() if operational_date else (
            datetime.fromisoformat(at).astimezone(zone).date().isoformat()
        )
        with self.transaction():
            current = self.session()
            if current and not new and current["mode"] == mode:
                requested = {"timezone": timezone_name, "group_id": group_id, "shift": shift, "date": operational_date}
                if any(value is not None and current[key] != value for key, value in requested.items()):
                    raise ValueError("Contexto diferente. Abra outra sessão fora da ordenha com --nova-sessao.")
                return current
            if current:
                self.close_stations(at, "sessao_interrompida")
                self.db.execute("UPDATE milking_runs SET closed_at=? WHERE session_id=? AND closed_at IS NULL",
                                (at, current["id"]))
            cache = self.cache()
            group = next((row for row in cache.get("groups", []) if row["id"] == group_id), None)
            if shift is None and group and group["milkingsPerDay"] == 1:
                shift = "unica"
            candidates = [
                row for row in cache.get("sessions", [])
                if group_id is not None and row["groupId"] == group_id and row["date"] == day and row["shift"] == shift
            ]
            remote = candidates[0]["id"] if len(candidates) == 1 else None
            return self.create_session(at, timezone_name, day, mode, shift, group_id, remote)

    def create_session(self, at, timezone_name, day, mode, shift=None, group_id=None, remote=None):
        self.db.execute("INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?,?)",
                        (str(uuid4()), self.farm_id, timezone_name, day, shift, group_id, remote, mode, at))
        self.event("sessao_local", at, {"modo": mode, "sombra": True})
        return self.session()

    def event(self, kind, at, data=None, cycle_id=None):
        session_id = self.cycle(cycle_id)["session_id"] if cycle_id else self.session()["id"]
        cursor = self.db.execute(
            "INSERT INTO events(farm_id,session_id,at,cycle_id,kind,data) VALUES (?,?,?,?,?,?)",
            (self.farm_id, session_id, at, cycle_id, kind, encode(data or {})),
        )
        return cursor.lastrowid

    def state(self, station=None):
        session = self.session()
        if not session:
            return {}
        row = self.db.execute(
            "SELECT data FROM station_state WHERE session_id=? AND farm_id=? AND station=?",
            (session["id"], self.farm_id, station or self.station),
        ).fetchone()
        return json.loads(row["data"]) if row else {}

    def save_state(self, state, station=None):
        self.db.execute("INSERT OR REPLACE INTO station_state VALUES (?,?,?,?)",
                        (self.session()["id"], self.farm_id, station or self.station, encode(state)))

    def any_active(self):
        return any(self.state(station).get("cycle_id") for station in STATIONS)

    def close_stations(self, at, reason):
        for station in STATIONS:
            state = self.state(station)
            if state.get("cycle_id"):
                self.close_cycle(state["cycle_id"], at, reason=reason, evidence=state.get("evidence"))
                state.update(cycle_id=None, needs_empty=True)
                self.save_state(state, station)
            self.close_gaps(at, station)

    def milking(self):
        session = self.session()
        run = self.db.execute("SELECT * FROM milking_runs WHERE session_id=? AND farm_id=?",
                              (session["id"], self.farm_id)).fetchone() if session else None
        phase = "setup" if not run else "closed" if run["closed_at"] else "active"
        counts = dict(self.db.execute(
            "SELECT status,COUNT(*) FROM outbox WHERE farm_id=? AND status!='substituido' GROUP BY status",
            (self.farm_id,),
        ).fetchall())
        return (dict(run) if run else {}) | {"phase": phase, "sync_counts": counts}

    def is_closed(self):
        session = self.session()
        return session is not None and self.db.execute(
            "SELECT 1 FROM milking_runs WHERE session_id=? AND closed_at IS NOT NULL", (session["id"],)
        ).fetchone() is not None

    def milking_action(self, kind, session, at):
        run = self.milking()
        phase = run["phase"]
        if kind == "milking_prepare":
            if phase == "closed":
                day = datetime.fromisoformat(at).astimezone(ZoneInfo(session["timezone"])).date().isoformat()
                self.create_session(at, session["timezone"], day, session["mode"])
            return {"ok": True}
        if kind == "milking_start" and phase == "setup":
            self.db.execute("INSERT INTO milking_runs VALUES (?,?,?,NULL,'pendente',NULL)",
                            (session["id"], self.farm_id, at))
            self.event("ordenha_aberta", at)
            return {"ok": True, "boundary": "inicio"}
        if kind == "milking_end" and phase != "closed":
            if phase == "setup":  # A sessão existia mesmo sem abrir o navegador.
                self.db.execute("INSERT INTO milking_runs VALUES (?,?,?,NULL,NULL,NULL)",
                                (session["id"], self.farm_id, session["started_at"]))
            self.close_stations(at, "sessao_interrompida")
            self.db.execute("UPDATE milking_runs SET closed_at=?,end_network='pendente' WHERE session_id=?",
                            (at, session["id"]))
            self.event("ordenha_encerrada", at)
            return {"ok": True, "boundary": "fim"}
        if kind == "milking_send" and phase == "closed":
            return {"ok": True, "boundary": "reconectou"}
        return {"ok": True}

    @staticmethod
    def _cycle(row):
        data = dict(row)
        data.update(json.loads(data.pop("data")))
        return data

    def cycle(self, cycle_id):
        row = self.db.execute("SELECT * FROM cycles WHERE id=? AND farm_id=?", (cycle_id, self.farm_id)).fetchone()
        if not row:
            raise ValueError("Ciclo local indisponível.")
        return self._cycle(row)

    def new_cycle(self, at, *, reasons=(), evidence=(), applied_at=None):
        cycle_id = str(uuid4())
        station_state = self.state()
        position = station_state.get("position", {})
        line = self.line()
        # A preselection is a one-shot, explicit operator assignment.  It is
        # consumed here (at the actual rise), never inferred from a previous
        # cycle or silently retargeted after a close.
        pending = station_state.get("pending_animal_id")
        data = dict(station=self.station, capture_device_id=saved_bindings(self).get(self.station, {}).get("device_id"), side=position.get("side"), position=position.get("position"),
                    animal_id=pending, assignment_source="operador_preselecionado" if pending else None,
                    physical_line=line["value"] if line["source"] == "informada" else None,
                    line_hint=line["value"] if line["source"] == "prevista" else None,
                    reference=None, unit=None, reading=None, reasons=list(reasons), evidence=list(evidence),
                    review=None, detector_version="t1-ocupacao-v1", saved_at=None)
        self.db.execute("INSERT INTO cycles VALUES (?,?,?,'medindo',?,NULL,0,?)",
                        (cycle_id, self.farm_id, self.session()["id"], at, encode(data)))
        if pending:
            station_state.pop("pending_animal_id", None)
            station_state.pop("pending_at", None)
            station_state.pop("pending_expected_idle", None)
            station_state["assignment_consumed_at"] = applied_at or at
            self.save_state(station_state)
        self.event("ciclo_aberto", applied_at or at, {"inicio": at}, cycle_id)
        return cycle_id

    def update_cycle(self, cycle, **changes):
        keys = ("id", "farm_id", "session_id", "state", "started_at", "ended_at", "revision")
        cycle.update(changes)
        self.db.execute("UPDATE cycles SET state=?,ended_at=?,revision=?,data=? WHERE farm_id=? AND id=?",
                        (cycle["state"], cycle["ended_at"], cycle["revision"],
                         encode({key: value for key, value in cycle.items() if key not in keys}),
                         self.farm_id, cycle["id"]))

    def enqueue(self, cycle):
        self.db.execute("UPDATE outbox SET status='substituido' WHERE farm_id=? AND cycle_id=? AND revision<?",
                        (self.farm_id, cycle["id"], cycle["revision"]))
        self.db.execute("INSERT INTO outbox(farm_id,cycle_id,revision) VALUES (?,?,?)",
                        (self.farm_id, cycle["id"], cycle["revision"]))

    def close_cycle(self, cycle_id, at, *, reason=None, evidence=None, saved_at=None):
        cycle = self.cycle(cycle_id)
        reasons = list(cycle["reasons"])
        if reason and reason not in reasons:
            reasons.append(reason)
        demo_reading = self.session()["mode"] == "demo" and (cycle.get("reading") or {}).get("unit") == "L"
        for missing, value in (("sem_identificacao", cycle["animal_id"]),
                               ("sem_leitura", cycle["reading"] if demo_reading else cycle["reference"])):
            if value is None and missing not in reasons:
                reasons.append(missing)
        self.update_cycle(cycle, state="revisar" if reasons else "salvo", ended_at=at, reasons=reasons,
                          revision=cycle["revision"] + 1, saved_at=saved_at or at,
                          evidence=cycle["evidence"] if evidence is None else evidence)
        self.event("ciclo_salvo", saved_at or at, {"motivos": reasons}, cycle_id)
        # A provisional litre value is useful to exercise the demo only.  It
        # is deliberately excluded from the outbox and can never reach the
        # remote system as a fact.
        session = self.session()
        reading = cycle.get("reading") if isinstance(cycle.get("reading"), dict) else {}
        demo_litre = session and session["mode"] == "demo" and reading.get("unit") == "L" \
            and reading.get("status") == "provisorio"
        if session and session["mode"] != "demo" and not demo_litre:
            self.enqueue(cycle)

    def open_gap(self, at, reason, evidence=None):
        row = self.db.execute(
            """SELECT id,kind FROM events WHERE session_id=? AND kind IN ('lacuna_aberta','lacuna_fechada')
               AND COALESCE(json_extract(data, '$.posto'),'T1')=?
               AND json_extract(data, '$.motivo')=? ORDER BY id DESC LIMIT 1""",
            (self.session()["id"], self.station, reason),
        ).fetchone()
        if not row or row["kind"] == "lacuna_fechada":
            self.event("lacuna_aberta", at, {"motivo": reason, "evidencia": evidence, "posto": self.station})

    def close_gaps(self, at, station=None):
        station = station or self.station
        rows = self.db.execute(
            """SELECT json_extract(data, '$.motivo') AS reason,
               SUM(CASE kind WHEN 'lacuna_aberta' THEN 1 ELSE -1 END) AS opened
               FROM events WHERE session_id=? AND kind IN ('lacuna_aberta','lacuna_fechada')
               AND COALESCE(json_extract(data,'$.posto'),'T1')=?
               GROUP BY reason HAVING opened > 0""", (self.session()["id"], station)
        )
        for row in rows:
            self.event("lacuna_fechada", at, {"motivo": row["reason"], "posto": station})

    def action(self, kind, payload):
        if not isinstance(payload, dict):
            raise ValueError("Dados de revisão inválidos.")
        at = utc_now()
        with self.transaction():
            session = self.session()
            if not session:
                raise ValueError("Nenhuma sessão local.")
            if kind == "camera_bindings":
                return configure(self, payload.get("bindings"), demo=session["mode"] == "demo", at=at)
            if kind in ("milking_prepare", "milking_start", "milking_end", "milking_send"):
                return self.milking_action(kind, session, at)
            if kind == "session_context":
                return self.set_session_context(session, payload, at)
            if kind == "pasture_origin":
                return self.set_pasture_origin(session, payload, at)
            if kind == "lot_accept":
                hint = next((hint for hint in self.lot_hints(session)
                             if hint["animal_id"] == payload.get("animal_id")), None)
                if not hint:
                    raise ValueError("A sugestão precisa de duas observações válidas.")
                if hint["state"] != "aceito_sombra":
                    self.event("lote_aceito_sombra", at, hint)
                return {"ok": True}
            if kind == "activity":
                role = payload.get("role")
                actions, seconds = payload.get("actions", 0), payload.get("seconds", 0)
                if role not in ("operador", "observador", "revisor", "operator", "observer", "reviewer") or (
                    type(actions) is not int or not 0 <= actions <= 1000
                    or type(seconds) not in (int, float) or not 0 <= seconds <= 3600
                ):
                    raise ValueError("Métrica inválida.")
                role = {"operator": "operador", "observer": "observador", "reviewer": "revisor"}.get(role, role)
                self.event("atividade", at, {"role": role, "actions": actions, "seconds": seconds})
                return {"ok": True}
            station = payload.get("station", self.station)
            if station not in STATIONS:
                raise ValueError("Posto inválido.")
            state = self.state(station)
            if kind == "line":
                state = self.state("T1")
                value = payload.get("value")
                if value not in ("cima", "baixo", None):
                    raise ValueError("Selecione uma linha física.")
                if value is None:
                    state.pop("line_marker", None)
                else:
                    state["line_marker"] = {"value": value, "at": at, "count": self.line()["count"]}
                self.save_state(state, "T1")
                self.event("linha_informada", at, {"value": value})
                return {"ok": True}
            if kind == "contingency":
                # Marca a referência temporal para revisão do vídeo contínuo.
                self.event("marca_contingencia", at, cycle_id=state.get("cycle_id"))
                return {"ok": True}
            # Preselection never creates a cycle and never interrupts capture.
            # It is accepted only with an explicit idle assertion from the
            # operator; otherwise the UI can continue without a blocking error.
            if kind == "identify" and not payload.get("cycle_id"):
                animal_id = payload.get("animal_id")
                if payload.get("expected_idle") is not True or state.get("cycle_id"):
                    return {"ok": False, "reason": "posto_nao_ocioso"}
                if "expected_latest" in payload:
                    latest_row = self.db.execute(
                        """SELECT id FROM cycles WHERE farm_id=? AND session_id=?
                           AND json_extract(data,'$.station')=? AND ended_at IS NOT NULL
                           AND state!='substituido' ORDER BY rowid DESC LIMIT 1""",
                        (self.farm_id, session["id"], station),
                    ).fetchone()
                    if payload["expected_latest"] != (latest_row["id"] if latest_row else None):
                        return {"ok": False, "reason": "preselecao_desatualizada"}
                if animal_id is not None and not any(a["id"] == animal_id for a in self.animals()):
                    return {"ok": False, "reason": "animal_ativo_indisponivel"}
                # A cow already assigned to another active station is not
                # moved.  The current station keeps capturing anonymously.
                if animal_id and any(
                    self.state(other).get("cycle_id") and
                    self.cycle(self.state(other)["cycle_id"]).get("animal_id") == animal_id
                    for other in STATIONS if other != station
                ):
                    return {"ok": False, "reason": "animal_em_uso"}
                if animal_id is None:
                    for key in ("pending_animal_id", "pending_at", "pending_expected_idle"):
                        state.pop(key, None)
                    self.save_state(state, station)
                    self.event("preselecao_cancelada", at, {"posto": station})
                    return {"ok": True, "cancelada": True}
                state.update(pending_animal_id=animal_id, pending_at=at, pending_expected_idle=True,
                             pending_source="operador")
                self.save_state(state, station)
                self.event("animal_preselecionado", at, {"posto": station, "animal_id": animal_id})
                return {"ok": True, "pending_animal_id": animal_id}
            if kind == "undo" and not payload.get("cycle_id"):
                for key in ("pending_animal_id", "pending_at", "pending_expected_idle", "pending_source"):
                    state.pop(key, None)
                self.save_state(state, station)
                self.event("preselecao_desfeita", at, {"posto": station})
                return {"ok": True}
            cycle_id = payload.get("cycle_id")
            if kind == "position" and not cycle_id:
                state["position"] = self._position(payload)
                self.save_state(state, station)
                self.event("posicao_posto", at, state["position"])
                return {"ok": True}
            if not isinstance(cycle_id, str):
                raise ValueError("Selecione um ciclo local.")
            cycle = self.cycle(cycle_id)
            if cycle["state"] == "substituido":
                raise ValueError("Use os ciclos resultantes da segmentação.")
            if self.db.execute(
                """SELECT 1 FROM outbox WHERE farm_id=? AND cycle_id=? AND revision=?
                   AND status IN ('enviando','retentar')""", (self.farm_id, cycle_id, cycle["revision"])
            ).fetchone():
                raise ValueError("Aguarde a confirmação do envio deste ciclo antes de editar a versão.")
            if kind in ("merge", "split"):
                if cycle["session_id"] != session["id"]:
                    raise ValueError("Use a sessão atual para revisar limites.")
                return self.resegment(kind, cycle, payload, at)
            before = {key: cycle[key] for key in ("animal_id", "side", "position", "reference", "unit", "review", "state", "reasons")}
            before["conversion"] = cycle.get("conversion")
            changes = {}
            if kind == "identify":
                animal_id = payload.get("animal_id")
                if animal_id is not None and not any(a["id"] == animal_id for a in self.animals()):
                    raise ValueError("Animal ativo indisponível no cache local.")
                changes["animal_id"] = animal_id
            elif kind == "position":
                changes = self._position(payload)
            elif kind == "reference":
                value, unit = payload.get("reference"), payload.get("unit")
                if (value is not None and (type(value) not in (int, float) or not math.isfinite(value) or value < 0)
                    or unit not in (None, "", "kg", "L", "l") or value is not None and not unit):
                    raise ValueError("Informe a referência na unidade impressa.")
                changes = {"reference": value, "unit": "L" if unit == "l" else unit or None,
                           "reference_source": "operador" if value is not None else None,
                           "reference_at": at if value is not None else None}
            elif kind in ("skip", "accept"):
                if cycle["ended_at"] is None:
                    raise ValueError("Ciclo ainda em andamento.")
                if kind == "accept" and (cycle["animal_id"] is None or cycle["reference"] is None):
                    raise ValueError("O ciclo segue pendente de identidade ou referência.")
                changes["review"] = "aceito_sombra" if kind == "accept" else "adiado"
                changes["conversion"] = accepted_conversion(self, cycle) if kind == "accept" and session["mode"] == "camera" else None
            elif kind == "undo":
                row = self.db.execute(
                    """SELECT data FROM events WHERE farm_id=? AND cycle_id=? AND kind='revisao'
                       ORDER BY id DESC LIMIT 1""", (self.farm_id, cycle_id)
                ).fetchone()
                if not row or json.loads(row["data"])["action"] == "undo":
                    return {"ok": True}
                changes = json.loads(row["data"])["before"]
            else:
                raise ValueError("Ação local inválida.")
            if kind in ("identify", "reference", "position"):
                changes["review"] = None
                changes["conversion"] = None
            updated = before | changes
            reasons = [r for r in updated["reasons"] if r not in ("sem_identificacao", "sem_leitura")]
            if cycle["ended_at"] is not None:
                if updated["animal_id"] is None:
                    reasons.append("sem_identificacao")
                if updated["reference"] is None:
                    reasons.append("sem_leitura")
                updated["state"] = "salvo" if updated["review"] == "aceito_sombra" or not reasons else "revisar"
            else:
                updated["state"] = "medindo"
            updated["reasons"] = reasons
            self.update_cycle(cycle, **updated, revision=cycle["revision"] + 1)
            actor = payload.get("role")
            if actor not in ("operador", "observador", "revisor"):
                actor = "revisor"
            event_data = {"action": kind, "before": before, "after": updated, "ator": actor}
            if kind in ("identify", "reference"):
                old_reading = before.get("reference")
                new_reading = updated.get("reference")
                delta = None
                if isinstance(old_reading, (int, float)) and isinstance(new_reading, (int, float)) \
                        and before.get("unit") == updated.get("unit"):
                    delta = new_reading - old_reading
                evidence = cycle.get("evidence") or []
                camera = next((p.get("camera") or p.get("camera_id") or p.get("device")
                               for p in evidence if isinstance(p, dict)
                               and (p.get("camera") or p.get("camera_id") or p.get("device"))), None)
                event_data["correction"] = {
                    "original_capture_evidence": evidence,
                    "original_reading": old_reading,
                    "reading": new_reading,
                    "reference": updated.get("reference"),
                    "unit": updated.get("unit"),
                    "delta": delta,
                    "camera": camera,
                    "confidence": next((p.get("confidence") for p in evidence if isinstance(p, dict)
                                        and p.get("confidence") is not None), None),
                    "algorithm": cycle.get("detector_version"),
                    "version": cycle.get("detector_version"),
                }
            self.event("revisao", at, event_data, cycle_id)
            if cycle["ended_at"] is not None:
                self.enqueue(cycle)
            return {"ok": True}

    def set_session_context(self, session, payload, at):
        plan, shift = payload.get("plan"), payload.get("shift")
        if plan not in (None, "primeiro", "segundo", "ambos") or shift not in (None, "manha", "tarde", "unica"):
            raise ValueError("Selecione o lote ou turno correspondente.")
        first, second = (payload.get(key, session[key]) for key in ("first_group_id", "second_group_id"))
        groups = {group["id"]: group for group in self.cache().get("groups", [])}
        if first is not None and (not isinstance(first, str) or groups.get(first, {}).get("milkingsPerDay") != 2):
            raise ValueError("O primeiro lote selecionado precisa ter duas ordenhas no cadastro.")
        if second is not None and (not isinstance(second, str) or groups.get(second, {}).get("milkingsPerDay") != 1):
            raise ValueError("O segundo lote selecionado precisa ter uma ordenha no cadastro.")
        state = self.state("T1")
        day = payload.get("operational_date") or session["date"]
        if not isinstance(day, str):
            raise ValueError("Data operacional inválida.")
        day = date.fromisoformat(day).isoformat()
        has_cycles = self.db.execute(
            "SELECT EXISTS(SELECT 1 FROM cycles WHERE session_id=?)", (session["id"],)
        ).fetchone()[0]
        if has_cycles and (session["shift"] is not None and shift != session["shift"] or day != session["date"]):
            context = {"plan": plan, "shift": shift, "first_group_id": first, "second_group_id": second,
                       "operational_date": day}
            if self.any_active():
                state["next_context"] = context
                self.save_state(state, "T1")
                self.event("troca_turno_agendada", at, context)
                return {"ok": True, "depois_do_ciclo": True}
            self.apply_next_context(session, context, at)
            return {"ok": True}
        if "next_context" in state:
            state.pop("next_context")
            self.save_state(state, "T1")
        group = first if plan == "primeiro" else second if plan == "segundo" else None
        remote_shift = "unica" if plan == "segundo" else shift
        remote = [s["id"] for s in self.cache().get("sessions", [])
                  if group and s["groupId"] == group and s["shift"] == remote_shift and s["date"] == day]
        self.db.execute(
            "INSERT OR REPLACE INTO session_context VALUES (?,?,?,?,?)",
            (session["id"], self.farm_id, plan or "", first, second),
        )
        self.db.execute("UPDATE sessions SET date=?,shift=?,group_id=?,remote_session_id=? WHERE id=? AND farm_id=?",
                        (day, shift, group, remote[0] if len(remote) == 1 else None, session["id"], self.farm_id))
        self.event("contexto_sessao", at, {
            "antes": {key: session[key] for key in ("plan", "shift", "first_group_id", "second_group_id")},
            "depois": {"plan": plan, "shift": shift, "first_group_id": first, "second_group_id": second},
        })
        return {"ok": True}

    def set_pasture_origin(self, session, payload, at):
        slot, pasture = payload.get("slot"), payload.get("pasture_id")
        if slot not in ("primeiro", "segundo"):
            raise ValueError("Escolha o lote de origem.")
        cache = self.cache()
        if pasture is not None and not any(row["id"] == pasture for row in cache.get("pastures", [])):
            raise ValueError("Pasto indisponível no cache da Fazenda.")
        old = self.db.execute("SELECT pasture_id,group_id FROM session_origins WHERE session_id=? AND slot=?",
                              (session["id"], slot)).fetchone()
        key = "first_group_id" if slot == "primeiro" else "second_group_id"
        group = session[key]
        if pasture is None:
            self.db.execute("DELETE FROM session_origins WHERE session_id=? AND slot=?", (session["id"], slot))
        else:
            self.db.execute("INSERT OR REPLACE INTO session_origins VALUES (?,?,?,?,?)",
                            (session["id"], self.farm_id, slot, pasture, group))
        self.event("pasto_origem", at, {"slot": slot, "antes": dict(old) if old else None,
                                       "pasto": pasture, "grupo": group, "cache_em": cache.get("imported_at")})
        return {"ok": True}

    def pasture_snapshot(self, session):
        cache = self.cache()
        rows = [
            dict(row) for row in self.db.execute(
                "SELECT slot,pasture_id,group_id FROM session_origins WHERE session_id=? AND farm_id=?",
                (session["id"], self.farm_id),
            )
        ]
        origins = []
        for row in rows:
            group = session["first_group_id" if row["slot"] == "primeiro" else "second_group_id"]
            if group is not None and row["group_id"] == group:
                origins.append({"groupId": group, "pastureId": row["pasture_id"], "confirmed": True})
        context = pasture_context(cache, session, origins)
        groups = {group["id"]: group["name"] for group in cache.get("groups", [])}
        day = session["date"]
        occupancy = {}
        for group, pasture in context["suggested_origins"].items():
            animals = {row["animalId"] for row in cache.get("assignments", [])
                       if row["groupId"] == group and row["start"] <= day and (row["end"] is None or day < row["end"])}
            occupancy[pasture] = {"label": groups.get(group), "count": len(animals)}
        return context | {"confirmed": rows, "imported_at": cache.get("imported_at"),
                          "boundary": cache.get("farm_boundary"), "occupancy": occupancy}

    def apply_next_context(self, previous, context, at):
        old_run = self.milking()
        operational_date = context.get("operational_date") or previous["date"]
        session = self.create_session(at, previous["timezone"], operational_date, previous["mode"])
        if old_run["phase"] == "active":
            self.db.execute("UPDATE milking_runs SET closed_at=? WHERE session_id=?", (at, previous["id"]))
            self.db.execute("INSERT INTO milking_runs VALUES (?,?,?,NULL,?,NULL)",
                            (session["id"], self.farm_id, old_run["opened_at"], old_run["start_network"]))
        self.set_session_context(session, context, at)

    def line(self):
        session = self.session()
        state = self.state("T1")
        if not session:
            return {"value": None, "source": "incerta", "count": 0}
        uncertain_reasons = ("limite_ambiguo", "segmento_provisorio", "limites_revisados", "interrompido",
                             "sessao_interrompida", "camera_desconectada", "camera_sem_quadros",
                             "camera_indisponivel", "intervalo_sem_sinal", "sem_imagem", "disco_baixo", "limite_video")
        rows = self.db.execute(
            """SELECT ended_at,json_extract(data,'$.reasons') AS reasons FROM cycles
               WHERE session_id=? AND ended_at IS NOT NULL AND state!='substituido'""", (session["id"],)
        )
        marker = state.get("line_marker")
        threshold = marker["at"] if marker else session["started_at"]
        count = 0
        uncertain_cycle = False
        for row in rows:
            if set(json.loads(row["reasons"])).intersection(uncertain_reasons):
                uncertain_cycle |= row["ended_at"] >= threshold
            else:
                count += 1
        uncertain = self.db.execute(
            """SELECT EXISTS(SELECT 1 FROM events WHERE session_id=? AND
               kind='lacuna_aberta' AND at>=?)""", (session["id"], threshold)
        ).fetchone()[0]
        if state.get("mode", "captura") != "captura" or uncertain or uncertain_cycle:
            return {"value": None, "source": "incerta", "count": count}
        if marker and count - marker["count"] < 3:
            return {"value": marker["value"], "source": "informada", "count": count}
        if marker and marker["value"] == "cima" and count - marker["count"] < 6:
            return {"value": "baixo", "source": "prevista", "count": count}
        if not marker and count < 6:
            return {"value": "cima" if count < 3 else "baixo", "source": "prevista", "count": count}
        return {"value": None, "source": "incerta", "count": count}

    def lot_hints(self, session):
        animals = {a["id"]: a for a in self.animals()}
        rows = self.db.execute(
            """SELECT s.shift,s.id AS session_id,c.started_at,c.id,c.revision,c.data,ctx.first_group_id
               FROM cycles c JOIN sessions s ON c.session_id=s.id AND c.farm_id=s.farm_id
               JOIN session_context ctx ON ctx.session_id=s.id AND ctx.farm_id=s.farm_id
               WHERE c.farm_id=? AND s.date=? AND s.mode=? AND s.timezone=?
               AND s.shift IN ('manha','tarde') AND ctx.plan IN ('primeiro','ambos')
               AND c.ended_at IS NOT NULL AND c.state!='substituido'""",
            (self.farm_id, session["date"], session["mode"], session["timezone"]),
        )
        sightings = {}
        for row in rows:
            data = json.loads(row["data"])
            animal = data.get("animal_id")
            if animal not in animals:
                continue
            sightings.setdefault(animal, {}).setdefault(row["shift"], []).append(dict(row))
        decisions = {
            (event["animal_id"], tuple(event["evidence"]), event["group_id"])
            for item in self.db.execute(
                "SELECT data FROM events WHERE session_id=? AND kind='lote_aceito_sombra'", (session["id"],)
            ) if (event := json.loads(item["data"]))
        }
        hints = []
        for animal, shifts in sightings.items():
            morning, afternoon = shifts.get("manha", []), shifts.get("tarde", [])
            if len(morning) != 1 or len(afternoon) != 1:
                continue
            if datetime.fromisoformat(morning[0]["started_at"]) >= datetime.fromisoformat(afternoon[0]["started_at"]):
                continue
            pair = morning + afternoon
            groups = {row["first_group_id"] for row in pair if row["first_group_id"]}
            if len(groups) > 1:
                continue
            group_id = next(iter(groups), None)
            evidence = [f'{row["id"]}:{row["revision"]}' for row in pair]
            accepted = (animal, tuple(evidence), group_id) in decisions
            hints.append({"animal_id": animal, "name": animals[animal]["name"], "tag": animals[animal]["tag"],
                          "group_id": group_id, "evidence": evidence,
                          "state": "aceito_sombra" if accepted else "sugerido"})
        return hints

    def resegment(self, kind, cycle, payload, at):
        if not cycle["ended_at"]:
            raise ValueError("Só é possível revisar limites de ciclos encerrados.")
        sources = [cycle]
        start, end = cycle["started_at"], cycle["ended_at"]
        if kind == "merge":
            other_id = payload.get("other_id")
            if not isinstance(other_id, str) or other_id == cycle["id"]:
                raise ValueError("Selecione dois ciclos provisórios vizinhos.")
            other = self.cycle(other_id)
            if other["session_id"] != cycle["session_id"] or not other["ended_at"] or other["state"] == "substituido":
                raise ValueError("Ciclo vizinho indisponível.")
            sources = sorted([cycle, other], key=lambda item: item["started_at"])
            start, end = sources[0]["started_at"], sources[1]["ended_at"]
            between = self.db.execute(
                """SELECT COUNT(*) FROM cycles WHERE session_id=? AND state!='substituido'
                   AND started_at>? AND started_at<?""",
                (cycle["session_id"], start, sources[1]["started_at"]),
            ).fetchone()[0]
            ambiguous = {"limite_ambiguo", "segmento_provisorio", "drenagem_parcial"}
            if between or not any(ambiguous.intersection(item["reasons"]) for item in sources):
                raise ValueError("Selecione ciclos vizinhos com limite ambíguo.")
            intervals = [(start, end)]
        else:
            try:
                split = datetime.fromisoformat(payload["at"])
                if split.tzinfo is None or not datetime.fromisoformat(start) < split < datetime.fromisoformat(end):
                    raise ValueError
                split = split.astimezone(timezone.utc).isoformat()
            except (KeyError, TypeError, ValueError):
                raise ValueError("Informe o instante ISO com fuso, dentro do ciclo.") from None
            intervals = [(start, split), (split, end)]
        source_ids = [item["id"] for item in sources]
        evidence = list({point["at"]: point for item in sources for point in item["evidence"]}.values())
        results = []
        for left, right in intervals:
            key = self.new_cycle(left, reasons=("limites_revisados",), evidence=evidence, applied_at=at)
            self.update_cycle(self.cycle(key), source_cycle_ids=source_ids, side=None, position=None,
                              physical_line=None, line_hint=None)
            self.close_cycle(key, right, saved_at=at)
            results.append(key)
        for item in sources:
            self.update_cycle(item, state="substituido", replacement_ids=results)
            self.db.execute("UPDATE outbox SET status='substituido' WHERE farm_id=? AND cycle_id=?",
                            (self.farm_id, item["id"]))
            self.event("segmentacao_revisada", at, {"action": kind, "resultados": results}, item["id"])
        return {"ok": True, "cycles": results}

    @staticmethod
    def _position(payload):
        side, position = payload.get("side"), payload.get("position")
        if side not in ("E", "D", None, "") or (position is not None and (type(position) is not int or position not in (1, 2, 3))):
            raise ValueError("Posição explícita inválida.")
        return {"side": side or None, "position": position}

    def cycles(self, *, limit=None, all_sessions=False):
        session = self.session()
        if not session:
            return []
        sql = """SELECT c.*, o.status AS sync FROM cycles c LEFT JOIN outbox o
                 ON o.farm_id=c.farm_id AND o.cycle_id=c.id AND o.revision=c.revision
                 WHERE c.farm_id=?"""
        args = (self.farm_id,)
        if not all_sessions:
            sql += " AND c.session_id=?"
            args += (session["id"],)
        sql += " ORDER BY c.rowid DESC"
        if limit:
            sql += " LIMIT ?"
            args += (limit,)
        return [self._cycle(row) for row in self.db.execute(sql, args)]

    def metrics(self):
        totals = {role: {"actions": 0, "seconds": 0} for role in ("operador", "observador", "revisor")}
        session = self.session()
        if not session:
            return totals
        for row in self.db.execute("SELECT data FROM events WHERE session_id=? AND kind='atividade'", (session["id"],)):
            entry = json.loads(row["data"])
            for key in ("actions", "seconds"):
                totals[entry["role"]][key] += entry[key]
        return totals

    def snapshot(self):
        with self.transaction(read_only=True):
            session = self.session()
            state = self.state()
            cycles = self.cycles(limit=50)
            gaps = [] if not session else [
                {"at": row["at"], "kind": row["kind"], **json.loads(row["data"])}
                for row in self.db.execute(
                    "SELECT at,kind,data FROM events WHERE session_id=? AND kind LIKE 'lacuna_%' ORDER BY id DESC LIMIT 20",
                    (session["id"],),
                )
            ]
            counts = {} if not session else dict(self.db.execute(
                "SELECT state,COUNT(*) FROM cycles WHERE session_id=? GROUP BY state", (session["id"],)
            ).fetchall())
            finalized = 0
            confirmed_l = 0.0
            if session:
                for row in self.db.execute("SELECT state,data FROM cycles WHERE session_id=? AND ended_at IS NOT NULL", (session["id"],)):
                    cycle = self._cycle(row)
                    if cycle["state"] in ("salvo", "revisar"):
                        finalized += 1
                    if (cycle.get("reference_source") == "operador" and cycle.get("unit") == "L"
                            and isinstance(cycle.get("reference"), (int, float))
                            and (cycle.get("review") == "aceito_sombra" or cycle["state"] == "salvo")):
                        confirmed_l += cycle["reference"]
            stations = []
            for station in STATIONS:
                worker = self.state(station)
                active = self.cycle(worker["cycle_id"]) if worker.get("cycle_id") else None
                latest = next((c for c in cycles if c.get("station") == station), None)
                open_gap = bool(self.db.execute(
                    """SELECT 1 FROM events WHERE session_id=? AND kind='lacuna_aberta'
                       AND COALESCE(json_extract(data,'$.posto'),'T1')=?
                       AND NOT EXISTS (SELECT 1 FROM events closed WHERE closed.session_id=events.session_id
                         AND closed.kind='lacuna_fechada' AND COALESCE(json_extract(closed.data,'$.posto'),'T1')=?
                         AND json_extract(closed.data,'$.motivo')=json_extract(events.data,'$.motivo')
                         AND closed.id>events.id) LIMIT 1""",
                    (session["id"], station, station),
                ).fetchone()) if session else False
                stations.append({"station": station, "active": active, "latest": latest,
                                 "last_frame_at": worker.get("last_frame_at"),
                                 "mode": worker.get("mode", "captura"),
                                 "level": worker.get("level"),
                                 "reading": worker.get("reading"),
                                 "video_available": bool(worker.get("last_frame_at")),
                                 "state": worker.get("station_state", "finalizando" if worker.get("finalizing") else
                                                     "medindo" if active else "ocioso"),
                                 "pending_animal_id": worker.get("pending_animal_id"),
                                 "capture_ready": worker.get("mode", "captura") == "captura"
                                 and bool(worker.get("last_frame_at")) and not open_gap})
            return dict(farm_id=self.farm_id, session=session, active=stations[0]["active"],
                        cycles=cycles, animals=self.animals(), gaps=gaps, position=state.get("position"),
                        last_frame_at=state.get("last_frame_at"), mode=state.get("mode", "captura"), counts=counts,
                        stations=stations, milking=self.milking(),
                        camera_setup=setup_snapshot(self, session is not None and session["mode"] == "demo"),
                        metrics=self.metrics(), line=self.line(), lot_hints=self.lot_hints(session) if session else [],
                        groups=self.cache().get("groups", []), free_mib=shutil.disk_usage(self.data_dir).free // 1024 ** 2,
                        pasture=self.pasture_snapshot(session) if session else None,
                        operation={"finalized_count": finalized, "confirmed_l_total_l": round(confirmed_l, 2),
                                   "last_post_state": stations[0]["state"] if stations else None,
                                   "last_frame_at": state.get("last_frame_at")},
                        previous_cycles=[c for c in self.cycles(limit=100, all_sessions=True)
                                         if c["session_id"] != session["id"]] if session else [])

    def export(self, stream):
        with self.transaction(read_only=True):
            fields = ("farm_id", "session_id", "timezone", "date", "shift", "remote_session_id", "id", "station",
                      "started_at", "ended_at", "state", "side", "position", "animal_id", "reading", "reference",
                      "unit", "physical_line", "line_hint", "reasons", "revision", "sync", "evidence")
            writer = csv.DictWriter(stream, fields, extrasaction="ignore")
            writer.writeheader()
            session = self.session() or {}
            for cycle in reversed(self.cycles()):
                row = session | cycle | {"reasons": encode(cycle["reasons"]), "evidence": encode(cycle["evidence"])}
                writer.writerow({key: "'" + value if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r", "\n"))
                                 else value for key, value in row.items()})
