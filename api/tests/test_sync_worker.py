"""Worker da fila de sincronização — testes com Supabase e runners simulados."""

from __future__ import annotations

import pytest

from app.config import settings
from app.services import sefaz_throttle
from app.workers import sync_worker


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
        self.limite: int | None = None

    def select(self, _colunas: str = "*"):
        self.operacao = "select"
        return self

    def insert(self, payload: dict):
        self.operacao = "insert"
        self.payload = payload
        return self

    def upsert(self, payload: dict, on_conflict=None, **_kwargs):
        self.operacao = "upsert"
        self.payload = payload
        self.on_conflict = on_conflict
        return self

    def update(self, payload: dict):
        self.operacao = "update"
        self.payload = payload
        return self

    def eq(self, coluna: str, valor):
        self.filtros[coluna] = valor
        return self

    def order(self, _coluna: str, desc: bool = False):
        return self

    def maybe_single(self):
        return self

    def limit(self, n: int):
        self.limite = n
        return self

    def execute(self) -> FakeResponse:
        registros = self.linhas.setdefault(self.tabela, [])
        if self.operacao == "insert":
            item = dict(self.payload)
            item.setdefault("id", f"new-{len(registros) + 1}")
            registros.append(item)
            return FakeResponse([dict(item)])
        if self.operacao == "upsert":
            payload = dict(self.payload)
            if self.on_conflict:
                chaves = [c.strip() for c in str(self.on_conflict).split(",")]
                for item in registros:
                    if all(item.get(k) == payload.get(k) for k in chaves):
                        item.update(payload)
                        return FakeResponse([dict(item)])
            item = dict(payload)
            item.setdefault("id", f"new-{len(registros) + 1}")
            registros.append(item)
            return FakeResponse([dict(item)])
        if self.operacao == "update":
            atualizados = []
            for item in registros:
                if all(item.get(k) == v for k, v in self.filtros.items()):
                    item.update(self.payload)
                    atualizados.append(dict(item))
            return FakeResponse(atualizados)
        encontrados = [
            item for item in registros
            if all(item.get(k) == v for k, v in self.filtros.items())
        ]
        if self.limite is not None:
            encontrados = encontrados[: self.limite]
        return FakeResponse([dict(i) for i in encontrados])


class FakeClient:
    def __init__(self):
        self.linhas: dict[str, list[dict]] = {}

    def from_(self, tabela: str) -> FakeQuery:
        return FakeQuery(tabela, self.linhas)


@pytest.fixture
def client(monkeypatch):
    # Testes não devem usar Supabase real nem throttle; o client é simulado.
    monkeypatch.setattr(settings, "sefaz_throttle_enabled", False)
    return FakeClient()


def _job(cliente: FakeClient, **campos) -> dict:
    job = {
        "id": "job-1",
        "company_id": "co-1",
        "document_type": "nfe_recebida",
        "status": "queued",
        "attempts": 0,
        "created_at": "2026-12-05T12:00:00+00:00",
        "requested_by": "user-1",
    }
    job.update(campos)
    cliente.linhas.setdefault("document_sync_jobs", []).append(job)
    return job


def test_worker_desligado_nao_reenfileira_agendamentos(client, monkeypatch):
    # Jobs já enfileirados representam autorização explícita e devem ser processados;
    # a flag controla apenas o reagendamento automático de 3 em 3h.
    monkeypatch.setattr(settings, "auto_sync_enabled", False)
    chamadas = []
    monkeypatch.setattr(sync_worker, "_enqueue_due_schedules", lambda _client: chamadas.append(1) or 0)
    monkeypatch.setattr(sync_worker, "_executar_job", lambda _job, _client: {"status": "completed"})
    _job(client)
    assert sync_worker.executar_lote(client=client) == 1
    assert chamadas == []


def test_job_bloqueado_pelo_throttle_nao_e_pegado(client, monkeypatch):
    monkeypatch.setattr(settings, "auto_sync_enabled", True)
    _job(client)

    def bloquear(*_args, **_kwargs):
        raise sefaz_throttle.ThrottleBlocked(
            __import__("datetime").datetime.now(__import__("datetime").timezone.utc),
            "137",
        )

    monkeypatch.setattr(sefaz_throttle, "check", bloquear)
    assert sync_worker.claim_job(client) is None
    assert client.linhas["document_sync_jobs"][0]["status"] == "queued"


def test_update_condicional_impede_segunda_claims(client):
    _job(client)
    primeiro = sync_worker.claim_job(client)
    assert primeiro is not None
    assert sync_worker.claim_job(client) is None


def test_tipo_nao_suportado_e_marcado_como_falha(client, monkeypatch):
    monkeypatch.setattr(settings, "auto_sync_enabled", True)
    _job(client, document_type="tipo_invalido")
    assert sync_worker.executar_lote(client=client) == 1
    job = client.linhas["document_sync_jobs"][0]
    assert job["status"] == "failed"
    assert "nao executa" in job["error_message"]


def test_detecta_bloqueio_656_pela_mensagem_da_execucao(client):
    client.linhas["nfe_download_runs"] = [{
        "id": "run-1",
        "status": "com_erros",
        "mensagem": "0 nota(s) nova(s) ate o NSU 0. A busca parou no NSU 1 por limite da SEFAZ; aguarde a liberacao.",
    }]
    job = {"document_type": "nfe_recebida"}
    desfecho = {"status": "completed", "result": {"run_id": "run-1"}}

    bloqueado, motivo = sync_worker._resultado_bloqueado_ou_falha(client, job, desfecho)

    assert bloqueado is True
    assert "limite" in motivo.lower()


def test_com_erros_sem_bloqueio_nao_pausa_o_ciclo(client):
    client.linhas["nfe_download_runs"] = [{
        "id": "run-2",
        "status": "com_erros",
        "mensagem": "1 nota(s) nova(s) ate o NSU 10. XML invalido no NSU 11.",
    }]
    job = {"document_type": "nfe_recebida"}
    desfecho = {"status": "completed", "result": {"run_id": "run-2"}}

    bloqueado, _motivo = sync_worker._resultado_bloqueado_ou_falha(client, job, desfecho)

    assert bloqueado is False


def test_busca_automatica_nfe_recebida_nao_aplica_janela_manual(client, monkeypatch):
    chamadas = []
    monkeypatch.setattr(
        sync_worker.nfe_runner,
        "executar",
        lambda run_id, **kwargs: chamadas.append((run_id, kwargs)),
    )
    from app.services import nfe_reconciliacao_service

    monkeypatch.setattr(
        nfe_reconciliacao_service,
        "processar_pendencias",
        lambda **_kwargs: {"ok": True},
    )
    job = {
        "id": "job-auto",
        "company_id": "co-1",
        "document_type": "nfe_recebida",
        "reason": "auto_cycle",
        "requested_by": "user-1",
    }

    desfecho = sync_worker._executar_nfe_recebida(job, client)

    assert desfecho["status"] == "completed"
    assert chamadas == [("new-1", {"aplicar_janela_emissao": False})]


def test_estado_do_throttle_sobrevive_a_nova_instancia_do_worker(client, monkeypatch):
    monkeypatch.setattr(settings, "sefaz_throttle_enabled", True)
    sefaz_throttle.registrar_resposta(
        "co-1", "nfe_recebida", "137",
        agora=__import__("datetime").datetime(2026, 12, 5, 12, 0, tzinfo=__import__("datetime").timezone.utc),
        jitter_segundos=0,
        client=client,
    )
    # "Novo worker" recebe o mesmo cliente de banco: o estado vem do banco, não da memória.
    novo_estado = sefaz_throttle.estado("co-1", "nfe_recebida", client)
    assert novo_estado["ultimo_cstat"] == "137"
    assert novo_estado["liberado_as"]


def test_encerrar_jobs_orfaos_libera_jobs_travados(client):
    from datetime import datetime, timedelta, timezone

    agora = datetime(2026, 12, 19, 1, 0, tzinfo=timezone.utc)
    _job(
        client,
        id="job-antigo",
        status="running",
        started_at=(agora - timedelta(minutes=31)).isoformat(),
    )
    _job(
        client,
        id="job-recente",
        status="running",
        started_at=(agora - timedelta(minutes=5)).isoformat(),
    )
    _job(client, id="job-fila", status="queued")

    encerrados = sync_worker._encerrar_jobs_orfaos(client, agora=agora)

    assert encerrados == 1
    por_id = {j["id"]: j for j in client.linhas["document_sync_jobs"]}
    assert por_id["job-antigo"]["status"] == "failed"
    assert por_id["job-antigo"]["finished_at"]
    assert "interrompida" in por_id["job-antigo"]["error_message"].lower()
    assert por_id["job-recente"]["status"] == "running"
    assert por_id["job-fila"]["status"] == "queued"


def test_executar_lote_encerra_job_orfao_e_processa_a_fila(client, monkeypatch):
    monkeypatch.setattr(settings, "auto_sync_enabled", False)
    _job(
        client,
        id="job-travado",
        status="running",
        started_at="2026-12-18T00:00:00+00:00",
    )
    _job(client, id="job-novo", status="queued", created_at="2026-12-19T00:00:00+00:00")
    monkeypatch.setattr(
        sync_worker, "_executar_job", lambda _job, _client: {"status": "completed"}
    )

    assert sync_worker.executar_lote(client=client) == 1

    por_id = {j["id"]: j for j in client.linhas["document_sync_jobs"]}
    assert por_id["job-travado"]["status"] == "failed"
    assert por_id["job-novo"]["status"] == "completed"
