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


def _is_technical_reason(msg: str | None) -> bool:
    if not msg:
        return False
    m = str(msg).lower()
    return any(x in m for x in ["errno", "traceback", "exception", "resource temporarily unavailable", "timed out", "httpx", "supabase", "postgres", "psycopg", "stacktrace"])


def _friendly_reason(msg: str | None) -> str | None:
    if not msg:
        return None
    if _is_technical_reason(msg):
        return "Ocorreu uma instabilidade temporária. Tente novamente em instantes."
    return msg


def _redact_ip(actor: dict[str, Any], row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    if not _can_see_ip(actor, row):
        out["ip_address"] = None
        out["ip_visible"] = False
    else:
        out["ip_visible"] = out.get("ip_address") is not None
    out["result_reason"] = _friendly_reason(out.get("result_reason"))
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
        res = client.table("action_history").insert(payload).execute()
        row = (res.data or [None])[0]
        if row:
            try:
                _create_notifications_for_action(client, row)
            except Exception:
                log.exception("Falha ao gerar notificações para action_history id=%s", row.get("id"))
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


def _admin_user_ids(client) -> list[str]:
    try:
        rows = client.table("profiles").select("id,role").eq("role", "admin").execute().data or []
        return [str(r["id"]) for r in rows if r.get("id")]
    except Exception:
        return []


def _member_ids_for_company(client, company_id: str | None, roles: list[str]) -> list[str]:
    if not company_id:
        return []
    try:
        rows = client.table("company_members").select("user_id,role").eq("company_id", company_id).in_("role", roles).execute().data or []
        return [str(r["user_id"]) for r in rows if r.get("user_id")]
    except Exception:
        return []


def _user_role(client, user_id: str | None) -> str | None:
    if not user_id:
        return None
    try:
        row = client.table("profiles").select("id,role").eq("id", str(user_id)).limit(1).execute().data
        row = (row or [None])[0]
        return str(row.get("role") or "").lower() if row else None
    except Exception:
        return None


def _create_notifications_for_action(client, action: dict[str, Any]) -> None:
    origin = str(action.get("origin") or "").lower()
    actor_role = str(action.get("actor_role") or "").lower()
    result = str(action.get("result") or "").lower()
    is_auto = origin in {"automatica", "sistema"} or actor_role == "sistema"
    if not is_auto:
        return

    recipients: set[str] = set()
    gestor_id = action.get("gestor_responsavel_id")
    company_id = str(action.get("company_id") or "") or None
    target_type = str(action.get("target_type") or "").lower()
    target_id = str(action.get("target_id") or "") or None

    # Gestor responsável recebe automações da sua conta/escopo
    if gestor_id:
        recipients.add(str(gestor_id))

    # Gestores vinculados à empresa recebem automações da empresa
    if company_id:
        for uid in _member_ids_for_company(client, company_id, ["gestor"]):
            recipients.add(uid)

    # Contador recebe apenas automação relacionada ao próprio perfil/usuário
    if target_id and target_type in {"perfil", "usuario", "user", "contador"}:
        role = _user_role(client, target_id)
        if role == "contador":
            recipients.add(target_id)

    # ADM recebe somente eventos do sistema com erro/alerta (não recebe rotina operacional)
    if result in {"falha", "alerta", "erro"}:
        for uid in _admin_user_ids(client):
            recipients.add(uid)

    # remove ator se por algum motivo entrou
    actor_id = action.get("actor_user_id")
    if actor_id:
        recipients.discard(str(actor_id))

    if not recipients:
        return

    rows = [{"action_history_id": action.get("id"), "user_id": uid} for uid in recipients if uid and action.get("id")]
    if not rows:
        return
    try:
        client.table("action_notifications").upsert(rows, on_conflict="action_history_id,user_id").execute()
    except Exception:
        # tabela pode não existir em ambientes sem migration; não quebrar ação principal
        log.exception("Falha ao inserir action_notifications")


def list_notifications(client, *, actor: dict[str, Any], limit: int = 20, offset: int = 0) -> dict[str, Any]:
    role = str(actor.get("role") or "").lower()
    if role not in {"admin", "gestor", "contador"}:
        return {"items": [], "total": 0, "unread": 0, "limit": limit, "offset": offset}
    uid = str(actor.get("id"))
    limit = max(1, min(limit, 50))
    offset = max(0, offset)
    q = client.table("action_notifications").select("id,created_at,read_at,action_history_id,action_history:action_history_id(id,created_at,action_label,module,result,origin,actor_role,company_name)", count="exact")
    q = q.eq("user_id", uid).order("created_at", desc=True).range(offset, offset + limit - 1)
    res = q.execute()
    rows = res.data or []
    # unread count
    unread_res = client.table("action_notifications").select("id", count="exact").eq("user_id", uid).is_("read_at", "null").limit(1).execute()
    unread = int(unread_res.count or 0)
    items = []
    for r in rows:
        ah = r.get("action_history") or {}
        items.append({
            "id": r.get("id"),
            "created_at": r.get("created_at"),
            "read_at": r.get("read_at"),
            "action_history_id": r.get("action_history_id"),
            "action_label": ah.get("action_label"),
            "module": ah.get("module"),
            "result": ah.get("result"),
            "origin": ah.get("origin"),
            "company_name": ah.get("company_name"),
            "action_created_at": ah.get("created_at"),
        })
    return {"items": items, "total": int(res.count or len(items)), "unread": unread, "limit": limit, "offset": offset}


def mark_notification_read(client, *, actor: dict[str, Any], notification_id: str) -> dict[str, Any]:
    uid = str(actor.get("id"))
    row = (client.table("action_notifications").select("id,user_id").eq("id", notification_id).limit(1).execute().data or [None])[0]
    if not row or str(row.get("user_id")) != uid:
        raise HTTPException(status_code=404, detail="Notificação não encontrada.")
    client.table("action_notifications").update({"read_at": datetime.now(timezone.utc).isoformat()}).eq("id", notification_id).eq("user_id", uid).execute()
    return {"ok": True}


def mark_all_notifications_read(client, *, actor: dict[str, Any]) -> dict[str, Any]:
    uid = str(actor.get("id"))
    client.table("action_notifications").update({"read_at": datetime.now(timezone.utc).isoformat()}).eq("user_id", uid).is_("read_at", "null").execute()
    return {"ok": True}


def list_visible_actors(client, *, actor: dict[str, Any]) -> list[dict[str, Any]]:
    """Lista usuarios visiveis no historico para o filtro, respeitando o escopo do ator."""
    vis = _visibility_filter(actor)
    q = client.table("action_history").select("actor_user_id,actor_name,actor_email,actor_role")
    if vis["type"] == "actor":
        q = q.eq("actor_user_id", vis["id"])
    elif vis["type"] == "gestor":
        gid = vis["id"]
        q = q.or_(f"actor_user_id.eq.{gid},gestor_responsavel_id.eq.{gid}")
    rows = q.order("created_at", desc=True).limit(2000).execute().data or []
    seen: dict[str, dict[str, Any]] = {}
    for r in rows:
        uid = str(r.get("actor_user_id") or "")
        if not uid or uid in seen:
            continue
        seen[uid] = {
            "id": uid,
            "name": r.get("actor_name") or r.get("actor_email") or uid,
            "email": r.get("actor_email"),
            "role": r.get("actor_role"),
        }
    me = str(actor.get("id") or "")
    if me and me not in seen:
        seen[me] = {
            "id": me,
            "name": actor.get("full_name") or actor.get("name") or actor.get("email") or me,
            "email": actor.get("email"),
            "role": actor.get("role"),
        }
    return sorted(seen.values(), key=lambda x: (str(x.get("name") or "").lower()))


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
            _friendly_reason(r.get("result_reason")) or "",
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
