"""Throttle único de SEFAZ — regras oficiais NT 2014.002 v1.40 (mock, sem rede)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.config import settings
from app.services import sefaz_throttle as throttle

EMPRESA = "co-1"
TIPO = "nfe_recebida"


class FakeResponse:
    def __init__(self, data):
        self.data = data


class FakeQuery:
    def __init__(self, tabela: str, linhas: dict):
        self.tabela = tabela
        self.linhas = linhas
        self.filtros: dict[str, object] = {}
        self.operacao = ""
        self.payload: dict | None = None
        self.on_conflict: str | None = None

    def select(self, _colunas: str = "*"):
        self.operacao = "select"
        return self

    def upsert(self, payload: dict, on_conflict=None, **_kwargs):
        self.operacao = "upsert"
        self.payload = payload
        self.on_conflict = on_conflict
        return self

    def eq(self, coluna: str, valor):
        self.filtros[coluna] = valor
        return self

    def maybe_single(self):
        return self

    def execute(self) -> FakeResponse:
        registros = self.linhas.setdefault(self.tabela, [])
        if self.operacao == "upsert":
            chave = (self.payload["company_id"], self.payload["document_type"])
            for item in registros:
                if (item["company_id"], item["document_type"]) == chave:
                    item.update(self.payload)
                    break
            else:
                registros.append(dict(self.payload))
            return FakeResponse([dict(self.payload)])

        encontrados = [
            item for item in registros
            if all(item.get(k) == v for k, v in self.filtros.items())
        ]
        return FakeResponse([dict(encontrados[0])] if encontrados else [])


class FakeClient:
    def __init__(self):
        self.linhas: dict[str, list[dict]] = {}

    def from_(self, tabela: str) -> FakeQuery:
        return FakeQuery(tabela, self.linhas)


@pytest.fixture
def client(monkeypatch):
    fake = FakeClient()
    monkeypatch.setattr(throttle, "get_supabase_admin", lambda: fake)
    monkeypatch.setattr(settings, "sefaz_throttle_enabled", True)
    return fake


def test_137_bloqueia_nova_consulta_dentro_do_intervalo(client):
    agora = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    throttle.registrar_resposta(EMPRESA, TIPO, "137", agora=agora, jitter_segundos=0, client=client)

    with pytest.raises(throttle.ThrottleBlocked) as erro:
        throttle.check(EMPRESA, TIPO, agora=agora + timedelta(minutes=64), client=client)
    assert "liberada" in str(erro.value)

    # 65 min = 60 oficiais + 5 de margem.
    throttle.check(EMPRESA, TIPO, agora=agora + timedelta(minutes=66), client=client)


def test_ultnsu_igual_maxnsu_usa_mesma_regra_do_137(client):
    agora = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    throttle.registrar_resposta(EMPRESA, TIPO, "137", agora=agora, jitter_segundos=0, client=client)
    estado = throttle.estado(EMPRESA, TIPO, client)
    liberado = datetime.fromisoformat(estado["liberado_em"])
    assert liberado - agora == timedelta(minutes=65)


def test_656_aplica_backoff_crescente_e_pausa_apos_tres(client):
    agora = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    tempos = []
    for _ in range(3):
        throttle.registrar_resposta(EMPRESA, TIPO, "656", agora=agora, jitter_segundos=0, client=client)
        estado = throttle.estado(EMPRESA, TIPO, client)
        tempos.append(datetime.fromisoformat(estado["liberado_em"]) - agora)

    assert tempos[1] > tempos[0]
    assert tempos[2] > tempos[1]
    estado = throttle.estado(EMPRESA, TIPO, client)
    assert estado["pausado"] is True
    assert estado["consecutive_656"] == 3


def test_resposta_138_reseta_contador_de_656(client):
    agora = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    throttle.registrar_resposta(EMPRESA, TIPO, "656", agora=agora, jitter_segundos=0, client=client)
    throttle.registrar_resposta(EMPRESA, TIPO, "138", agora=agora, jitter_segundos=0, client=client)
    estado = throttle.estado(EMPRESA, TIPO, client)
    assert estado["consecutive_656"] == 0
    assert estado["pausado"] is False


def test_reserva_grava_ultima_tentativa(client):
    throttle.reserve(EMPRESA, TIPO, client)
    linha = client.linhas["sefaz_throttle_state"][0]
    assert linha["last_attempt_at"] is not None


def test_throttle_desligado_nao_bloqueia(client, monkeypatch):
    monkeypatch.setattr(settings, "sefaz_throttle_enabled", False)
    throttle.registrar_resposta(EMPRESA, TIPO, "137", client=client)
    throttle.check(EMPRESA, TIPO, client=client)
