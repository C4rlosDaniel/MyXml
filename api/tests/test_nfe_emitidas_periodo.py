"""Busca de NF-e emitida por periodo: filtro local e criacao da execucao."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.config import settings
from app.routers import nfe_emitidas
from app.security import get_current_user

CHAVE_A = "35261130720420000294550010000000011000000019"
CHAVE_B = "35261130720420000294550010000000011000000020"


class FakeQuery:
    def __init__(self, store: dict[str, list[dict]], table: str):
        self.store = store
        self.table = table
        self.op = "select"
        self.payload: dict | None = None
        self.filters: list[tuple[str, str, object]] = []
        self._limit: int | None = None

    def select(self, *_args, **_kwargs):
        self.op = "select"
        return self

    def insert(self, payload):
        self.op = "insert"
        self.payload = payload
        return self

    def eq(self, key, value):
        self.filters.append(("eq", key, value))
        return self

    def gte(self, key, value):
        self.filters.append(("gte", key, value))
        return self

    def lte(self, key, value):
        self.filters.append(("lte", key, value))
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, value):
        self._limit = int(value)
        return self

    def _matches(self, row: dict) -> bool:
        for op, key, value in self.filters:
            atual = row.get(key)
            if op == "eq" and atual != value:
                return False
            if op == "gte" and (atual is None or str(atual) < str(value)):
                return False
            if op == "lte" and (atual is None or str(atual) > str(value)):
                return False
        return True

    def execute(self):
        rows = self.store.setdefault(self.table, [])
        if self.op == "insert":
            data = dict(self.payload or {})
            data.setdefault("id", "run-1")
            rows.append(data)
            return SimpleNamespace(data=[dict(data)])
        encontrados = [row for row in rows if self._matches(row)]
        if self._limit is not None:
            encontrados = encontrados[: self._limit]
        return SimpleNamespace(data=[dict(row) for row in encontrados])


class FakeClient:
    def __init__(self, store: dict[str, list[dict]] | None = None):
        self.store = store or {}

    def from_(self, table: str) -> FakeQuery:
        return FakeQuery(self.store, table)


def test_normalizar_data_limites_do_dia():
    assert nfe_emitidas._normalizar_data("2026-12-01") == "2026-12-01T00:00:00"
    assert (
        nfe_emitidas._normalizar_data("2026-12-01", fim=True)
        == "2026-12-01T23:59:59.999999"
    )
    assert nfe_emitidas._normalizar_data(None) is None


def test_normalizar_data_invalida():
    with pytest.raises(HTTPException) as erro:
        nfe_emitidas._normalizar_data("01/12/2026")
    assert erro.value.status_code == 422


def test_periodo_rejeita_ordem_invertida():
    with pytest.raises(HTTPException) as erro:
        nfe_emitidas._periodo(
            {"data_inicial": "2026-12-10", "data_final": "2026-12-01"}
        )
    assert erro.value.status_code == 422


def test_chaves_do_periodo_filtra_deduplica_e_ignora_invalidas():
    client = FakeClient({
        "nfe_emitidas_notes": [
            {"company_id": "empresa-1", "chave": CHAVE_A, "emitida_em": "2026-12-02T10:00:00"},
            {"company_id": "empresa-1", "chave": CHAVE_A, "emitida_em": "2026-12-03T10:00:00"},
            {"company_id": "empresa-1", "chave": CHAVE_B, "emitida_em": "2026-12-04T10:00:00"},
            {"company_id": "empresa-1", "chave": "123", "emitida_em": "2026-12-04T11:00:00"},
            {"company_id": "empresa-2", "chave": "35261130720420000294550010000000011000000021", "emitida_em": "2026-12-04T10:00:00"},
        ]
    })

    chaves = nfe_emitidas._chaves_do_periodo(
        client, "empresa-1", date(2026, 12, 1), date(2026, 12, 31)
    )

    assert chaves == [CHAVE_A, CHAVE_B]


def _preparar_endpoint(monkeypatch, store: dict[str, list[dict]]):
    client = FakeClient(store)
    executados: list[str] = []

    monkeypatch.setattr(nfe_emitidas, "get_supabase_admin", lambda: client)
    monkeypatch.setattr(nfe_emitidas.nfe_emitidas_runner, "marcar_interrompidas", lambda *_a, **_k: 0)
    monkeypatch.setattr(
        nfe_emitidas.nfe_emitidas_runner, "executar", lambda job_id: executados.append(job_id)
    )
    monkeypatch.setattr(settings, "nfe_enabled", True)
    monkeypatch.setattr(settings, "mock_mode", False)

    from app.main import app

    app.dependency_overrides[get_current_user] = lambda: {"id": "user-1", "role": "admin"}
    return client, executados, app


def test_endpoint_periodo_cria_execucao_por_periodo(monkeypatch):
    store = {
        "nfe_emitidas_notes": [
            {"company_id": "empresa-1", "chave": CHAVE_A, "emitida_em": "2026-12-02T10:00:00"},
            {"company_id": "empresa-1", "chave": CHAVE_B, "emitida_em": "2026-12-04T10:00:00"},
        ]
    }
    client, executados, app = _preparar_endpoint(monkeypatch, store)

    from fastapi.testclient import TestClient

    try:
        resposta = TestClient(app).post(
            "/nfe/emitidas/consultas/periodo",
            json={
                "company_id": "empresa-1",
                "data_inicial": "2026-12-01",
                "data_final": "2026-12-31",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["iniciada"] is True
    assert corpo["total"] == 2
    run = client.store["nfe_emitidas_runs"][0]
    assert run["modo"] == "por_periodo"
    assert run["data_inicial"] == "2026-12-01"
    assert run["data_final"] == "2026-12-31"
    assert run["chaves"] == [CHAVE_A, CHAVE_B]
    assert executados == ["run-1"]


def test_endpoint_periodo_sem_chaves_nao_cria_execucao(monkeypatch):
    client, executados, app = _preparar_endpoint(monkeypatch, {"nfe_emitidas_notes": []})

    from fastapi.testclient import TestClient

    try:
        resposta = TestClient(app).post(
            "/nfe/emitidas/consultas/periodo",
            json={
                "company_id": "empresa-1",
                "data_inicial": "2026-12-01",
                "data_final": "2026-12-31",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["iniciada"] is False
    assert corpo["total"] == 0
    assert "nfe_emitidas_runs" not in client.store
    assert executados == []
