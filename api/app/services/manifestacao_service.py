from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from app.config import settings
from app.services.supabase_client import get_supabase_admin

log = logging.getLogger("myxml.manifestacao")

CIENCIA = "210210"
EVENTOS_PERMITIDOS = {"210200", "210210", "210220", "210240"}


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


def registrar_manifestacao(
    *,
    company_id: str,
    document_key: str,
    tp_evento: str = CIENCIA,
    justificativa: str | None = None,
    requested_by: str | None = None,
    client=None,
    automatico: bool = False,
) -> dict[str, Any]:
    """Registra/envia manifestação do destinatário (210200/210210/210220/210240) de forma idempotente.

    - Se manifestação global estiver DESLIGADA: registra auditoria local dry_run (sem transmissão SEFAZ).
    - Se manifestação global estiver LIGADA: transmite evento real para SEFAZ e registra resultado.
    """
    client = client or get_supabase_admin()
    chave = "".join([c for c in str(document_key or "") if c.isdigit()])
    tp_evento = str(tp_evento or "").strip()
    if tp_evento not in EVENTOS_PERMITIDOS:
        return {"ok": False, "status": "invalid", "reason": "tp_evento_invalido"}
    if len(chave) != 44:
        return {"ok": False, "status": "invalid", "reason": "chave_invalida"}
    if tp_evento == "210240" and not (justificativa or "").strip():
        return {"ok": False, "status": "invalid", "reason": "justificativa_obrigatoria"}

    try:
        existente = (
            client.from_("document_manifest_events")
            .select("id,status,event_type")
            .eq("company_id", company_id)
            .eq("document_key", chave)
            .eq("event_type", tp_evento)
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
    payload_base = {
        "mode": "dry_run" if not enabled else "transmitted",
        "manifestacao_enabled": enabled,
        "automatico": automatico,
    }

    if not enabled:
        row = {
            "company_id": company_id,
            "document_key": chave,
            "event_type": tp_evento,
            "status": "dry_run",
            "justification": (justificativa or "").strip() or None,
            "requested_by": requested_by,
            "requested_at": _now(),
            "response_at": _now(),
            "response_payload": {**payload_base, "note": "Nenhum evento foi transmitido para a SEFAZ neste registro."},
            "updated_at": _now(),
        }
        try:
            res = client.from_("document_manifest_events").insert(row).execute()
            data = (res.data or [row])[0]
            return {"ok": True, "status": str(data.get("status") or row["status"]), "id": data.get("id"), "dry_run": True}
        except Exception as e:
            log.exception("falha ao registrar manifestacao dry_run")
            return {"ok": False, "status": "error", "reason": str(e)[:300]}

    cnpj = _cnpj_empresa(client, company_id)
    if not cnpj:
        return {"ok": False, "status": "error", "reason": "cnpj_empresa_nao_encontrado"}

    try:
        from app.services import nfe_manifestacao

        result = nfe_manifestacao.enviar_manifestacao(
            company_id=company_id,
            cnpj=cnpj,
            chave=chave,
            tp_evento=tp_evento,
            n_seq_evento=1,
            x_just=(justificativa or None),
        )
        row = {
            "company_id": company_id,
            "document_key": chave,
            "event_type": tp_evento,
            "status": "accepted",
            "protocol": result.protocolo,
            "cstat": result.cstat,
            "justification": (justificativa or "").strip() or None,
            "requested_by": requested_by,
            "requested_at": _now(),
            "response_at": _now(),
            "response_payload": {
                **payload_base,
                "cstat": result.cstat,
                "xmotivo": result.xmotivo,
                "protocolo": result.protocolo,
            },
            "updated_at": _now(),
        }
        res = client.from_("document_manifest_events").insert(row).execute()
        data = (res.data or [row])[0]
        # Bloco 3: apos ciencia, agenda reconsulta para promover resumo->completo
        if tp_evento == CIENCIA:
            try:
                client.from_("nfe_pendencias").upsert({
                    "company_id": company_id,
                    "document_type": "nfe_recebida",
                    "chave": chave,
                    "origem": "manifestacao_ciencia",
                    "motivo": "Aguardando reconsulta para XML completo apos ciencia",
                    "tentativas": 0,
                    "next_retry_at": (
                        datetime.now(timezone.utc) + timedelta(hours=1)
                    ).isoformat(),
                    "status": "pendente",
                    "resolvido_at": None,
                    "ultimo_erro": None,
                    "updated_at": _now(),
                }, on_conflict="company_id,document_type,chave").execute()
            except Exception:
                pass
        return {"ok": True, "status": "accepted", "id": data.get("id"), "cstat": result.cstat, "protocolo": result.protocolo}
    except Exception as e:
        reason = str(e)[:500]
        cstat = getattr(e, "cstat", None)
        try:
            client.from_("document_manifest_events").insert({
                "company_id": company_id,
                "document_key": chave,
                "event_type": tp_evento,
                "status": "rejected",
                "cstat": str(cstat) if cstat else None,
                "justification": (justificativa or "").strip() or None,
                "requested_by": requested_by,
                "requested_at": _now(),
                "response_at": _now(),
                "response_payload": {**payload_base, "error": reason, "cstat": cstat},
                "updated_at": _now(),
            }).execute()
        except Exception:
            pass
        log.warning("manifestacao %s falhou chave=%s cstat=%s", tp_evento, chave, cstat)
        return {"ok": False, "status": "rejected", "reason": reason, "cstat": cstat}


def registrar_ciencia_automatica(*, company_id: str, document_key: str, requested_by: str | None = None, client=None) -> dict[str, Any]:
    return registrar_manifestacao(
        company_id=company_id,
        document_key=document_key,
        tp_evento=CIENCIA,
        requested_by=requested_by,
        client=client,
        automatico=True,
    )
