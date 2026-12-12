"""Testes das regras novas: limite, isolamento, permissões, código único e máquina."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.services import device_service, license_code_service
from app.services.permissions import (
    has_permission,
    is_allowed,
    is_allowed_all,
    modules_for_request,
    normalize_permissions,
    required_modules_for_request,
)
from app.services.profile_service import can_manage, enforce_limit


class FakeQuery:
    def __init__(self, store: dict[str, list[dict]], table: str):
        self.store = store
        self.table = table
        self.op = "select"
        self.payload = None
        self.filters: list[tuple[str, object]] = []
        self._order: tuple[str, bool] | None = None
        self._limit: int | None = None
        self._single = False

    def select(self, *args, **kwargs):
        self.op = "select"
        return self

    def insert(self, payload):
        self.op = "insert"
        self.payload = payload
        return self

    def update(self, payload):
        self.op = "update"
        self.payload = payload
        return self

    def delete(self):
        self.op = "delete"
        return self

    def upsert(self, payload):
        self.op = "upsert"
        self.payload = payload
        return self

    def eq(self, key, value):
        self.filters.append((key, value))
        return self

    def in_(self, key, values):
        self.filters.append((key, ("in", list(values))))
        return self

    def order(self, key, desc=False, **kwargs):
        self._order = (key, bool(desc))
        return self

    def limit(self, value):
        self._limit = int(value)
        return self

    def maybe_single(self):
        self._single = True
        return self

    def _matches(self, row: dict) -> bool:
        for key, value in self.filters:
            if isinstance(value, tuple) and value[0] == "in":
                if row.get(key) not in value[1]:
                    return False
            elif row.get(key) != value:
                return False
        return True

    def execute(self):
        rows = self.store.setdefault(self.table, [])
        if self.op == "insert":
            data = dict(self.payload or {})
            data.setdefault("id", str(uuid.uuid4()))
            rows.append(data)
            return SimpleNamespace(data=[dict(data)])
        if self.op == "upsert":
            data = dict(self.payload or {})
            for row in rows:
                if all(row.get(k) == v for k, v in data.items() if k in row):
                    row.update(data)
                    return SimpleNamespace(data=[dict(row)])
            data.setdefault("id", str(uuid.uuid4()))
            rows.append(data)
            return SimpleNamespace(data=[dict(data)])
        if self.op == "update":
            updated = []
            for row in rows:
                if self._matches(row):
                    row.update(self.payload or {})
                    updated.append(dict(row))
            return SimpleNamespace(data=updated)
        if self.op == "delete":
            removed = [row for row in rows if self._matches(row)]
            self.store[self.table] = [row for row in rows if not self._matches(row)]
            return SimpleNamespace(data=removed)

        selected = [dict(row) for row in rows if self._matches(row)]
        if self._order:
            key, desc = self._order
            selected.sort(key=lambda row: row.get(key) or "", reverse=desc)
        if self._limit is not None:
            selected = selected[: self._limit]
        if self._single:
            return SimpleNamespace(data=selected[0] if selected else None)
        return SimpleNamespace(data=selected)


class FakeClient:
    def __init__(self, store: dict[str, list[dict]] | None = None):
        self.store = store or {}

    def from_(self, table: str) -> FakeQuery:
        return FakeQuery(self.store, table)


def _codes(client: FakeClient):
    return client.store.get("license_codes", [])


def test_permissoes_legado_e_restrito():
    assert has_permission({"role": "admin", "permissions": {}}, "empresas")
    assert has_permission({"role": "gestor", "permissions": {}}, "empresas")
    # Contador legado (permissions=None) mantém acesso.
    assert has_permission({"role": "contador", "permissions": None}, "empresas")
    restrito = {"role": "contador", "permissions": {"dashboard": True, "notas": False}}
    assert has_permission(restrito, "dashboard")
    assert not has_permission(restrito, "notas")
    assert is_allowed(restrito, {"notas", "dashboard"})
    assert not is_allowed(restrito, {"notas", "empresas"})
    assert modules_for_request("/documents", "nfe") == {"documentos_nfe", "notas"}
    assert modules_for_request("/documents", "nfe_emitida") == {"documentos_nfe", "notas"}
    assert modules_for_request("/documents", "nfce") == {"documentos_nfce", "notas"}
    assert modules_for_request("/tags", "nfe_emitida") == {
        "documentos_nfe",
        "baixar_nfe_emitida",
    }
    assert modules_for_request("/documents/tags", "nfe_emitida") == {
        "documentos_nfe",
        "baixar_nfe_emitida",
    }
    assert is_allowed_all(
        {"role": "contador", "permissions": {"baixar_nfe_emitida": True}},
        required_modules_for_request("/documents/tags", ["nfe_emitida"]),
    )
    assert modules_for_request("/nfe/emitidas") == {"baixar_nfe_emitida"}

    # Operações multi-tipo exigem permissão em todos os tipos citados.
    somente_nfce = {"role": "contador", "permissions": {"documentos_nfce": True}}
    assert is_allowed_all(
        somente_nfce, required_modules_for_request("/documents", ["nfce"])
    )
    assert not is_allowed_all(
        somente_nfce, required_modules_for_request("/documents", ["nfce", "nfe_recebida"])
    )
    # Sem tipo explícito a API consulta todos; logo, exige todos.
    assert not is_allowed_all(somente_nfce, required_modules_for_request("/documents", []))
    assert not is_allowed_all(
        somente_nfce, required_modules_for_request("/documents", ["tipo_desconhecido"])
    )
    # Busca global legada: /documents sem tipo é liberado por "notas".
    somente_notas = {"role": "contador", "permissions": {"notas": True}}
    assert is_allowed_all(somente_notas, required_modules_for_request("/documents", []))
    assert is_allowed_all(
        somente_notas, required_modules_for_request("/documents", ["nfe_recebida"])
    )
    assert not is_allowed_all(somente_nfce, required_modules_for_request("/documents", []))
    assert not is_allowed_all(
        somente_nfce, required_modules_for_request("/documents", ["nfe_recebida"])
    )
    # ZIP/DANFE em lote da busca global também é liberado por "notas".
    assert is_allowed_all(
        somente_notas, required_modules_for_request("/documents/xml/zip", ["nfe_recebida"])
    )
    assert is_allowed_all(
        somente_nfce, required_modules_for_request("/documents/xml/zip", ["nfce"])
    )
    assert not is_allowed_all(
        somente_nfce, required_modules_for_request("/documents/xml/zip", ["nfe_recebida"])
    )


def test_normalize_permissions_ignora_chaves_desconhecidas():
    resultado = normalize_permissions({"dashboard": True, "inventada": True})
    assert resultado is not None
    assert resultado["dashboard"] is True
    assert "inventada" not in resultado


def test_contador_restrito_nao_gerencia_certificados():
    from app.routers import empresas

    empresas._exige_gestao_certificados({"role": "admin", "permissions": {}})
    empresas._exige_gestao_certificados({"role": "gestor", "permissions": {}})
    # Legado continua podendo.
    empresas._exige_gestao_certificados({"role": "contador", "permissions": None})
    with pytest.raises(HTTPException) as exc:
        empresas._exige_gestao_certificados({"role": "contador", "permissions": {}})
    assert exc.value.status_code == 403


def test_isolamento_entre_gestores_e_limite():
    gestor1 = {"id": "g1", "role": "gestor", "max_contadores": 2}
    gestor2 = {"id": "g2", "role": "gestor", "max_contadores": 2}
    contador = {"id": "c1", "role": "contador", "created_by": "g1"}
    assert can_manage(gestor1, contador)
    assert not can_manage(gestor2, contador)
    assert can_manage({"id": "a1", "role": "admin"}, contador)
    assert not can_manage(contador, contador)

    enforce_limit(gestor1, 1)
    with pytest.raises(HTTPException) as exc:
        enforce_limit(gestor1, 2)
    assert exc.value.status_code == 403
    # Admin não tem limite.
    enforce_limit({"id": "a1", "role": "admin"}, 999)


def test_codigo_gerado_so_guarda_hash_e_uso_unico():
    client = FakeClient()
    raw = license_code_service.generate_code(
        client, user_id="u1", role_scope="contador", generated_by="g1"
    )
    assert raw.startswith("MYXML-")
    assert len(_codes(client)) == 1
    assert _codes(client)[0]["code_hash"] != raw
    assert _codes(client)[0]["status"] == "disponivel"

    result = license_code_service.bind_code(
        client,
        user_id="u1",
        user_role="contador",
        code=raw,
        user_agent="Mozilla/5.0 Windows Chrome/120",
    )
    assert result["token"]
    assert _codes(client)[0]["status"] == "usado"
    assert client.store["user_machines"][0]["identifier_hash"] == device_service.token_hash(
        result["token"]
    )

    with pytest.raises(HTTPException) as exc:
        license_code_service.bind_code(
            client,
            user_id="u1",
            user_role="contador",
            code=raw,
            user_agent="Mozilla/5.0 Windows Chrome/120",
        )
    assert exc.value.status_code == 400


def test_novo_codigo_revoga_anterior():
    client = FakeClient()
    antigo = license_code_service.generate_code(
        client, user_id="u1", role_scope="contador", generated_by="g1"
    )
    novo = license_code_service.generate_code(
        client, user_id="u1", role_scope="contador", generated_by="g1"
    )
    assert antigo != novo
    with pytest.raises(HTTPException):
        license_code_service.bind_code(
            client,
            user_id="u1",
            user_role="contador",
            code=antigo,
            user_agent="UA",
        )
    result = license_code_service.bind_code(
        client,
        user_id="u1",
        user_role="contador",
        code=novo,
        user_agent="UA",
    )
    assert result["machine"]["id"]


def test_codigo_de_escopo_diferente_nao_vale():
    client = FakeClient()
    raw = license_code_service.generate_code(
        client, user_id="u1", role_scope="gestor", generated_by="admin"
    )
    with pytest.raises(HTTPException) as exc:
        license_code_service.bind_code(
            client,
            user_id="u1",
            user_role="contador",
            code=raw,
            user_agent="UA",
        )
    assert exc.value.status_code == 400


def test_bloqueio_temporario_apos_tentativas_erradas():
    client = FakeClient()
    raw = license_code_service.generate_code(
        client, user_id="u1", role_scope="contador", generated_by="g1"
    )
    for _ in range(5):
        with pytest.raises(HTTPException):
            license_code_service.bind_code(
                client,
                user_id="u1",
                user_role="contador",
                code="MYXML-AAAA-AAAA-AAAA-AAAA",
                user_agent="UA",
            )
    with pytest.raises(HTTPException) as exc:
        license_code_service.bind_code(
            client,
            user_id="u1",
            user_role="contador",
            code=raw,
            user_agent="UA",
        )
    assert exc.value.status_code == 429


def test_maquina_valida_somente_com_o_token_original():
    client = FakeClient()
    machine = device_service.create_machine(client, "u1", "token-secreto", "UA")
    assert device_service.find_machine(client, "u1", "token-secreto")["id"] == machine["id"]
    assert device_service.find_machine(client, "u1", "outro-token") is None
    # O banco não guarda o token em texto puro.
    assert client.store["user_machines"][0]["identifier_hash"] != "token-secreto"


def test_profiles_cache_invalida_ao_mutar(monkeypatch):
    """Regressao: lista de perfis tem cache de 60 seg; mutacoes devem invalida-lo.

    Sem invalidar, um perfil apagado/criado/editado continuava aparecendo (ou
    nao aparecia) ate o TTL expirar, dando a impressao de que a acao nao teve
    efeito.
    """
    from app.routers import profiles as profiles_router
    from app.services import profile_service

    fake_client = object()
    monkeypatch.setattr(profiles_router.settings, "mock_mode", False)
    monkeypatch.setattr(profiles_router, "get_supabase_admin", lambda: fake_client)

    def _seed_cache():
        profiles_router._PROFILES_CACHE["actor-1"] = (9999999999.0, {"items": [{"id": "stale"}]})
        profiles_router._PROFILES_CACHE["actor-2"] = (9999999999.0, {"items": [{"id": "other"}]})

    actor = {"id": "admin-1", "role": "admin"}

    # create
    _seed_cache()
    monkeypatch.setattr(profile_service, "create_profile", lambda *a, **k: {"profile": {"id": "new"}})
    profiles_router.criar_perfil(
        payload=SimpleNamespace(model_dump=lambda: {"full_name": "N", "email": "e@e.com"}),
        request=SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"), headers={}),
        actor=actor,
    )
    assert profiles_router._PROFILES_CACHE == {}

    # update
    _seed_cache()
    monkeypatch.setattr(profile_service, "update_profile", lambda *a, **k: {"id": "u1"})
    profiles_router.atualizar_perfil(
        user_id="u1",
        payload=SimpleNamespace(model_dump=lambda: {"full_name": "Novo"}),
        actor=actor,
    )
    assert profiles_router._PROFILES_CACHE == {}

    # delete
    _seed_cache()
    monkeypatch.setattr(profile_service, "delete_profile", lambda *a, **k: None)
    profiles_router.excluir_perfil(user_id="u1", actor=actor)
    assert profiles_router._PROFILES_CACHE == {}
