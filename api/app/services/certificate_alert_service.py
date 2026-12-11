from __future__ import annotations

from datetime import datetime, timezone

from app.services import action_history_service
from app.services.supabase_client import get_supabase_admin

WINDOWS = (60, 30, 7)


def _days_left(validade_iso: str | None) -> int | None:
    if not validade_iso:
        return None
    try:
        dt = datetime.fromisoformat(str(validade_iso).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        now = datetime.now(timezone.utc)
        return (dt - now).days
    except Exception:
        return None


def verificar_vencimentos(*, limit: int = 500) -> dict:
    """Registra alertas de vencimento (60/30/7 dias) sem duplicar no mesmo dia/janela."""
    client = get_supabase_admin()
    rows = (
        client.from_("company_certificates")
        .select("company_id,cnpj,razao_social,valido_ate")
        .limit(limit)
        .execute()
        .data
        or []
    )
    # mapa de nomes
    company_ids = [str(r.get("company_id")) for r in rows if r.get("company_id")]
    names = {}
    if company_ids:
        try:
            comps = client.from_("companies").select("id,nome_exibicao,razao_social").in_("id", company_ids).execute().data or []
            names = {str(c.get("id")): (c.get("nome_exibicao") or c.get("razao_social") or "") for c in comps}
        except Exception:
            names = {}

    created = 0
    checked = 0
    for r in rows:
        checked += 1
        company_id = str(r.get("company_id") or "")
        if not company_id:
            continue
        days = _days_left(r.get("valido_ate"))
        if days is None:
            continue
        window = None
        for w in WINDOWS:
            if days <= w:
                window = w
                break
        if window is None:
            continue
        company_name = names.get(company_id) or str(r.get("razao_social") or "")
        status = "vencido" if days < 0 else "vencendo"
        code = "CERT_VENCIDO" if days < 0 else "AVISO_EXPIRACAO_ENVIADO"
        label = (
            f"Certificado vencido ({company_name or company_id})"
            if days < 0
            else f"Certificado vence em {days} dia(s) ({company_name or company_id})"
        )
        # dedupe simples: já existe alerta igual hoje para empresa+janela
        try:
            today = datetime.now(timezone.utc).date().isoformat()
            existing = (
                client.from_("action_history")
                .select("id")
                .eq("action_code", code)
                .eq("company_id", company_id)
                .gte("created_at", today + "T00:00:00+00:00")
                .limit(1)
                .execute()
                .data
                or []
            )
            if existing:
                continue
        except Exception:
            pass
        try:
            action_history_service.record_action(
                client,
                actor={"role": "sistema", "full_name": "Sistema"},
                action_code=code,
                action_label=label,
                module="certificados",
                result="alerta",
                result_reason=f"Validade: {r.get('valido_ate')} (dias restantes: {days}, janela: {window})",
                origin="automatica",
                company_id=company_id,
                company_name=company_name or None,
                details={"resumo": {"dias_restantes": days, "janela": window, "validade": r.get("valido_ate"), "status": status}},
            )
            created += 1
        except Exception:
            continue
    return {"checked": checked, "alerts_created": created}
