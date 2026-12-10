from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from app.config import settings
from app.services.supabase_client import get_supabase_admin

log = logging.getLogger("myxml.manifestacao")

CIENCIA = "210210"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _enabled() -> bool:
    if settings.manifestacao_enabled:
        return True
    try:
        from app.services import system_settings

        return bool(system_settings.get_automation().get("manifestacao_enabled"))
    except Exception:
        return False


def _cnpj_empresa(client, company_id: str) -> str:
    try:
        row = client.from_("companies").select("cnpj").eq("id", company_id).maybe_single().execute().data or {}
    except Exception:
        row = {}
    return "".join(ch for ch in str(row.get("cnpj") or "") if ch.isdigit())


def registrar_ciencia_automatica(
    *,
    company_id: str,
    document_key: str,
    requested_by: str | None = None,
    client=None,
) -> dict[str, Any]:
    """Registra/envia ciência da operação (210210) de forma idempotente.

    - Se manifestação global estiver DESLIGADA: registra auditoria local dry_run (sem transmissão SEFAZ).
    - Se manifestação global estiver LIGADA: transmite evento real para SEFAZ e registra resultado.
    """
    client = client or get_supabase_admin()
    chave = "".join([c for c in str(document_key or "") if c.isdigit()])
    if len(chave) != 44:
        return {"ok": False, "status": "invalid", "reason": "chave_invalida"}

    try:
        existente = (
            client.from_("document_manifest_events")
            .select("id,status,event_type")
            .eq("company_id", company_id)
            .eq("document_key", chave)
            .eq("event_type", CIENCIA)
            .in_("status", ["pending", "sent", "accepted", "dry_run"])
            .limit(1)
            .execute()
            .data
            or []
        )
        if existente:
            return {"ok": True, "status": str(existente[0].get("status") or "existing"), "id": existente[0].get("id"), "dedup": True}
    except Exception:
        log.exception("falha ao verificar idempotencia da manifestacao")
        return {"ok": False, "status": "unavailable", "reason": "tabela_indisponivel"}

    enabled = _enabled()
    if not enabled:
        row = {
            "company_id": company_id,
            "document_key": chave,
            "event_type": CIENCIA,
            "status": "dry_run",
            "justification": "Ciencia automatica registrada localmente (transmissao SEFAZ desabilitada).",
            "requested_by": requested_by,
            "requested_at": _now(),
            "response_at": _now(),
            "response_payload": {
                "mode": "dry_run",
                "manifestacao_enabled": False,
                "note": "Nenhum evento foi transmitido para a SEFAZ neste registro.",
            },
            "updated_at": _now(),
        }
        try:
            res = client.from_("document_manifest_events").insert(row).execute()
            data = (res.data or [row])[0]
            return {"ok": True, "status": str(data.get("status") or row["status"]), "id": data.get("id"), "dry_run": True}
        except Exception as e:
            log.exception("falha ao registrar ciencia automatica dry_run")
            return {"ok": False, "status": "error", "reason": str(e)[:300]}

    # Transmissão real (habilitada)
    cnpj = _cnpj_empresa(client, company_id)
    if not cnpj:
        return {"ok": False, "status": "error", "reason": "cnpj_empresa_nao_encontrado"}

    try:
        from app.services import nfe_manifestacao

        result = nfe_manifestacao.enviar_manifestacao(
            company_id=company_id,
            cnpj=cnpj,
            chave=chave,
            tp_evento=CIENCIA,
            n_seq_evento=1,
        )
        row = {
            "company_id": company_id,
            "document_key": chave,
            "event_type": CIENCIA,
            "status": "accepted",
            "protocol": result.protocolo,
            "cstat": result.cstat,
            "requested_by": requested_by,
            "requested_at": _now(),
            "response_at": _now(),
            "response_payload": {
                "mode": "transmitted",
                "manifestacao_enabled": True,
                "cstat": result.cstat,
                "xmotivo": result.xmotivo,
                "protocolo": result.protocolo,
            },
            "updated_at": _now(),
        }
        res = client.from_("document_manifest_events").insert(row).execute()
        data = (res.data or [row])[0]
        return {"ok": True, "status": "accepted", "id": data.get("id"), "cstat": result.cstat, "protocolo": result.protocolo}
    except Exception as e:
        reason = str(e)[:500]
        cstat = getattr(e, "cstat", None)
        try:
            client.from_("document_manifest_events").insert({
                "company_id": company_id,
                "document_key": chave,
                "event_type": CIENCIA,
                "status": "rejected",
                "cstat": str(cstat) if cstat else None,
                "requested_by": requested_by,
                "requested_at": _now(),
                "response_at": _now(),
                "response_payload": {"mode": "transmitted", "error": reason, "cstat": cstat},
                "updated_at": _now(),
            }).execute()
        except Exception:
            pass
        log.warning("manifestacao 210210 falhou chave=%s cstat=%s", chave, cstat)
        return {"ok": False, "status": "rejected", "reason": reason, "cstat": cstat}
