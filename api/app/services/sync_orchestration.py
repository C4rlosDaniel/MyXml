from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

DOC_TYPES = ["nfe_recebida", "nfce", "nfe_emitida", "nfse"]
DEFAULT_ORDER = ["nfe_recebida", "nfce", "nfe_emitida", "nfse"]
GAP_MINUTES = 30
CYCLE_PAUSE_HOURS = 12
CONSENT_VERSION = "2026-12-10-v1"


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def normalize_priority_order(value: Any) -> list[str]:
    items = value if isinstance(value, list) else []
    out: list[str] = []
    for item in items:
        doc_type = str(item or "").strip()
        if doc_type in DOC_TYPES and doc_type not in out:
            out.append(doc_type)
    for doc_type in DEFAULT_ORDER:
        if doc_type not in out:
            out.append(doc_type)
    return out


def normalize_type_preferences(value: Any) -> list[dict[str, Any]]:
    """Normaliza preferências por tipo sem reintroduzir tipos desmarcados."""
    if not isinstance(value, list):
        return [
            {"type": doc_type, "enabled": True, "position": index}
            for index, doc_type in enumerate(DEFAULT_ORDER)
        ]
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, item in enumerate(value):
        if isinstance(item, dict):
            doc_type = str(item.get("type") or "").strip()
            enabled = bool(item.get("enabled", True))
            position = int(item.get("position", index) or index)
        else:
            doc_type = str(item or "").strip()
            enabled = True
            position = index
        if doc_type not in DOC_TYPES or doc_type in seen:
            continue
        seen.add(doc_type)
        result.append({"type": doc_type, "enabled": enabled, "position": position})
    return result


def enabled_types(value: Any) -> list[str]:
    preferences = normalize_type_preferences(value)
    return [
        item["type"]
        for item in sorted(preferences, key=lambda item: int(item["position"]))
        if item["enabled"]
    ]


def type_preferences_for(order: list[str], active_types: list[str]) -> list[dict[str, Any]]:
    active = [doc_type for doc_type in order if doc_type in active_types]
    inactive = [doc_type for doc_type in DEFAULT_ORDER if doc_type not in active]
    return [
        {"type": doc_type, "enabled": doc_type in active, "position": index}
        for index, doc_type in enumerate(active + inactive)
    ]


def consent_text() -> str:
    return (
        "Autorizo a busca automática de documentos fiscais para os certificados/empresas selecionados, "
        "na ordem de prioridade definida por mim. O sistema fará consultas automáticas na SEFAZ/serviços oficiais "
        "apenas para consulta e download de XMLs/documentos, sem emitir, cancelar ou transmitir notas fiscais. "
        "Para NF-e recebida, a consulta usa distribuição DF-e (distDFe) por NSU; quando necessário e autorizado, "
        "o sistema poderá registrar a Ciência da Operação (manifestação do destinatário 210210) para liberar o XML completo. "
        "A manifestação se aplica somente à NF-e recebida e pode ter efeitos fiscais/operacionais; por isso só deve ser ativada "
        "com ciência do responsável. Para NF-e emitida, a atualização automática usa apenas chaves já conhecidas/importadas no sistema "
        "(não há descoberta automática por período). Para NFC-e e NFS-e, serão usadas as consultas automáticas permitidas pelos serviços "
        "configurados. O sistema respeita limites e bloqueios da SEFAZ (ex.: erro 656): se houver bloqueio, aguarda o prazo exigido. "
        "A execução é sequencial (um tipo por vez, com intervalo de 30 minutos entre tipos) e, ao final do ciclo, pausa por 12 horas. "
        "Se houver falha/bloqueio durante o ciclo, o sistema retoma pelo primeiro tipo da prioridade após 12 horas. "
        "Posso desativar a autorização a qualquer momento em Configurações."
    )


def next_cycle_start(after: datetime | None = None) -> str:
    base = after or now_utc()
    return (base + timedelta(hours=CYCLE_PAUSE_HOURS)).isoformat()


def next_type_run(after: datetime | None = None) -> str:
    base = after or now_utc()
    return (base + timedelta(minutes=GAP_MINUTES)).isoformat()


def get_config(client, *, owner_user_id: str, company_id: str) -> dict | None:
    res = (
        client.from_("document_sync_configs")
        .select("*")
        .eq("owner_user_id", owner_user_id)
        .eq("company_id", company_id)
        .maybe_single()
        .execute()
    )
    data = getattr(res, "data", None)
    return data if isinstance(data, dict) else None


def upsert_config(client, *, owner_user_id: str, company_id: str, payload: dict) -> dict:
    existing = get_config(client, owner_user_id=owner_user_id, company_id=company_id)
    row = {
        "owner_user_id": owner_user_id,
        "company_id": company_id,
        **payload,
        "updated_at": now_utc().isoformat(),
    }
    if existing:
        res = (
            client.from_("document_sync_configs")
            .update(row)
            .eq("id", existing["id"])
            .execute()
        )
    else:
        row["created_at"] = now_utc().isoformat()
        res = client.from_("document_sync_configs").insert(row).execute()
    data = (res.data or [])
    return data[0] if data else {**(existing or {}), **row}


def list_enabled_configs_due(client, *, limit: int = 50) -> list[dict]:
    now = now_utc().isoformat()
    return (
        client.from_("document_sync_configs")
        .select("*")
        .eq("enabled", True)
        .lte("next_run_at", now)
        .order("next_run_at", desc=False)
        .limit(limit)
        .execute()
        .data
        or []
    )


def _safe_upsert_config(client, *, owner_user_id: str, company_id: str, payload: dict) -> dict:
    try:
        return upsert_config(client, owner_user_id=owner_user_id, company_id=company_id, payload=payload)
    except Exception:
        # Compatibilidade: coluna pending_priority_order pode nao existir ainda.
        if "pending_priority_order" in payload:
            p2 = {k: v for k, v in payload.items() if k != "pending_priority_order"}
            return upsert_config(client, owner_user_id=owner_user_id, company_id=company_id, payload=p2)
        raise


def mark_cycle_step_success(client, config: dict) -> dict:
    active = enabled_types(config.get("type_preferences"))
    order = [
        doc_type for doc_type in normalize_priority_order(config.get("priority_order"))
        if doc_type in active
    ]
    if not order:
        return config
    idx = int(config.get("next_type_index") or 0)
    next_idx = idx + 1
    now = now_utc()
    if next_idx >= len(order):
        # Fim do ciclo: aplica ordem pendente (se houver) apenas no proximo ciclo.
        pending = config.get("pending_priority_order")
        pending_order = normalize_priority_order(pending) if pending else None
        payload = {
            "priority_order": pending_order or order,
            "pending_priority_order": None,
            "next_type_index": 0,
            "next_run_at": next_cycle_start(now),
            "cycle_started_at": None,
            "last_cycle_completed_at": now.isoformat(),
            "last_success_at": now.isoformat(),
            "last_error": None,
            "last_blocked_reason": None,
        }
    else:
        payload = {
            "next_type_index": next_idx,
            "next_run_at": next_type_run(now),
            "last_success_at": now.isoformat(),
            "last_error": None,
            "last_blocked_reason": None,
        }
    return _safe_upsert_config(client, owner_user_id=str(config["owner_user_id"]), company_id=str(config["company_id"]), payload=payload)


def mark_cycle_blocked_or_failed(client, config: dict, *, reason: str) -> dict:
    now = now_utc()
    order = normalize_priority_order(config.get("priority_order"))
    pending = config.get("pending_priority_order")
    pending_order = normalize_priority_order(pending) if pending else None
    payload = {
        "priority_order": pending_order or order,
        "pending_priority_order": None,
        "next_type_index": 0,
        "next_run_at": next_cycle_start(now),
        "cycle_started_at": None,
        "last_error": (reason or "")[:500],
        "last_blocked_reason": (reason or "")[:500],
    }
    return _safe_upsert_config(client, owner_user_id=str(config["owner_user_id"]), company_id=str(config["company_id"]), payload=payload)
