"""Saúde da busca automática: diagnóstico por empresa/tipo e próxima ação."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.services import sync_health

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)


def _config(**overrides):
    config = {
        "enabled": True,
        "priority_order": list(sync_health.sync_orchestration.DEFAULT_ORDER),
        "type_preferences": [
            {"type": "nfe_recebida", "enabled": True, "position": 0},
            {"type": "nfce", "enabled": True, "position": 1},
            {"type": "nfe_emitida", "enabled": True, "position": 2},
            {"type": "nfse", "enabled": True, "position": 3},
        ],
        "next_type_index": 0,
        "next_run_at": "2026-12-17T13:00:00+00:00",
        "last_cycle_completed_at": "2026-12-17T06:00:00+00:00",
        "manifestacao_ciencia_auto": True,
    }
    config.update(overrides)
    return config


def _certificate(valid_until="2027-02-01T12:00:00+00:00"):
    return {"company_id": "co-1", "valido_ate": valid_until}


def _job(document_type: str, **fields):
    job = {
        "document_type": document_type,
        "status": "completed",
        "created_at": "2026-12-17T11:00:00+00:00",
        "started_at": "2026-12-17T11:01:00+00:00",
        "finished_at": "2026-12-17T11:05:00+00:00",
        "error_message": None,
    }
    job.update(fields)
    return job


def _item(health: dict, document_type: str) -> dict:
    return next(item for item in health["items"] if item["document_type"] == document_type)


@pytest.mark.parametrize(
    ("message", "cstat", "code", "severity"),
    [
        ("SEFAZ bloqueada por throttle: consumo indevido", "656", "sefaz_656", "warning"),
        ("Certificado A1 inválido ou vencido", None, "certificado_invalido", "error"),
        ("Usuário sem permissão para consultar a empresa", None, "sem_permissao", "error"),
        ("Request timed out ao conectar na SEFAZ", None, "sefaz_indisponivel", "warning"),
        ("Erro inesperado no worker", None, "falha", "error"),
    ],
)
def test_classifica_erros_tecnicos_em_mensagens_amigaveis(message, cstat, code, severity):
    issue = sync_health.classify_sync_error(message, cstat=cstat)

    assert issue["code"] == code
    assert issue["severity"] == severity
    assert issue["message"]
    assert issue["action"]["title"]
    assert issue["action"]["description"]


def test_saude_mostra_ultima_tentativa_ultimo_sucesso_e_erro_amigavel():
    health = sync_health.build_health(
        company_id="co-1",
        config=_config(next_type_index=1),
        jobs=[
            _job("nfe_recebida"),
            _job(
                "nfce",
                status="failed",
                created_at="2026-12-17T11:35:00+00:00",
                started_at="2026-12-17T11:40:00+00:00",
                finished_at="2026-12-17T11:41:00+00:00",
                error_message="SEFAZ bloqueada por throttle: 656 consumo indevido",
            ),
        ],
        throttle_rows=[
            {
                "document_type": "nfce",
                "paused": True,
                "last_attempt_at": "2026-12-17T11:40:00+00:00",
                "next_allowed_at": "2026-12-17T13:00:00+00:00",
                "last_cstat": "656",
                "consecutive_656": 3,
                "pause_reason": "SEFAZ bloqueou o CNPJ várias vezes consecutivas (656).",
            }
        ],
        certificate=_certificate(),
        now=NOW,
    )

    nfe = _item(health, "nfe_recebida")
    assert nfe["status"] == "ok"
    assert nfe["last_attempt_at"] == "2026-12-17T11:01:00+00:00"
    assert nfe["last_success_at"] == "2026-12-17T11:05:00+00:00"
    assert nfe["last_error"] is None

    nfce = _item(health, "nfce")
    assert nfce["status"] == "warning"
    assert nfce["last_attempt_at"] == "2026-12-17T11:40:00+00:00"
    assert nfce["last_success_at"] is None
    assert nfce["last_error"]["code"] == "sefaz_656"
    assert "656" in nfce["last_error"]["message"]
    assert nfce["last_error"]["technical"].startswith("SEFAZ bloque")
    assert "656" in nfce["last_error"]["technical"]
    assert nfce["recommended_action"]["code"] == "sefaz_656"
    assert nfce["throttle"]["blocked"] is True
    assert nfce["throttle"]["consecutive_656"] == 3

    assert _item(health, "nfse")["status"] == "idle"
    assert _item(health, "nfse")["last_attempt_at"] is None

    summary = health["summary"]
    assert summary["status"] == "warning"
    assert summary["next_type"] == "nfce"
    assert summary["active_type_count"] == 4
    assert summary["counts"]["ok"] == 1
    assert summary["counts"]["warning"] == 1
    assert summary["counts"]["idle"] == 2
    assert summary["recommended_action"]["code"] == "sefaz_656"
    assert summary["certificate"]["status"] == "valido"


def test_certificado_vencido_bloqueia_todos_os_tipos_com_acao_recomendada():
    health = sync_health.build_health(
        company_id="co-1",
        config=_config(),
        jobs=[],
        certificate=_certificate("2026-12-01T12:00:00+00:00"),
        now=NOW,
    )

    assert health["summary"]["status"] == "error"
    assert health["summary"]["certificate"]["status"] == "vencido"
    assert health["summary"]["certificate"]["dias_restantes"] < 0
    assert health["summary"]["recommended_action"]["code"] == "certificado_vencido"
    assert all(item["status"] == "error" for item in health["items"])
    assert all(
        item["recommended_action"]["code"] == "certificado_vencido"
        for item in health["items"]
    )


@pytest.mark.parametrize(
    ("can_authorize", "expected_code"),
    [(True, "busca_desativada"), (False, "sem_permissao")],
)
def test_busca_desativada_orienta_ativar_ou_pedir_autorizacao(can_authorize, expected_code):
    health = sync_health.build_health(
        company_id="co-1",
        config=_config(enabled=False),
        jobs=[],
        certificate=_certificate(),
        can_authorize=can_authorize,
        now=NOW,
    )

    assert health["summary"]["status"] == "disabled"
    assert health["summary"]["recommended_action"]["code"] == expected_code
    assert all(item["status"] == "disabled" for item in health["items"])
    assert all(item["enabled"] is False for item in health["items"])


def test_sucesso_mais_recente_descarta_erro_antigo():
    health = sync_health.build_health(
        company_id="co-1",
        config=_config(),
        jobs=[
            _job(
                "nfce",
                status="failed",
                created_at="2026-12-17T10:00:00+00:00",
                started_at="2026-12-17T10:01:00+00:00",
                finished_at="2026-12-17T10:02:00+00:00",
                error_message="timeout ao conectar na SEFAZ",
            ),
            _job(
                "nfce",
                created_at="2026-12-17T11:00:00+00:00",
                started_at="2026-12-17T11:01:00+00:00",
                finished_at="2026-12-17T11:05:00+00:00",
            ),
        ],
        certificate=_certificate(),
        now=NOW,
    )

    nfce = _item(health, "nfce")
    assert nfce["status"] == "ok"
    assert nfce["last_error"] is None
    assert nfce["last_success_at"] == "2026-12-17T11:05:00+00:00"
    assert "nfce" in {item["document_type"] for item in health["items"]}


def test_execucao_atrasada_gera_alerta_e_acao_recomendada():
    health = sync_health.build_health(
        company_id="co-1",
        config=_config(next_run_at="2026-12-17T11:00:00+00:00"),
        jobs=[],
        certificate=_certificate(),
        now=NOW,
    )

    assert health["summary"]["overdue"] is True
    assert health["summary"]["status"] == "warning"
    assert health["summary"]["recommended_action"]["code"] == "busca_atrasada"


def test_certificado_vencendo_em_ate_30_dias_gera_alerta():
    health = sync_health.build_health(
        company_id="co-1",
        config=_config(),
        jobs=[],
        certificate=_certificate("2027-01-05T12:00:00+00:00"),
        now=NOW,
    )

    certificate = health["summary"]["certificate"]
    assert certificate["status"] == "vencendo"
    assert certificate["dias_restantes"] == 19
    assert health["summary"]["status"] == "warning"
    assert health["summary"]["recommended_action"]["code"] == "certificado_vencendo"
    assert _item(health, "nfce")["status"] == "warning"


def test_busca_desativada_ignora_erros_antigos_dos_jobs():
    health = sync_health.build_health(
        company_id="co-1",
        config=_config(enabled=False),
        jobs=[
            _job(
                "nfce",
                status="failed",
                error_message="Request timed out ao conectar na SEFAZ",
            )
        ],
        certificate=_certificate(),
        now=NOW,
    )

    nfce = _item(health, "nfce")
    assert nfce["enabled"] is False
    assert nfce["status"] == "disabled"
    assert nfce["last_error"] is None
    assert nfce["recommended_action"] is None
    assert health["summary"]["last_error"] is None
    assert health["summary"]["recommended_action"]["code"] == "busca_desativada"


def test_erro_atual_tem_prioridade_sobre_alerta_de_certificado_vencendo():
    health = sync_health.build_health(
        company_id="co-1",
        config=_config(),
        jobs=[
            _job(
                "nfce",
                status="failed",
                error_message="SEFAZ bloqueada por throttle: 656 consumo indevido",
            )
        ],
        certificate=_certificate("2027-01-05T12:00:00+00:00"),
        now=NOW,
    )

    nfce = _item(health, "nfce")
    assert nfce["last_error"]["code"] == "sefaz_656"
    assert nfce["recommended_action"]["code"] == "sefaz_656"
    assert health["summary"]["recommended_action"]["code"] == "sefaz_656"
