"""Propriedade do certificado e autorização da busca automática."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.config import settings
from app.services import certificate_vault
from app.services.certificate_access import (
    authorizable_company_ids,
    can_authorize_certificate,
)


class FakeQuery:
    def __init__(self, store: dict[str, list[dict]], table: str):
        self.store = store
        self.table = table
        self.op = "select"
        self.payload = None
        self.filters: list[tuple[str, object]] = []
        self._limit: int | None = None
        self._single = False

    def select(self, *_args, **_kwargs):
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

    def upsert(self, payload, **_kwargs):
        self.op = "upsert"
        self.payload = payload
        return self

    def eq(self, key, value):
        self.filters.append((key, value))
        return self

    def in_(self, key, values):
        self.filters.append((key, ("in", list(values))))
        return self

    def order(self, *_args, **_kwargs):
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
                if row.get("company_id") == data.get("company_id"):
                    row.update(data)
                    return SimpleNamespace(data=[dict(row)])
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
            kept = [row for row in rows if not self._matches(row)]
            removed = len(rows) - len(kept)
            self.store[self.table] = kept
            return SimpleNamespace(data=[{}] * removed)
        selected = [dict(row) for row in rows if self._matches(row)]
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


def _store() -> dict[str, list[dict]]:
    return {
        "companies": [
            {"id": "pirassununga", "razao_social": "Clube Pirassununga"},
            {"id": "empresa-admin", "razao_social": "Empresa do Admin"},
        ],
        "company_certificates": [
            {"company_id": "pirassununga", "uploaded_by": "gestor-1"},
            {"company_id": "empresa-admin", "uploaded_by": "admin-1"},
        ],
        "company_members": [
            {"company_id": "pirassununga", "user_id": "gestor-1", "role": "gestor"},
            {"company_id": "pirassununga", "user_id": "contador-1", "role": "contador"},
            {"company_id": "pirassununga", "user_id": "contador-2", "role": "contador"},
            {"company_id": "pirassununga", "user_id": "gestor-2", "role": "gestor"},
            {"company_id": "empresa-admin", "user_id": "admin-1", "role": "admin"},
        ],
        "profile_certificates": [
            {
                "company_id": "pirassununga",
                "user_id": "contador-1",
                "created_by": "gestor-1",
            },
            {
                "company_id": "pirassununga",
                "user_id": "contador-2",
                "created_by": "admin-1",
            },
        ],
        "document_sync_schedules": [],
        "document_sync_configs": [],
        "document_sync_jobs": [],
    }


def test_gestor_dono_autoriza_mas_admin_nao_tem_autorizacao_implicita():
    client = FakeClient(_store())
    gestor = {"id": "gestor-1", "role": "gestor"}
    admin = {"id": "admin-1", "role": "admin"}
    assert can_authorize_certificate(gestor, "pirassununga", client)
    assert not can_authorize_certificate(admin, "pirassununga", client)


def test_admin_dono_do_certificado_pode_autorizar():
    client = FakeClient(_store())
    admin = {"id": "admin-1", "role": "admin"}
    assert can_authorize_certificate(admin, "empresa-admin", client)
    assert "empresa-admin" in authorizable_company_ids(admin, client)
    assert "pirassununga" not in authorizable_company_ids(admin, client)


def test_admin_e_gestor_gerenciam_certificado_legado_sem_proprietario():
    store = _store()
    store["company_certificates"].append({"company_id": "empresa-legada", "uploaded_by": None})
    store["companies"].append({"id": "empresa-legada", "razao_social": "Empresa legada"})
    store["company_members"].append({"company_id": "empresa-legada", "user_id": "gestor-2", "role": "gestor"})
    client = FakeClient(store)

    assert can_authorize_certificate({"id": "gestor-2", "role": "gestor"}, "empresa-legada", client)
    assert can_authorize_certificate({"id": "admin-1", "role": "admin"}, "empresa-legada", client)


def test_contador_so_autoriza_se_compartilhado_pelo_dono_do_certificado():
    client = FakeClient(_store())
    contador_compartilhado = {"id": "contador-1", "role": "contador"}
    contador_compartilhado_por_admin = {"id": "contador-2", "role": "contador"}
    outro_gestor = {"id": "gestor-2", "role": "gestor"}
    assert can_authorize_certificate(contador_compartilhado, "pirassununga", client)
    assert not can_authorize_certificate(contador_compartilhado_por_admin, "pirassununga", client)
    assert not can_authorize_certificate(outro_gestor, "pirassununga", client)


def test_endpoint_authorize_bloqueia_admin_para_certificado_do_gestor(monkeypatch):
    from app.routers import sync

    client = FakeClient(_store())
    monkeypatch.setattr(settings, "mock_mode", False)
    monkeypatch.setattr(sync, "get_supabase_admin", lambda: client)
    admin = {"id": "admin-1", "role": "admin"}

    with pytest.raises(HTTPException) as exc:
        sync.authorize_automatic_search(
            {
                "company_id": "pirassununga",
                "fingerprints_sha256": ["fp-pirassununga"],
                "consent": {"accepted": True},
            },
            request=None,
            user=admin,
        )

    assert exc.value.status_code == 403
    assert client.store["document_sync_schedules"] == []
    assert client.store["document_sync_configs"] == []


def test_endpoint_empresas_authorizable_respeita_dono_e_compartilhamento(monkeypatch):
    from app.routers import empresas

    client = FakeClient(_store())
    monkeypatch.setattr(settings, "mock_mode", False)
    monkeypatch.setattr(empresas, "get_supabase_admin", lambda: client)

    admin = {"id": "admin-1", "role": "admin"}
    gestor = {"id": "gestor-1", "role": "gestor"}
    contador_compartilhado = {"id": "contador-1", "role": "contador"}
    contador_negado = {"id": "contador-2", "role": "contador"}

    assert [
        row["id"] for row in empresas.listar_empresas(scope="authorizable", user=admin)
    ] == ["empresa-admin"]
    assert [
        row["id"] for row in empresas.listar_empresas(scope="authorizable", user=gestor)
    ] == ["pirassununga"]
    assert [
        row["id"]
        for row in empresas.listar_empresas(scope="authorizable", user=contador_compartilhado)
    ] == ["pirassununga"]
    assert empresas.listar_empresas(scope="authorizable", user=contador_negado) == []


def test_endpoint_empresas_bloqueia_gestao_de_certificado_de_outro_perfil(monkeypatch):
    from app.routers import empresas

    client = FakeClient(_store())
    monkeypatch.setattr(settings, "mock_mode", False)
    monkeypatch.setattr(empresas, "get_supabase_admin", lambda: client)
    admin = {"id": "admin-1", "role": "admin"}
    gestor = {"id": "gestor-1", "role": "gestor"}
    contador_compartilhado = {"id": "contador-1", "role": "contador"}

    with pytest.raises(HTTPException) as exc:
        empresas.atualizar_empresa(
            "pirassununga",
            {"nome_exibicao": "Tentativa do Admin"},
            user=admin,
        )
    assert exc.value.status_code == 403
    assert client.store["companies"][0]["razao_social"] == "Clube Pirassununga"

    empresas._exige_gerencia_certificado_existente("pirassununga", gestor, client)
    empresas._exige_gerencia_certificado_existente(
        "pirassununga", contador_compartilhado, client
    )
    # Empresa ainda sem certificado pode receber o primeiro upload.
    empresas._exige_gerencia_certificado_existente("nova-empresa", admin, client)


def test_admin_remove_apenas_certificado_e_preserva_empresa(monkeypatch):
    from app.routers import empresas

    client = FakeClient(_store())
    monkeypatch.setattr(settings, "mock_mode", False)
    monkeypatch.setattr(empresas, "get_supabase_admin", lambda: client)
    monkeypatch.setattr(certificate_vault, "get_supabase_admin", lambda: client)

    result = empresas.excluir_certificado(
        "pirassununga",
        user={"id": "admin-1", "role": "admin"},
    )

    assert result["message"] == "Certificado removido. A empresa foi mantida."
    assert any(row["id"] == "pirassununga" for row in client.store["companies"])
    assert not any(row["company_id"] == "pirassununga" for row in client.store["company_certificates"])
    assert not any(row["company_id"] == "pirassununga" for row in client.store["profile_certificates"])


def test_endpoint_empresas_authorizable_escopo_invalido(monkeypatch):
    from app.routers import empresas

    monkeypatch.setattr(settings, "mock_mode", False)
    with pytest.raises(HTTPException) as exc:
        empresas.listar_empresas(scope="outro", user={"id": "admin-1", "role": "admin"})
    assert exc.value.status_code == 422


def test_save_do_certificado_registra_quem_cadastrou(monkeypatch):
    client = FakeClient({})
    monkeypatch.setattr(certificate_vault, "get_supabase_admin", lambda: client)
    saved = certificate_vault.save(
        "pirassununga",
        b"pfx-fake",
        "senha",
        "12345678000190",
        "Clube Pirassununga",
        "2027-01-01",
        uploaded_by="gestor-1",
    )
    assert saved["uploaded_by"] == "gestor-1"
    assert client.store["company_certificates"][0]["uploaded_by"] == "gestor-1"
