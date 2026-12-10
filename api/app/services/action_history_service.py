from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException
from app.services.supabase_client import get_supabase_admin, maybe_single


def _now():
    return datetime.now(timezone.utc)


def get_client_ip(request) -> str | None:
    if request is None:
        return None
    # Render/proxy: use first X-Forwarded-For IP.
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
        # Auditoria nunca deve quebrar a operação principal.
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


def export_actions_csv(client, *, actor: dict[str, Any], filters: dict[str, Any]) -> str:
    # exporta até 5000 respeitando visibilidade
    data = list_actions(client, actor=actor, filters=filters, limit=5000, offset=0)
    rows = data["items"]
    out = io.StringIO()
    fieldnames = [
        "created_at","actor_name","actor_email","actor_role","action_code","action_label","module",
        "target_type","target_id","target_name","company_name","result","result_reason","origin","ip_address"
    ]
    w = csv.DictWriter(out, fieldnames=fieldnames, extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow(r)
    return out.getvalue()
