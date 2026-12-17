"""Saúde da busca automática por empresa/tipo.

O painel combina dados já existentes para responder, sem alterar nada:

- última tentativa e último sucesso (jobs/estado de sincronização);
- último erro em linguagem amigável (jobs/throttle);
- próxima ação recomendada (certificado, autorização, SEFAZ etc.).

A montagem é separada da consulta ao banco para poder ser testada com dados
determinísticos.
"""

from __future__ import annotations

import math
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Any

from app.services import sync_orchestration
from app.services.certificate_access import can_authorize_certificate

SUCCESS_JOB_STATUSES = {"completed", "success", "succeeded"}
FAILED_JOB_STATUSES = {"failed"}
OVERDUE_TOLERANCE = timedelta(minutes=15)
STATUS_KEYS = ("ok", "warning", "error", "running", "idle", "disabled")

JOB_COLUMNS = (
    "document_type,status,error_message,created_at,started_at,finished_at,attempts"
)
THROTTLE_COLUMNS = (
    "document_type,last_attempt_at,last_cstat,consecutive_656,next_allowed_at,paused,pause_reason"
)
STATE_COLUMNS = "document_type,last_full_sync_at,last_full_sync_status"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _dt(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        text = str(value).strip().replace("Z", "+00:00")
        parsed = datetime.fromisoformat(text)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _iso(value: Any) -> str | None:
    parsed = _dt(value)
    return parsed.isoformat() if parsed else None


def _max_dt(*values: Any) -> datetime | None:
    parsed = [item for item in (_dt(value) for value in values) if item is not None]
    return max(parsed) if parsed else None


def _norm(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    return "".join(char for char in text if not unicodedata.combining(char)).lower()


def _action(code: str, severity: str, title: str, description: str) -> dict[str, str]:
    return {
        "code": code,
        "severity": severity,
        "title": title,
        "description": description,
    }


def classify_sync_error(message: Any, *, cstat: Any = None) -> dict[str, Any]:
    """Traduz erros técnicos em mensagem amigável + próxima ação recomendada."""
    technical = str(message or "").strip()[:500] or None
    text = _norm(f"{message or ''} {cstat or ''}")

    if "656" in text or "consumo indevido" in text or "limite da sefaz" in text:
        return {
            "code": "sefaz_656",
            "message": "A SEFAZ bloqueou temporariamente a consulta (código 656).",
            "technical": technical,
            "severity": "warning",
            "action": _action(
                "sefaz_656",
                "warning",
                "Aguarde a liberação da SEFAZ",
                "O sistema tentará novamente no próximo ciclo. Se o bloqueio persistir, aguarde o prazo indicado pela SEFAZ.",
            ),
        }

    if "certificado" in text and any(
        term in text
        for term in ("venc", "expir", "invalid", "inval", "sem chave", "nao encontrado", "nao cadastr")
    ):
        return {
            "code": "certificado_invalido",
            "message": "O certificado digital está inválido ou vencido.",
            "technical": technical,
            "severity": "error",
            "action": _action(
                "certificado_invalido",
                "error",
                "Atualize o certificado digital",
                "Envie um certificado A1 válido em Cadastros > Empresas para retomar as consultas.",
            ),
        }

    if any(term in text for term in ("permiss", "autoriza", "sem acesso", "403", "nao autorizado")):
        return {
            "code": "sem_permissao",
            "message": "O perfil não tem permissão para consultar esta empresa.",
            "technical": technical,
            "severity": "error",
            "action": _action(
                "sem_permissao",
                "error",
                "Verifique a autorização da busca",
                "Confirme o compartilhamento do certificado e a autorização da busca automática para esta empresa.",
            ),
        }

    if any(
        term in text
        for term in (
            "timeout",
            "timed out",
            "temporari",
            "indispon",
            "conex",
            "network",
            "ssl",
            "502",
            "503",
            "504",
            "429",
            "falha de comunicacao",
            "erro de rede",
        )
    ):
        return {
            "code": "sefaz_indisponivel",
            "message": "A SEFAZ está indisponível ou instável no momento.",
            "technical": technical,
            "severity": "warning",
            "action": _action(
                "sefaz_indisponivel",
                "warning",
                "Tente novamente em alguns minutos",
                "A busca automática continuará no próximo ciclo. Se o problema persistir, verifique a conexão e o certificado.",
            ),
        }

    if "rejei" in text and any(term in text for term in ("cadastro", "cnpj", "empresa", "endereco", "inscricao")):
        return {
            "code": "cadastro",
            "message": "Os dados cadastrais da empresa precisam de atenção.",
            "technical": technical,
            "severity": "error",
            "action": _action(
                "cadastro",
                "error",
                "Revise o cadastro da empresa",
                "Confira CNPJ, inscrição estadual, endereço e certificado em Cadastros > Empresas.",
            ),
        }

    return {
        "code": "falha",
        "message": "A última tentativa não foi concluída.",
        "technical": technical,
        "severity": "error",
        "action": _action(
            "falha",
            "error",
            "Consulte o detalhe técnico e tente novamente",
            "Se o erro continuar, verifique o certificado e a disponibilidade da SEFAZ.",
        ),
    }


def _certificate_health(certificate: dict[str, Any] | None, now: datetime) -> dict[str, Any]:
    if not certificate:
        return {
            "cadastrado": False,
            "status": "ausente",
            "valido_ate": None,
            "dias_restantes": None,
            "label": "Não cadastrado",
            "message": "Nenhum certificado digital cadastrado para esta empresa.",
        }

    validade = _dt(certificate.get("valido_ate"))
    if not validade:
        return {
            "cadastrado": True,
            "status": "sem_validade",
            "valido_ate": None,
            "dias_restantes": None,
            "label": "Cadastrado",
            "message": "Validade do certificado não informada.",
        }

    seconds = (validade - now).total_seconds()
    days = math.ceil(seconds / 86400) if seconds >= 0 else math.floor(seconds / 86400)
    date_label = validade.astimezone(timezone.utc).strftime("%d/%m/%Y")

    if seconds < 0:
        return {
            "cadastrado": True,
            "status": "vencido",
            "valido_ate": validade.isoformat(),
            "dias_restantes": days,
            "label": "Vencido",
            "message": f"Certificado vencido em {date_label}.",
        }

    if days <= 30:
        message = "Vence hoje." if days <= 0 else f"Vence em {days} dia(s), em {date_label}."
        return {
            "cadastrado": True,
            "status": "vencendo",
            "valido_ate": validade.isoformat(),
            "dias_restantes": days,
            "label": "Vence em até 30 dias",
            "message": message,
        }

    return {
        "cadastrado": True,
        "status": "valido",
        "valido_ate": validade.isoformat(),
        "dias_restantes": days,
        "label": "Válido",
        "message": f"Válido até {date_label}.",
    }


def _certificate_action(certificate: dict[str, Any]) -> dict[str, str] | None:
    status = certificate.get("status")
    if status == "ausente":
        return _action(
            "certificado_ausente",
            "error",
            "Cadastre um certificado digital",
            "A busca automática precisa de um certificado A1 válido em Cadastros > Empresas.",
        )
    if status == "vencido":
        return _action(
            "certificado_vencido",
            "error",
            "Atualize o certificado digital",
            "O certificado venceu. Envie um novo A1 em Cadastros > Empresas para retomar as consultas.",
        )
    if status == "vencendo":
        return _action(
            "certificado_vencendo",
            "warning",
            "Renove o certificado em breve",
            "O certificado vence em até 30 dias. Providencie a renovação para não interromper a busca automática.",
        )
    if status == "sem_validade":
        return _action(
            "certificado_sem_validade",
            "warning",
            "Confira a validade do certificado",
            "A validade não foi informada. Reenvie o certificado ou confira os dados em Cadastros > Empresas.",
        )
    return None


def _active_types(config: dict[str, Any]) -> list[str]:
    preferences = config.get("type_preferences")
    if preferences is None:
        order = sync_orchestration.normalize_priority_order(config.get("priority_order"))
        return [doc_type for doc_type in order if doc_type in sync_orchestration.DEFAULT_ORDER]
    return sync_orchestration.enabled_types(preferences)


def _jobs_of_type(jobs: list[dict[str, Any]], doc_type: str) -> list[dict[str, Any]]:
    return [job for job in jobs if str(job.get("document_type") or "") == doc_type]


def _job_sort_time(job: dict[str, Any]) -> datetime:
    return _dt(job.get("created_at")) or datetime.min.replace(tzinfo=timezone.utc)


def _latest_job(jobs: list[dict[str, Any]]) -> dict[str, Any] | None:
    return max(jobs, key=_job_sort_time, default=None)


def _latest_success(jobs: list[dict[str, Any]]) -> dict[str, Any] | None:
    candidates = [
        job for job in jobs if str(job.get("status") or "") in SUCCESS_JOB_STATUSES
    ]
    return max(
        candidates,
        key=lambda job: _max_dt(job.get("finished_at"), job.get("started_at"), job.get("created_at"))
        or datetime.min.replace(tzinfo=timezone.utc),
        default=None,
    )


def _latest_failure(jobs: list[dict[str, Any]]) -> dict[str, Any] | None:
    candidates = [
        job
        for job in jobs
        if str(job.get("status") or "") in FAILED_JOB_STATUSES
        or (
            str(job.get("status") or "") not in SUCCESS_JOB_STATUSES
            and str(job.get("error_message") or "").strip()
        )
    ]
    return max(
        candidates,
        key=lambda job: _max_dt(job.get("finished_at"), job.get("started_at"), job.get("created_at"))
        or datetime.min.replace(tzinfo=timezone.utc),
        default=None,
    )


def _throttle_blocked(throttle: dict[str, Any], now: datetime) -> bool:
    if bool(throttle.get("paused")):
        return True
    next_allowed = _dt(throttle.get("next_allowed_at"))
    return bool(next_allowed and next_allowed > now)


def _throttle_message(throttle: dict[str, Any]) -> str:
    reason = str(throttle.get("pause_reason") or "").strip()
    if reason:
        return reason
    cstat = str(throttle.get("last_cstat") or "").strip()
    if cstat == "656":
        return "SEFAZ 656 - consumo indevido / bloqueio temporário"
    if cstat:
        return f"SEFAZ {cstat} - consulta temporariamente bloqueada"
    return "A SEFAZ ainda não liberou uma nova consulta para este tipo."


def _item_status(
    *,
    enabled: bool,
    certificate_action: dict[str, str] | None,
    latest_status: str | None,
    error: dict[str, Any] | None,
    blocked: bool,
    last_success_at: datetime | None,
) -> str:
    if not enabled:
        return "disabled"
    if certificate_action and certificate_action["severity"] == "error":
        return "error"
    if certificate_action and certificate_action["severity"] == "warning":
        return "warning"
    if latest_status == "running":
        return "running"
    if error:
        return "error" if error["severity"] == "error" else "warning"
    if blocked:
        return "warning"
    if last_success_at:
        return "ok"
    return "idle"


def build_health(
    *,
    company_id: str,
    config: dict[str, Any] | None,
    jobs: list[dict[str, Any]] | None = None,
    throttle_rows: list[dict[str, Any]] | None = None,
    sync_states: list[dict[str, Any]] | None = None,
    certificate: dict[str, Any] | None = None,
    can_authorize: bool = True,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Monta o diagnóstico de saúde a partir de dados já carregados."""
    now = now or _now()
    config = config or {}
    jobs = list(jobs or [])
    throttle_by_type = {
        str(row.get("document_type") or ""): row for row in (throttle_rows or [])
    }
    state_by_type = {
        str(row.get("document_type") or ""): row for row in (sync_states or [])
    }

    certificate_info = _certificate_health(certificate, now)
    certificate_action = _certificate_action(certificate_info)
    enabled_config = bool(config.get("enabled"))
    active_types = _active_types(config)
    active_set = set(active_types)
    next_type_index = int(config.get("next_type_index") or 0)
    next_type = (
        active_types[next_type_index]
        if 0 <= next_type_index < len(active_types)
        else None
    )
    next_run = _dt(config.get("next_run_at"))
    overdue = bool(
        enabled_config and next_run and next_run < now - OVERDUE_TOLERANCE
    )

    items: list[dict[str, Any]] = []
    error_candidates: list[tuple[datetime, dict[str, Any]]] = []

    for doc_type in sync_orchestration.DEFAULT_ORDER:
        type_jobs = _jobs_of_type(jobs, doc_type)
        latest = _latest_job(type_jobs)
        latest_status = (str(latest.get("status") or "") or None) if latest else None

        success_job = _latest_success(type_jobs)
        success_at = _max_dt(
            success_job.get("finished_at"),
            success_job.get("started_at"),
        ) if success_job else None

        state = state_by_type.get(doc_type) or {}
        if str(state.get("last_full_sync_status") or "") == "concluido":
            success_at = _max_dt(success_at, state.get("last_full_sync_at"))

        throttle = throttle_by_type.get(doc_type) or {}
        job_attempt_at = (
            _dt(latest.get("started_at"))
            or _dt(latest.get("finished_at"))
            or _dt(latest.get("created_at"))
            if latest
            else None
        )
        attempt_at = _max_dt(job_attempt_at, throttle.get("last_attempt_at"))

        blocked = _throttle_blocked(throttle, now)
        failure = _latest_failure(type_jobs)
        failure_at = _max_dt(
            failure.get("finished_at"),
            failure.get("started_at"),
            failure.get("created_at"),
        ) if failure else None

        enabled = bool(enabled_config and doc_type in active_set)
        error: dict[str, Any] | None = None
        error_at: datetime | None = None
        if enabled:
            if blocked:
                error = classify_sync_error(
                    _throttle_message(throttle), cstat=throttle.get("last_cstat")
                )
                error_at = now
            elif failure and (not success_at or (failure_at and failure_at >= success_at)):
                error = classify_sync_error(
                    failure.get("error_message"),
                    cstat=failure.get("cstat") or failure.get("last_cstat"),
                )
                error_at = failure_at or now
            elif latest_status in FAILED_JOB_STATUSES:
                error = classify_sync_error(None)
                error_at = failure_at or now

        status = _item_status(
            enabled=enabled,
            certificate_action=certificate_action,
            latest_status=latest_status,
            error=error,
            blocked=blocked,
            last_success_at=success_at,
        )

        action: dict[str, str] | None = None
        if enabled and certificate_action and certificate_action["severity"] == "error":
            action = certificate_action
        elif error:
            action = error["action"]
        elif enabled and certificate_action:
            action = certificate_action

        error_payload: dict[str, Any] | None = None
        if error:
            error_payload = {
                "code": error["code"],
                "message": error["message"],
                "technical": error["technical"],
                "severity": error["severity"],
                "document_type": doc_type,
            }
            error_candidates.append(
                (error_at or now, {**error_payload, "action": error["action"]})
            )

        items.append(
            {
                "document_type": doc_type,
                "enabled": enabled,
                "status": status,
                "last_attempt_at": _iso(attempt_at),
                "last_success_at": _iso(success_at),
                "last_job_status": latest_status,
                "last_error": error_payload,
                "recommended_action": action,
                "throttle": {
                    "paused": bool(throttle.get("paused")),
                    "blocked": blocked,
                    "next_allowed_at": _iso(throttle.get("next_allowed_at")),
                    "last_cstat": str(throttle.get("last_cstat") or "") or None,
                    "consecutive_656": int(throttle.get("consecutive_656") or 0),
                },
            }
        )

    counts = {
        key: sum(1 for item in items if item["status"] == key) for key in STATUS_KEYS
    }
    enabled_items = [item for item in items if item["enabled"]]

    if not enabled_config:
        summary_status = "disabled"
    elif any(item["status"] == "error" for item in items):
        summary_status = "error"
    elif any(item["status"] == "warning" for item in items):
        summary_status = "warning"
    elif any(item["status"] == "running" for item in items):
        summary_status = "running"
    elif overdue:
        summary_status = "warning"
    elif enabled_items and all(item["status"] == "idle" for item in enabled_items):
        summary_status = "idle"
    elif any(item["status"] == "ok" for item in items):
        summary_status = "ok"
    else:
        summary_status = "idle"

    error_candidates.sort(key=lambda pair: pair[0], reverse=True)
    summary_last_error = (
        {k: v for k, v in error_candidates[0][1].items() if k != "action"}
        if error_candidates
        else None
    )
    latest_error_action = (
        error_candidates[0][1]["action"] if error_candidates else None
    )

    summary_action: dict[str, str] | None = None
    if certificate_action and certificate_action["severity"] == "error":
        summary_action = certificate_action
    elif any(
        candidate[1]["action"]["severity"] == "error"
        for candidate in error_candidates
    ):
        summary_action = next(
            candidate[1]["action"]
            for candidate in error_candidates
            if candidate[1]["action"]["severity"] == "error"
        )
    elif not enabled_config:
        summary_action = (
            _action(
                "busca_desativada",
                "info",
                "Ative a busca automática",
                "A busca automática está desativada para esta empresa. Ative-a para começar a buscar notas.",
            )
            if can_authorize
            else _action(
                "sem_permissao",
                "error",
                "Solicite autorização para a busca automática",
                "Somente o responsável pelo certificado ou um perfil com quem ele foi compartilhado pode ativar a busca.",
            )
        )
    elif overdue:
        summary_action = _action(
            "busca_atrasada",
            "warning",
            "A busca automática está atrasada",
            "A próxima execução passou do horário previsto. Verifique se o serviço de sincronização está em execução.",
        )
    elif latest_error_action:
        summary_action = latest_error_action
    elif certificate_action:
        summary_action = certificate_action
    elif enabled_items and not any(item["last_success_at"] for item in enabled_items):
        summary_action = _action(
            "aguardando_primeira_execucao",
            "info",
            "Aguardando a primeira execução",
            "A busca automática está ativa. A primeira execução será registrada em breve.",
        )

    summary_last_attempt = _max_dt(
        *(item["last_attempt_at"] for item in items)
    )
    summary_last_success = _max_dt(
        *(item["last_success_at"] for item in items)
    )

    return {
        "company_id": company_id,
        "generated_at": now.isoformat(),
        "can_authorize": bool(can_authorize),
        "summary": {
            "enabled": enabled_config,
            "status": summary_status,
            "next_run_at": _iso(config.get("next_run_at")),
            "next_type": next_type,
            "next_type_index": next_type_index,
            "active_type_count": len(active_types),
            "last_cycle_completed_at": _iso(config.get("last_cycle_completed_at")),
            "manifestacao_ciencia_auto": bool(config.get("manifestacao_ciencia_auto")),
            "last_attempt_at": _iso(summary_last_attempt),
            "last_success_at": _iso(summary_last_success),
            "last_error": summary_last_error,
            "recommended_action": summary_action,
            "certificate": certificate_info,
            "counts": counts,
            "overdue": overdue,
        },
        "items": items,
    }


def _safe_rows(
    client: Any,
    table: str,
    columns: str,
    *,
    company_id: str,
    order: str | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    try:
        query = client.from_(table).select(columns).eq("company_id", company_id)
        if order:
            query = query.order(order, desc=True)
        if limit:
            query = query.limit(limit)
        return list(query.execute().data or [])
    except Exception:
        return []


def _load_certificate(client: Any, company_id: str) -> dict[str, Any] | None:
    try:
        data = (
            client.from_("company_certificates")
            .select("company_id, cnpj, razao_social, valido_ate")
            .eq("company_id", company_id)
            .maybe_single()
            .execute()
            .data
        )
    except Exception:
        return None
    if isinstance(data, list):
        data = data[0] if data else None
    return data if isinstance(data, dict) else None


def load_health(
    client: Any,
    *,
    company_id: str,
    owner_user_id: str,
    user: dict[str, Any],
) -> dict[str, Any]:
    """Carrega os dados existentes e monta o painel de saúde."""
    config = sync_orchestration.get_config(
        client, owner_user_id=owner_user_id, company_id=company_id
    )
    jobs = _safe_rows(
        client,
        "document_sync_jobs",
        JOB_COLUMNS,
        company_id=company_id,
        order="created_at",
        limit=200,
    )
    throttle_rows = _safe_rows(
        client,
        "sefaz_throttle_state",
        THROTTLE_COLUMNS,
        company_id=company_id,
    )
    sync_states = _safe_rows(
        client,
        "document_sync_state",
        STATE_COLUMNS,
        company_id=company_id,
    )
    certificate = _load_certificate(client, company_id)
    try:
        can_authorize = can_authorize_certificate(user, company_id, client)
    except Exception:
        # Não transforma uma falha de consulta em falso "sem permissão".
        can_authorize = True

    return build_health(
        company_id=company_id,
        config=config,
        jobs=jobs,
        throttle_rows=throttle_rows,
        sync_states=sync_states,
        certificate=certificate,
        can_authorize=can_authorize,
    )
