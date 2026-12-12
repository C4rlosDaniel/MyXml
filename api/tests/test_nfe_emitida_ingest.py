"""Ingestão de chaves de NF-e emitida (token por empresa e lote)."""

from __future__ import annotations

import io
import zipfile
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.routers import nfe_emitidas
from app.security import get_current_user
from app.services import nfe_emitida_ingest

CNPJ = "30720420000294"


def _chave(numero: str = "000000001", cnpj: str = CNPJ, modelo: str = "55") -> str:
    base = "35" + "2611" + cnpj + modelo + "001" + numero + "1" + "00000001"
    return base + nfe_emitida_ingest._dv_chave(base)


CHAVE_A = _chave("000000001")
CHAVE_B = _chave("000000002")


class FakeQuery:
    def __init__(self, store: dict[str, list[dict]], table: str):
        self.store = store
        self.table = table
        self.op = "select"
        self.payload: dict | list | None = None
        self.filters: list[tuple[str, str, object]] = []
        self._limit: int | None = None
        self._maybe_single = False
        self._order: tuple[str, bool] | None = None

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

    def eq(self, key, value):
        self.filters.append(("eq", key, value))
        return self

    def in_(self, key, values):
        self.filters.append(("in", key, list(values)))
        return self

    def is_(self, key, value):
        self.filters.append(("is", key, value))
        return self

    def order(self, key, desc: bool = False):
        self._order = (key, bool(desc))
        return self

    def limit(self, value):
        self._limit = int(value)
        return self

    def maybe_single(self):
        self._maybe_single = True
        return self

    def _matches(self, row: dict) -> bool:
        for op, key, value in self.filters:
            atual = row.get(key)
            if op == "eq" and atual != value:
                return False
            if op == "in" and atual not in value:
                return False
            if op == "is" and atual is not value:
                return False
        return True

    def _selecionados(self) -> list[dict]:
        linhas = [row for row in self.store.setdefault(self.table, []) if self._matches(row)]
        if self._order:
            chave, desc = self._order
            linhas.sort(key=lambda row: str(row.get(chave) or ""), reverse=desc)
        return linhas

    def execute(self):
        rows = self.store.setdefault(self.table, [])
        if self.op == "insert":
            payload = self.payload or {}
            itens = payload if isinstance(payload, list) else [payload]
            criados = []
            for item in itens:
                data = dict(item)
                data.setdefault("id", f"{self.table}-{len(rows) + 1}")
                rows.append(data)
                criados.append(dict(data))
            return SimpleNamespace(data=criados)
        if self.op == "update":
            atualizados = []
            for row in rows:
                if self._matches(row):
                    row.update(self.payload or {})
                    atualizados.append(dict(row))
            return SimpleNamespace(data=atualizados)

        encontrados = self._selecionados()
        if self._limit is not None:
            encontrados = encontrados[: self._limit]
        if self._maybe_single:
            return SimpleNamespace(data=encontrados[0] if encontrados else None)
        return SimpleNamespace(data=[dict(row) for row in encontrados])


class FakeClient:
    def __init__(self, store: dict[str, list[dict]] | None = None):
        self.store = store if store is not None else {}

    def from_(self, table: str) -> FakeQuery:
        return FakeQuery(self.store, table)


def _preparar(monkeypatch, store: dict[str, list[dict]]):
    client = FakeClient(store)
    executados: list[str] = []
    monkeypatch.setattr(nfe_emitidas, "get_supabase_admin", lambda: client)
    monkeypatch.setattr(
        nfe_emitidas.nfe_emitidas_runner, "marcar_interrompidas", lambda *_a, **_k: 0
    )
    monkeypatch.setattr(
        nfe_emitidas.nfe_emitidas_runner,
        "executar",
        lambda job_id: executados.append(job_id),
    )
    monkeypatch.setattr(settings, "nfe_enabled", True)
    monkeypatch.setattr(settings, "mock_mode", False)

    from app.main import app

    return client, executados, app


def test_token_nao_guarda_o_segredo_em_texto():
    token, prefixo, hash_ = nfe_emitida_ingest.gerar_token()

    assert token.startswith(prefixo)
    assert hash_ == nfe_emitida_ingest.hash_token(token)
    assert token not in hash_
    assert nfe_emitida_ingest.hash_token(token) == hash_


def test_extrair_chaves_texto_deduplica_e_aceita_pontuacao():
    texto = f"""
    {CHAVE_A}
    {CHAVE_A}
    chave: {CHAVE_B[:11]}.{CHAVE_B[11:22]}.{CHAVE_B[22:]}
    123
    """

    assert nfe_emitida_ingest.extrair_chaves_texto(texto) == [CHAVE_A, CHAVE_B]


def test_extrair_chaves_zip_com_xml_e_txt():
    buffer = io.BytesIO()
    xml = (
        '<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe">'
        f'<NFe><infNFe Id="NFe{CHAVE_A}"/></NFe>'
        "</nfeProc>"
    )
    with zipfile.ZipFile(buffer, "w") as arquivo:
        arquivo.writestr("nota.xml", xml)
        arquivo.writestr("chaves.txt", CHAVE_B)

    chaves = nfe_emitida_ingest.extrair_chaves_arquivo("lote.zip", buffer.getvalue())

    assert chaves == [CHAVE_A, CHAVE_B]


def test_validacao_rejeita_modelo_cnpj_e_dv():
    assert nfe_emitida_ingest._motivo_invalida(CHAVE_A, CNPJ) is None
    assert "modelo 55" in nfe_emitida_ingest._motivo_invalida(
        _chave(modelo="65"), CNPJ
    )
    assert "CNPJ do emitente" in nfe_emitida_ingest._motivo_invalida(
        _chave(cnpj="11111111111111"), CNPJ
    )
    errada = CHAVE_A[:-1] + ("0" if CHAVE_A[-1] != "0" else "1")
    assert "Digito verificador" in nfe_emitida_ingest._motivo_invalida(errada, CNPJ)


def test_ingerir_cria_execucao_apenas_com_chaves_novas():
    store = {
        "companies": [{"id": "empresa-1", "cnpj": CNPJ}],
        "nfe_emitidas_notes": [
            {"company_id": "empresa-1", "chave": CHAVE_B},
        ],
    }
    client = FakeClient(store)

    resumo = nfe_emitida_ingest.ingerir(
        client,
        company_id="empresa-1",
        chaves=[CHAVE_A, CHAVE_B, CHAVE_A, "123"],
        origem="integracao",
        token_id="token-1",
    )

    assert resumo["ok"] is True
    assert resumo["recebidas"] == 4
    assert resumo["validas"] == 2
    assert resumo["novas"] == 1
    assert resumo["duplicadas"] == 2
    assert resumo["rejeitadas"] == 1
    assert resumo["run_id"] == "nfe_emitidas_runs-1"
    run = store["nfe_emitidas_runs"][0]
    assert run["chaves"] == [CHAVE_A]
    assert run["origem"] == "integracao"
    assert run["token_id"] == "token-1"
    assert run["modo"] == "por_chaves"
    assert store["nfe_emitida_ingest_runs"][0]["total_novas"] == 1


def test_ingerir_nao_cria_execucao_quando_ja_existe_consulta():
    store = {
        "companies": [{"id": "empresa-1", "cnpj": CNPJ}],
        "nfe_emitidas_notes": [],
        "nfe_emitidas_runs": [
            {"id": "run-ativo", "company_id": "empresa-1", "status": "executando"}
        ],
    }
    client = FakeClient(store)

    resumo = nfe_emitida_ingest.ingerir(
        client,
        company_id="empresa-1",
        chaves=[CHAVE_A],
        origem="integracao",
    )

    assert resumo["ok"] is False
    assert resumo["em_andamento"] is True
    assert resumo["run_id"] is None
    assert len(store["nfe_emitidas_runs"]) == 1


def test_endpoint_ingest_exige_token_valido(monkeypatch):
    store = {
        "companies": [{"id": "empresa-1", "cnpj": CNPJ}],
        "nfe_emitida_ingest_tokens": [
            {
                "id": "token-1",
                "company_id": "empresa-1",
                "token_prefix": "abc",
                "token_hash": nfe_emitida_ingest.hash_token("segredo"),
                "revoked_at": None,
            }
        ],
    }
    client, executados, app = _preparar(monkeypatch, store)

    try:
        sem_token = TestClient(app).post(
            "/nfe/emitidas/ingest", json={"chaves": [CHAVE_A]}
        )
        assert sem_token.status_code == 401

        resposta = TestClient(app).post(
            "/nfe/emitidas/ingest",
            json={"chaves": [CHAVE_A]},
            headers={"X-Integration-Token": "segredo"},
        )
    finally:
        app.dependency_overrides.clear()

    assert resposta.status_code == 201
    corpo = resposta.json()
    assert corpo["novas"] == 1
    assert corpo["run_id"] == "nfe_emitidas_runs-1"
    assert executados == ["nfe_emitidas_runs-1"]
    assert client.store["nfe_emitida_ingest_tokens"][0]["last_used_at"]


def test_endpoint_ingest_rejeita_token_revogado(monkeypatch):
    store = {
        "companies": [{"id": "empresa-1", "cnpj": CNPJ}],
        "nfe_emitida_ingest_tokens": [
            {
                "id": "token-1",
                "company_id": "empresa-1",
                "token_prefix": "abc",
                "token_hash": nfe_emitida_ingest.hash_token("segredo"),
                "revoked_at": "2026-01-01T00:00:00+00:00",
            }
        ],
    }
    _client, _executados, app = _preparar(monkeypatch, store)

    try:
        resposta = TestClient(app).post(
            "/nfe/emitidas/ingest",
            json={"chaves": [CHAVE_A]},
            headers={"X-Integration-Token": "segredo"},
        )
    finally:
        app.dependency_overrides.clear()

    assert resposta.status_code == 401


def test_endpoint_importar_lote_cria_execucao(monkeypatch):
    store = {"companies": [{"id": "empresa-1", "cnpj": CNPJ}]}
    client, executados, app = _preparar(monkeypatch, store)
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "user-1",
        "role": "admin",
    }

    try:
        resposta = TestClient(app).post(
            "/nfe/emitidas/importar-lote",
            data={"company_id": "empresa-1"},
            files={"arquivo": ("lote.txt", CHAVE_A.encode(), "text/plain")},
        )
    finally:
        app.dependency_overrides.clear()

    assert resposta.status_code == 201
    corpo = resposta.json()
    assert corpo["novas"] == 1
    assert executados == ["nfe_emitidas_runs-1"]
    assert client.store["nfe_emitidas_runs"][0]["origem"] == "upload_lote"


def test_rotacao_e_revogacao_do_token(monkeypatch):
    store = {"companies": [{"id": "empresa-1", "cnpj": CNPJ}]}
    client, _executados, app = _preparar(monkeypatch, store)
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "user-1",
        "role": "admin",
    }

    try:
        criado = TestClient(app).post(
            "/nfe/emitidas/integracao/token",
            json={"company_id": "empresa-1"},
        )
        status = TestClient(app).get(
            "/nfe/emitidas/integracao", params={"company_id": "empresa-1"}
        )
        revogado = TestClient(app).delete(
            "/nfe/emitidas/integracao/token", params={"company_id": "empresa-1"}
        )
    finally:
        app.dependency_overrides.clear()

    assert criado.status_code == 201
    corpo = criado.json()
    assert corpo["token"]
    assert corpo["prefixo"]

    assert status.status_code == 200
    assert status.json()["token"]["token_prefix"] == corpo["prefixo"]

    assert revogado.status_code == 200
    assert store["nfe_emitida_ingest_tokens"][0]["revoked_at"]
