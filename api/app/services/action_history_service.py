from __future__ import annotations

import io
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException
from app.services.supabase_client import get_supabase_admin

log = logging.getLogger(__name__)


def _now():
    return datetime.now(timezone.utc)


def get_client_ip(request) -> str | None:
    if request is None:
        return None
    import os
    trust_proxy = os.getenv("TRUST_PROXY_HEADERS", "true").lower() in {"1", "true", "yes", "on"}
    if trust_proxy:
        # Render/proxy: use first X-Forwarded-For IP (trusted proxy chain).
        xff = (request.headers.get("x-forwarded-for") or "").strip()
        if xff:
            ip = xff.split(",")[0].strip()
            if ip:
                return ip[:100]
        xri = (request.headers.get("x-real-ip") or "").strip()
        if xri:
            return xri[:100]
    client = getattr(request, "client", None)
    host = getattr(client, "host", None) if client else None
    return str(host)[:100] if host else None


def _role_label(role: str | None) -> str:
    r = (role or "").lower()
    if r == "admin":
        return "ADM"
    if r == "gestor":
        return "Gestor"
    if r == "contador":
        return "Contador"
    if r == "sistema":
        return "Sistema"
    return role or "Usuário"


def _can_see_ip(actor: dict[str, Any], row: dict[str, Any]) -> bool:
    role = (actor.get("role") or "").lower()
    if role == "admin":
        return True
    actor_id = str(actor.get("id") or "")
    if role == "contador":
        return str(row.get("actor_user_id") or "") == actor_id
    if role == "gestor":
        # gestor vê o dele e dos contadores dele
        if str(row.get("actor_user_id") or "") == actor_id:
            return True
        return str(row.get("gestor_responsavel_id") or "") == actor_id
    return False


def _visibility_filter(actor: dict[str, Any]) -> dict[str, Any]:
    role = (actor.get("role") or "").lower()
    actor_id = str(actor.get("id") or "")
    if role == "admin":
        return {"type": "all"}
    if role == "gestor":
        return {"type": "gestor", "id": actor_id}
    # contador: somente próprias ações
    return {"type": "actor", "id": actor_id}


def _redact_ip(actor: dict[str, Any], row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    if not _can_see_ip(actor, row):
        out["ip_address"] = None
        out["ip_visible"] = False
    else:
        out["ip_visible"] = out.get("ip_address") is not None
    return out


def record_action(
    client,
    *,
    actor: dict[str, Any] | None,
    action_code: str,
    action_label: str,
    module: str,
    result: str = "sucesso",
    result_reason: str | None = None,
    origin: str = "manual",
    target_type: str | None = None,
    target_id: str | None = None,
    target_name: str | None = None,
    company_id: str | None = None,
    company_name: str | None = None,
    details: dict[str, Any] | None = None,
    ip_address: str | None = None,
    request=None,
    gestor_responsavel_id: str | None = None,
) -> None:
    try:
        actor = actor or {}
        role = str(actor.get("role") or "sistema").lower()
        actor_name = actor.get("full_name") or actor.get("name") or actor.get("email") or ("Sistema" if role == "sistema" else "Usuário")
        actor_email = actor.get("email")
        actor_user_id = actor.get("id")
        ip = ip_address if ip_address is not None else get_client_ip(request)
        # Eventos do Sistema não têm IP
        if role == "sistema":
            ip = None
        # gestor_responsavel: se ator é contador, usar seu created_by/gestor; se é gestor, ele mesmo
        gestor_id = gestor_responsavel_id
        if not gestor_id:
            if role == "gestor":
                gestor_id = actor_user_id
            elif role == "contador":
                gestor_id = actor.get("created_by")
        payload = {
            "actor_user_id": actor_user_id,
            "actor_name": str(actor_name)[:200],
            "actor_email": str(actor_email)[:255] if actor_email else None,
            "actor_role": role,
            "gestor_responsavel_id": gestor_id,
            "action_code": action_code,
            "action_label": action_label,
            "module": module,
            "target_type": target_type,
            "target_id": str(target_id) if target_id else None,
            "target_name": str(target_name)[:255] if target_name else None,
            "company_id": company_id,
            "company_name": str(company_name)[:255] if company_name else None,
            "result": result,
            "result_reason": (str(result_reason)[:500] if result_reason else None),
            "origin": origin,
            "details": details or None,
            "ip_address": ip,
        }
        client.table("action_history").insert(payload).execute()
    except Exception:
        # Auditoria nunca deve quebrar a operação principal, mas não pode ser silenciosa.
        log.exception("Falha ao registrar action_history action_code=%s target_id=%s", action_code, target_id)
        return


def _apply_filters(query, *, actor: dict[str, Any], filters: dict[str, Any]):
    vis = _visibility_filter(actor)
    if vis["type"] == "actor":
        query = query.eq("actor_user_id", vis["id"])
    elif vis["type"] == "gestor":
        # gestor vê o dele e dos contadores dele
        gid = vis["id"]
        query = query.or_(f"actor_user_id.eq.{gid},gestor_responsavel_id.eq.{gid}")
    # all => sem filtro

    if filters.get("result"):
        query = query.eq("result", filters["result"])
    if filters.get("module"):
        query = query.eq("module", filters["module"])
    if filters.get("actor_user_id"):
        query = query.eq("actor_user_id", filters["actor_user_id"])
    if filters.get("company_id"):
        query = query.eq("company_id", filters["company_id"])
    if filters.get("action_code"):
        query = query.eq("action_code", filters["action_code"])
    if filters.get("origin"):
        query = query.eq("origin", filters["origin"])
    if filters.get("date_from"):
        query = query.gte("created_at", filters["date_from"])
    if filters.get("date_to"):
        query = query.lte("created_at", filters["date_to"])
    q = (filters.get("q") or "").strip()
    if q:
        like = f"%{q}%"
        query = query.or_(
            ",".join([
                f"action_label.ilike.{like}",
                f"actor_name.ilike.{like}",
                f"actor_email.ilike.{like}",
                f"target_name.ilike.{like}",
                f"company_name.ilike.{like}",
                f"action_code.ilike.{like}",
            ])
        )
    return query


def list_actions(client, *, actor: dict[str, Any], filters: dict[str, Any], limit: int = 30, offset: int = 0) -> dict[str, Any]:
    limit = max(1, min(limit, 100))
    offset = max(0, offset)
    query = client.table("action_history").select("*", count="exact")
    query = _apply_filters(query, actor=actor, filters=filters)
    query = query.order("created_at", desc=True).range(offset, offset + limit - 1)
    res = query.execute()
    rows = res.data or []
    rows = [_redact_ip(actor, r) for r in rows]
    total = res.count if res.count is not None else len(rows)
    return {"items": rows, "total": total, "limit": limit, "offset": offset}


def get_action(client, *, actor: dict[str, Any], action_id: str) -> dict[str, Any]:
    res = client.table("action_history").select("*").eq("id", action_id).limit(1).execute()
    row = (res.data or [None])[0]
    if not row:
        raise HTTPException(status_code=404, detail="Registro não encontrado.")
    vis = _visibility_filter(actor)
    allowed = False
    if vis["type"] == "all":
        allowed = True
    elif vis["type"] == "actor":
        allowed = str(row.get("actor_user_id") or "") == vis["id"]
    elif vis["type"] == "gestor":
        gid = vis["id"]
        allowed = str(row.get("actor_user_id") or "") == gid or str(row.get("gestor_responsavel_id") or "") == gid
    if not allowed:
        raise HTTPException(status_code=404, detail="Registro não encontrado.")
    return _redact_ip(actor, row)


def _fmt_dt_br(iso: str | None) -> str:
    if not iso:
        return ""
    try:
        dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        # Brasilia (UTC-3) sem dependência externa
        dt = dt.astimezone(timezone(timedelta(hours=-3)))
        return dt.strftime("%d/%m/%Y %H:%M:%S")
    except Exception:
        return str(iso)


def _safe_cell(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    if value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


def export_actions_xlsx(client, *, actor: dict[str, Any], filters: dict[str, Any]) -> tuple[bytes, int]:
    # exporta até 5000 respeitando visibilidade; resumo de metadados (sem JSON técnico)
    data = list_actions(client, actor=actor, filters=filters, limit=5000, offset=0)
    rows = data["items"]
    total = int(data.get("total") or len(rows))

    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Histórico de Ações"

    headers = [
        "Data/Hora (Brasília)", "Usuário", "E-mail", "Perfil",
        "Ação", "Categoria", "Alvo", "Empresa",
        "Resultado", "Motivo", "Origem", "IP de origem"
    ]
    ws.append(headers)

    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="F26522")  # laranja padrão do sistema
    alt_fill = PatternFill("solid", fgColor="FFF7F2")
    for col, _ in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for r in rows:
        alvo = r.get("target_name") or ""
        if r.get("target_type") and alvo:
            alvo = f"{r.get('target_type')}: {alvo}"
        elif r.get("target_type") and not alvo:
            alvo = str(r.get("target_type"))
        origem = "Automática" if str(r.get("origin") or "").lower() in ("automatica", "automática", "sistema") else "Manual"
        resultado = str(r.get("result") or "").capitalize()
        ws.append([_safe_cell(v) for v in [
            _fmt_dt_br(r.get("created_at")),
            r.get("actor_name") or "",
            r.get("actor_email") or "",
            _role_label(r.get("actor_role")),
            r.get("action_label") or r.get("action_code") or "",
            r.get("module") or "",
            alvo,
            r.get("company_name") or "",
            resultado,
            r.get("result_reason") or "",
            origem,
            r.get("ip_address") or "",  # já redatado pela visibilidade
        ]])

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:L{max(ws.max_row,1)}"
    widths = [20, 24, 28, 12, 50, 14, 30, 28, 12, 30, 12, 18]
    for i, wdt in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = wdt
    for row_idx, row in enumerate(ws.iter_rows(min_row=2), start=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            if row_idx % 2 == 0:
                cell.fill = alt_fill

    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue(), total
