"""Envio somente após a ordenha. Captura e navegador não acessam a rede remota."""
import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlparse

from .storage import private_directory, utc_now

class SyncRejected(Exception):
    pass

class ReplyLost(Exception):
    pass

@dataclass(frozen=True)
class Connectivity:
    available: bool | None

    @property
    def status(self):
        return {True: "online", False: "offline", None: "desconhecido"}[self.available]

def check_connectivity(probe=None):
    """Consulta NetworkManager local uma vez, sem ping nem destino externo."""
    if probe is not None:
        return Connectivity(probe())
    try:
        status = subprocess.run(
            ["nmcli", "-t", "-f", "TYPE,STATE", "device", "status"],
            capture_output=True, text=True, check=True, timeout=2,
            env=os.environ | {"LC_ALL": "C"},
        )
    except (OSError, subprocess.SubprocessError):
        return Connectivity(None)
    connected = any(line == "wifi:connected" for line in status.stdout.splitlines())
    return Connectivity(connected)

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

class HttpTransport:
    def __init__(self, base_url, cookie, allowed_host, *, timeout=5):
        parsed = urlparse(base_url)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.hostname != allowed_host
            or parsed.username or parsed.password or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
            raise ValueError("Informe uma origem HTTPS de homologação autorizada.")
        if not isinstance(cookie, str) or not re.fullmatch(r"[A-Za-z0-9._~-]{16,512}", cookie):
            raise ValueError("Sessão de homologação inválida.")
        self.base_url = base_url.rstrip("/")
        self.cookie = cookie
        self.timeout = timeout
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def request(self, method, path, payload=None):
        body = json.dumps(payload, allow_nan=False).encode() if payload is not None else None
        req = urllib.request.Request(
            self.base_url + path, data=body, method=method,
            headers={"Content-Type": "application/json", "Accept": "application/json",
                     "Cookie": f"fazendados_session={self.cookie}"},
        )
        try:
            with self.opener.open(req, timeout=self.timeout) as response:
                return json.loads(response.read(16 * 1024 * 1024))
        except urllib.error.HTTPError as error:
            if error.code in (400, 404, 409, 422) and method == "POST":
                raise SyncRejected from None
            raise ReplyLost from None
        except (OSError, ValueError):
            raise ReplyLost from None

def load_transport(path, farm_id):
    if path is None:
        return None
    candidate = private_directory(Path(path))
    if candidate.stat().st_mode & 0o077:
        raise ValueError("Use permissões 600 no arquivo de sincronização.")
    config = json.loads(candidate.read_text(encoding="utf-8"))
    if config.get("allow_homologation") is not True or config.get("farm_id") != farm_id:
        raise ValueError("Sincronização sem homologação explícita para esta Fazenda.")
    return HttpTransport(config["url"], config["session_cookie"], config["allowed_host"])

def liters(value):
    try:
        decimal = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None
    if not decimal.is_finite() or not 0 <= decimal <= 100 or decimal.as_tuple().exponent < -1:
        return None
    return float(decimal)

def eligible(store, entry):
    cycle = store.cycle(entry["cycle_id"])
    if cycle["revision"] != entry["revision"] or cycle["state"] == "substituido":
        return None
    if cycle.get("review") != "aceito_sombra" or not cycle.get("animal_id"):
        return None
    converted = cycle.get("conversion") or {}
    if cycle.get("unit") == "L":
        value = liters(cycle.get("reference"))
    elif cycle.get("unit") == "kg" and converted.get("profile_id") and converted.get("source_kg") == cycle.get("reference"):
        value = liters(converted.get("liters"))
    else:
        return None
    remote_session = entry["remote_session_id"]
    if remote_session is None:
        context = store.db.execute(
            """SELECT s.date,s.shift,c.plan,c.first_group_id,c.second_group_id FROM sessions s
               JOIN session_context c ON c.session_id=s.id AND c.farm_id=s.farm_id
               WHERE s.id=? AND s.farm_id=?""", (cycle["session_id"], store.farm_id),
        ).fetchone()
        if context is not None and context["plan"] == "ambos":
            cache = store.cache()
            day = context["date"]
            assignments = [
                row["groupId"] for row in cache.get("assignments", [])
                if row["animalId"] == cycle["animal_id"] and isinstance(row["start"], str)
                and row["start"] <= day and (row["end"] is None or day < row["end"])
            ]
            if len(assignments) == 1 and assignments[0] in (context["first_group_id"], context["second_group_id"]):
                remote_shift = "unica" if assignments[0] == context["second_group_id"] else context["shift"]
                matches = [row["id"] for row in cache.get("sessions", [])
                           if row["groupId"] == assignments[0] and row["date"] == day and row["shift"] == remote_shift]
                if len(matches) == 1:
                    remote_session = matches[0]
    if value is None or not remote_session:
        return None
    return {"type": "RecordIndividualMilkMeasurement", "sessionId": remote_session,
            "animalId": cycle["animal_id"], "liters": value}

def record(store, row, status, code=None):
    with store.transaction():
        updated = store.db.execute(
            """UPDATE outbox SET status=?,error=? WHERE farm_id=? AND cycle_id=? AND revision=?
               AND status='enviando'""",
            (status, code, store.farm_id, row["cycle_id"], row["revision"]),
        )
        if updated.rowcount:
            store.event("sincronizacao_item", utc_now(), {"status": status, "erro": code}, row["cycle_id"])

def sync_closed(store, client):
    report = {"enviado": 0, "rejeitado": 0, "retentar": 0, "mantido_local": 0}
    # O lock do sincronizador garante que um envio interrompido volte com a
    # mesma versão e chave idempotente antes de ler as próximas pendências.
    with store.transaction():
        store.db.execute("UPDATE outbox SET status='retentar' WHERE farm_id=? AND status='enviando'",
                         (store.farm_id,))
    rows = store.db.execute(
        """SELECT o.*,s.remote_session_id FROM outbox o
           JOIN cycles c ON c.id=o.cycle_id AND c.farm_id=o.farm_id
           JOIN sessions s ON s.id=c.session_id AND s.farm_id=c.farm_id
           JOIN milking_runs r ON r.session_id=s.id AND r.farm_id=s.farm_id
           WHERE o.farm_id=? AND o.status IN ('sombra','retentar') AND r.closed_at IS NOT NULL
           AND s.mode='camera' ORDER BY o.rowid""", (store.farm_id,),
    ).fetchall()
    planned = [(row, eligible(store, row)) for row in rows]
    duplicates = Counter((action["sessionId"], action["animalId"]) for _, action in planned if action)
    sendable = [(row, action) for row, action in planned
                if action and duplicates[(action["sessionId"], action["animalId"])] == 1]
    report["mantido_local"] = len(rows) - len(sendable)
    if not sendable or client is None:
        report["mantido_local"] = len(rows)
        return report
    try:
        bootstrap = client.request("GET", "/api/bootstrap")
        state = bootstrap.get("state") or {}
        if bootstrap.get("authenticated") is not True or state.get("farm", {}).get("id") != store.farm_id:
            return report | {"mantido_local": len(rows), "erro": "fazenda_ou_sessao_nao_verificada"}
    except (ReplyLost, OSError, SyncRejected):
        return report | {"mantido_local": len(rows), "erro": "fazendados_indisponivel"}
    existing_sessions = {row["id"] for row in state.get("sessions", [])}
    active_animals = {row["id"] for row in state.get("animals", []) if row.get("status") == "ativo"}
    for row, action in sendable:
        if (store.milking()["phase"] == "active" or store.any_active()
            or action["sessionId"] not in existing_sessions or action["animalId"] not in active_animals
            or eligible(store, row) != action):
            report["mantido_local"] += 1
            continue
        with store.transaction():
            if store.milking()["phase"] == "active" or store.any_active() or eligible(store, row) != action:
                report["mantido_local"] += 1
                continue
            claimed = store.db.execute(
                """UPDATE outbox SET status='enviando' WHERE farm_id=? AND cycle_id=? AND revision=?
                   AND status IN ('sombra','retentar')""",
                (store.farm_id, row["cycle_id"], row["revision"]),
            ).rowcount
        if not claimed:
            continue
        key = f"milk-meter:{row['cycle_id']}:{row['revision']}"
        try:
            client.request("POST", "/api/commands", {"idempotencyKey": key, "action": action})
        except SyncRejected:
            status, code = "rejeitado", "comando_rejeitado"
        except (ReplyLost, OSError):
            status, code = "retentar", "resposta_indisponivel"
        else:
            status, code = "enviado", None
        record(store, row, status, code)
        report[status] += 1
    return report

def run_boundary(store, phase, client=None, *, probe=None):
    if phase not in ("inicio", "fim", "reconectou"):
        raise ValueError("Fronteira de sincronização inválida.")
    run = store.milking()
    if phase == "reconectou":
        if run["phase"] == "active" or store.any_active():
            return {}
        pending = store.db.execute(
            """SELECT 1 FROM outbox o JOIN cycles c ON o.cycle_id=c.id
               JOIN milking_runs r ON c.session_id=r.session_id
               WHERE o.farm_id=? AND o.status IN ('sombra','retentar','enviando') AND r.closed_at IS NOT NULL LIMIT 1""",
            (store.farm_id,),
        ).fetchone()
        if not pending:
            return {}
    else:
        column = "start_network" if phase == "inicio" else "end_network"
        if run.get(column) != "pendente":
            return {}
    connectivity = Connectivity(True) if phase == "reconectou" and probe is None else check_connectivity(probe)
    if phase != "reconectou":
        with store.transaction():
            store.db.execute(f"UPDATE milking_runs SET {column}=? WHERE session_id=? AND farm_id=?",
                             (connectivity.status, run["session_id"], store.farm_id))
    with store.transaction():
        store.event("sincronizacao_fase", utc_now(), {"fase": phase, "rede": connectivity.status})
    if phase == "inicio" or not connectivity.available:
        return {"rede": connectivity.status}
    return sync_closed(store, client) | {"rede": connectivity.status}
