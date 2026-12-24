"""Boundary to the Fazendados catalog.

This module is deliberately a small, server-side adapter.  The capture loop never
uses it: a missing network or an expired session must not stop a milking.  The
origin is pinned by the CLI and the session cookie lives only for this process.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
import unicodedata
from datetime import date
from hashlib import sha256
from urllib.parse import urlparse
from .sync import ReplyLost, SyncRejected


class CatalogError(ValueError):
    """A catalog request was rejected or did not satisfy the farm boundary."""


class CatalogOffline(CatalogError):
    """The catalog could not be reached."""

class CatalogRejected(CatalogError):
    """The command failed permanently."""

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_COOKIE = re.compile(r"(?:^|;)\s*fazendados_session=([^;\s]+)")
_TOKEN = re.compile(r"^[A-Za-z0-9._~-]{16,512}$")


def _given_name(name, tag):
    """Mesma regra do Fazendados (domain/animalIdentity.ts): o brinco repetido no nome não é um nome."""
    name, tag = str(name or "").strip(), str(tag or "").strip()
    if not tag:
        return name
    if name == tag or name.lower() == f"brinco {tag.lower()}":
        return ""
    if tag.isdigit() and name.startswith(f"{tag} "):
        return re.sub(r"^-\s+", "", name[len(tag):].strip())
    return name


def same_identity(existing, name, tag):
    """Brinco igual é o mesmo Animal; nome igual também, salvo se os dois brincos existem e diferem."""
    tag, other = _normal(tag), _normal(existing.get("tag"))
    if tag and tag == other:
        return True
    name = name or tag
    if _normal(_given_name(existing.get("name"), existing.get("tag")) or existing.get("name")) != _normal(
            _given_name(name, tag) or name):
        return False
    return not (tag and other and tag != other)


def _normal(value):
    decomposed = unicodedata.normalize("NFKD", str(value or "").casefold())
    return " ".join("".join(char for char in decomposed if not unicodedata.combining(char)).split())


class CatalogConnection:
    """Pinned Fazendados connection used by the local onboarding/review UI.

    ``origin`` is a CLI configuration value, never a value accepted from the
    browser.  ``allowed_host`` makes that distinction explicit and is useful for
    local contract tests (the production default is the Railway application).
    """

    def __init__(self, origin, farm_id, *, allowed_host="fazendados-production.up.railway.app", timeout=8, opener=None):
        parsed = urlparse(origin)
        # HTTP só na própria máquina, para ensaiar contra o app local.
        loopback = parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost")
        if (not loopback and (parsed.scheme != "https" or parsed.hostname != allowed_host) or parsed.username
                or parsed.password or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
            raise ValueError("A origem do Fazendados deve ser HTTPS e o host deve estar fixado no CLI.")
        # None: a Fazenda ainda será descoberta pela sessão autenticada, em open_farm.
        if farm_id is not None and (not isinstance(farm_id, str) or not farm_id.strip()):
            raise ValueError("Informe a Fazenda esperada.")
        self.origin = origin.rstrip("/")
        self.farm_id = farm_id
        self.timeout = timeout
        self.opener = opener or urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        self._cookie = None
        self._farm_name = None
        self._connected = False
        self.transport = self

    def _request(self, method, path, payload=None, *, authenticated=False):
        if path not in ("/api/login", "/api/logout", "/api/bootstrap", "/api/commands"):
            raise ValueError("Rota do catálogo não autorizada.")
        body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode() if payload is not None else None
        headers = {"Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if authenticated:
            if not self._cookie:
                raise CatalogError("A sessão do Fazendados não está conectada.")
            headers["Cookie"] = f"fazendados_session={self._cookie}"
        request = urllib.request.Request(self.origin + path, data=body, method=method, headers=headers)
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                raw = response.read(16 * 1024 * 1024)
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as error:
            if error.code in (401, 403):
                self._connected = False
            if error.code == 401 and authenticated:
                self._cookie = None
            if error.code in (400, 404, 409, 422) and method == "POST":
                raise CatalogRejected("O Fazendados rejeitou a operação.") from None
            if error.code in (401, 403):
                raise CatalogError("O Fazendados rejeitou a operação.") from None
            raise CatalogOffline("O Fazendados não está disponível.") from None
        except (OSError, TimeoutError, json.JSONDecodeError):
            raise CatalogOffline("O Fazendados não está disponível.") from None

    @staticmethod
    def _cookie_from(response):
        values = []
        headers = getattr(response, "headers", None)
        if headers is not None:
            if hasattr(headers, "get_all"):
                values.extend(headers.get_all("Set-Cookie") or [])
            else:
                value = headers.get("Set-Cookie")
                if value:
                    values.append(value)
        for value in values:
            match = _COOKIE.search(value)
            if match and _TOKEN.fullmatch(match.group(1)):
                return match.group(1)
        return None

    def _login(self, username, password):
        if not isinstance(username, str) or not username.strip() or not isinstance(password, str) or not password:
            raise CatalogError("Informe usuário e senha do Fazendados.")
        body = json.dumps({"username": username.strip().lower(), "password": password}, ensure_ascii=False).encode()
        request = urllib.request.Request(self.origin + "/api/login", data=body, method="POST",
                                         headers={"Accept": "application/json", "Content-Type": "application/json"})
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                response.read(1024 * 1024)
                cookie = self._cookie_from(response)
        except urllib.error.HTTPError as error:
            if error.code in (400, 401, 403, 429):
                raise CatalogError("Não foi possível autenticar no Fazendados.") from None
            raise CatalogOffline("O Fazendados não está disponível.") from None
        except (OSError, TimeoutError):
            raise CatalogOffline("O Fazendados não está disponível.") from None
        if not cookie:
            raise CatalogError("O Fazendados não devolveu uma sessão segura.")
        self._cookie = cookie

    def _verified_bootstrap(self, store):
        if getattr(store, "farm_id", None) != self.farm_id:
            raise CatalogError("A pasta local pertence a outra Fazenda.")
        bootstrap = self._request("GET", "/api/bootstrap", authenticated=True)
        # Sessão vencida ou revogada chega como resposta 200, sem estado.
        if isinstance(bootstrap, dict) and bootstrap.get("authenticated") is False:
            self._cookie, self._connected = None, False
            raise CatalogError("A conta saiu do Fazendados. Entre de novo.")
        state = bootstrap.get("state") if isinstance(bootstrap, dict) else None
        farm = state.get("farm") if isinstance(state, dict) else None
        if bootstrap.get("authenticated") is not True or not isinstance(farm, dict) or farm.get("id") != self.farm_id:
            raise CatalogError("A sessão não está vinculada à Fazenda configurada.")
        return bootstrap, state

    def connect(self, store, username, password):
        """Authenticate, verify farm scope, then refresh the local read cache."""
        self._login(username, password)
        try:
            bootstrap, state = self._verified_bootstrap(store)
            store.import_snapshot(bootstrap)
        except Exception:
            self._cookie = None
            self._connected = False
            raise
        self._farm_name = state["farm"].get("name")
        self._connected = True
        return self.view(store)

    def open_farm(self, username, password):
        """Autentica e devolve o bootstrap. No primeiro uso, a Fazenda vem da sessão, nunca de digitação."""
        self._login(username, password)
        try:
            bootstrap = self._request("GET", "/api/bootstrap", authenticated=True)
            state = bootstrap.get("state") if isinstance(bootstrap, dict) else None
            farm = state.get("farm") if isinstance(state, dict) else None
            if bootstrap.get("authenticated") is not True or not isinstance(farm, dict) \
                    or not isinstance(farm.get("id"), str) or not farm["id"].strip():
                raise CatalogError("O Fazendados não confirmou a Fazenda desta conta.")
            if self.farm_id not in (None, farm["id"]):
                raise CatalogError("Esta conta é de outra Fazenda. Este notebook já está ligado a uma Fazenda.")
        except Exception:
            self._cookie, self._connected = None, False
            raise
        self.farm_id, self._farm_name, self._connected = farm["id"], farm.get("name"), True
        return bootstrap

    def refresh(self, store):
        try:
            bootstrap, state = self._verified_bootstrap(store)
        except CatalogOffline:
            self._connected = False
            raise
        store.import_snapshot(bootstrap)
        self._farm_name, self._connected = state["farm"].get("name"), True

    def request(self, method, path, payload=None):
        """Transport-compatible boundary for the existing end-of-session sync."""
        try:
            return self._request(method, path, payload, authenticated=True)
        except CatalogRejected:
            raise SyncRejected from None
        except CatalogError:
            raise ReplyLost from None

    def view(self, store):
        scoped = getattr(store, "farm_id", None) == self.farm_id
        return {"can_connect": scoped, "can_register": scoped and self._connected,
                "farm_name": self._farm_name or store.cache().get("farm_name"),
                "connected": scoped and self._connected}

    def register(self, store, payload):
        """Register an animal, or return the exact active identity already present.

        This method is optional onboarding; capture callers may ignore its error
        and keep the anonymous cycle for later review.
        """
        if not self._connected:
            raise CatalogOffline("Conecte o Fazendados antes de cadastrar.")
        if not isinstance(payload, dict):
            raise CatalogError("Cadastro inválido.")
        given_name, given_tag = payload.get("name"), payload.get("tag")
        if any(value is not None and (not isinstance(value, str) or len(value) > 100)
               for value in (given_name, given_tag)):
            raise CatalogError("Identificação inválida.")
        name = (given_name or "").strip()
        tag = (given_tag or "").strip() or None
        group_id = str(payload.get("groupId") or "").strip() or None
        if not name and not tag:
            raise CatalogError("Informe nome ou brinco.")
        bootstrap, state = self._verified_bootstrap(store)
        animals = state.get("animals", [])
        def exact(row):
            if row.get("status") not in (None, "ativo"):
                return False
            return same_identity(row, name, tag)
        matches = [row for row in animals if isinstance(row, dict) and exact(row)]
        if len(matches) > 1:
            store.import_snapshot(bootstrap)
            raise CatalogError("Há mais de um Animal compatível. Escolha pelo brinco.")
        existing = matches[0] if matches else None
        if existing:
            store.import_snapshot(bootstrap)
            return {"animal": existing, "created": False, "duplicate": True}
        operational_date = str(payload.get("date") or date.today().isoformat())
        action = {"type": "RegisterAnimal", "date": operational_date}
        if name:
            action["name"] = name
        if tag:
            action["tag"] = tag
        if group_id:
            action["groupId"] = group_id
        digest = sha256(json.dumps({"farm": self.farm_id, "action": action}, sort_keys=True).encode()).hexdigest()[:40]
        self._request("POST", "/api/commands", {"idempotencyKey": f"milk-meter:animal:{digest}", "action": action}, authenticated=True)
        bootstrap, state = self._verified_bootstrap(store)
        created = next((row for row in state.get("animals", []) if isinstance(row, dict) and exact(row)), None)
        if created is None:
            raise CatalogError("O cadastro foi aceito, mas a identidade não apareceu na leitura seguinte.")
        store.import_snapshot(bootstrap)
        return {"animal": created, "created": True, "duplicate": False}

