from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

BR_TZ = ZoneInfo("America/Sao_Paulo")

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response

from app.security import get_current_user
from app.services.supabase_client import get_supabase_admin
from app.services import action_history_service

router = APIRouter(prefix="/history", tags=["history"])


def _parse_period(period: Optional[str], date_from: Optional[str], date_to: Optional[str]):
    now_utc = datetime.now(timezone.utc)
    now_br = now_utc.astimezone(BR_TZ)
    df = None
    dt = None
    if period == "today":
        inicio = now_br.replace(hour=0, minute=0, second=0, microsecond=0)
        fim = now_br.replace(hour=23, minute=59, second=59, microsecond=999000)
        df = inicio.astimezone(timezone.utc).isoformat()
        dt = fim.astimezone(timezone.utc).isoformat()
    elif period == "7d":
        # Intervalo por dia no fuso de Brasília para bater com o rótulo/filtro de datas.
        inicio = (now_br - timedelta(days=7)).replace(hour=0, minute=0, second=0, microsecond=0)
        fim = now_br.replace(hour=23, minute=59, second=59, microsecond=999000)
        df = inicio.astimezone(timezone.utc).isoformat()
        dt = fim.astimezone(timezone.utc).isoformat()
    elif period == "30d":
        inicio = (now_br - timedelta(days=30)).replace(hour=0, minute=0, second=0, microsecond=0)
        fim = now_br.replace(hour=23, minute=59, second=59, microsecond=999000)
        df = inicio.astimezone(timezone.utc).isoformat()
        dt = fim.astimezone(timezone.utc).isoformat()
    elif period == "custom":
        df = _parse_date_bound(date_from, end=False)
        dt = _parse_date_bound(date_to, end=True)
    return df, dt


def _parse_date_bound(value: Optional[str], *, end: bool) -> Optional[str]:
    """Converte data (YYYY-MM-DD ou ISO) para limite UTC respeitando o dia no fuso Brasil."""
    if not value:
        return None
    v = str(value).strip()
    if not v:
        return None
    # Date-only (input type=date)
    if len(v) == 10:
        try:
            d = datetime.strptime(v, "%Y-%m-%d").replace(tzinfo=BR_TZ)
        except ValueError:
            return v
        if end:
            d = d.replace(hour=23, minute=59, second=59, microsecond=999000)
        else:
            d = d.replace(hour=0, minute=0, second=0, microsecond=0)
        return d.astimezone(timezone.utc).isoformat()
    # ISO datetime: se vier sem timezone, assume Brasil
    try:
        dtv = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return v
    if dtv.tzinfo is None:
        dtv = dtv.replace(tzinfo=BR_TZ)
    # Se vier s? data+meia-noite UTC de um input date mal interpretado, n?o mexe;
    # o frontend j? envia ISO correto. Apenas normaliza para UTC.
    return dtv.astimezone(timezone.utc).isoformat()


@router.get("/actions")
def list_actions(
    request: Request,
    period: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    result: Optional[str] = Query(None),
    module: Optional[str] = Query(None),
    actor_user_id: Optional[str] = Query(None),
    action_code: Optional[str] = Query(None),
    origin: Optional[str] = Query(None),
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user=Depends(get_current_user),
):
    client = get_supabase_admin()
    df, dt = _parse_period(period, date_from, date_to)
    filters = {
        "date_from": df,
        "date_to": dt,
        "q": q,
        "result": result,
        "module": module,
        "actor_user_id": actor_user_id,
        "action_code": action_code,
        "origin": origin,
    }
    return action_history_service.list_actions(client, actor=user, filters=filters, limit=limit, offset=offset)


@router.get("/actions/export.xlsx")
def export_actions(
    period: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    result: Optional[str] = Query(None),
    module: Optional[str] = Query(None),
    actor_user_id: Optional[str] = Query(None),
    action_code: Optional[str] = Query(None),
    user=Depends(get_current_user),
):
    client = get_supabase_admin()
    df, dt = _parse_period(period, date_from, date_to)
    filters = {
        "date_from": df,
        "date_to": dt,
        "q": q,
        "result": result,
        "module": module,
        "actor_user_id": actor_user_id,
        "action_code": action_code,
    }
    content, total = action_history_service.export_actions_xlsx(client, actor=user, filters=filters)
    # registra exportação (sem IP no arquivo para quem não pode ver, já tratado)
    action_history_service.record_action(
        client,
        actor=user,
        action_code="HISTORICO_EXPORTADO",
        action_label=f"Exportou histórico de ações ({total} registros)",
        module="historico",
        result="sucesso",
        origin="manual",
        request=None,
        ip_address=None,
    )
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=historico-acoes.xlsx"},
    )


def _export_date_br(value: Optional[str], fallback: str) -> str:
    if not value:
        return fallback
    v = str(value).strip()
    if not v:
        return fallback
    if len(v) == 10:
        return v
    try:
        dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=BR_TZ)
        return dt.astimezone(BR_TZ).date().isoformat()
    except ValueError:
        return fallback


def _export_range_dates(period: Optional[str], date_from: Optional[str], date_to: Optional[str]) -> tuple[str, str]:
    today = datetime.now(timezone.utc).astimezone(BR_TZ).date()
    today_iso = today.isoformat()
    if period == "today":
        return today_iso, today_iso
    if period == "7d":
        return (today - timedelta(days=7)).isoformat(), today_iso
    if period == "30d":
        return (today - timedelta(days=30)).isoformat(), today_iso
    if period == "custom" or date_from or date_to:
        start = _export_date_br(date_from, _export_date_br(date_to, today_iso))
        end = _export_date_br(date_to, start)
        return start, end
    return today_iso, today_iso


def _normalized_period(period: Optional[str], date_from: Optional[str], date_to: Optional[str]) -> Optional[str]:
    if not period and (date_from or date_to):
        return "custom"
    return period


@router.get("/actions/export-categories")
def export_categories(
    period: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    result: Optional[str] = Query(None),
    module: Optional[str] = Query(None),
    actor_user_id: Optional[str] = Query(None),
    action_code: Optional[str] = Query(None),
    origin: Optional[str] = Query(None),
    user=Depends(get_current_user),
):
    client = get_supabase_admin()
    period = _normalized_period(period, date_from, date_to)
    df, dt = _parse_period(period, date_from, date_to)
    filters = {
        "date_from": df,
        "date_to": dt,
        "q": q,
        "result": result,
        "module": module,
        "actor_user_id": actor_user_id,
        "action_code": action_code,
        "origin": origin,
    }
    return action_history_service.count_actions_by_module(client, actor=user, filters=filters)


@router.get("/actions/export")
def export_actions_file(
    format: str = Query("xlsx"),
    modules: Optional[str] = Query(None),
    period: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    result: Optional[str] = Query(None),
    module: Optional[str] = Query(None),
    actor_user_id: Optional[str] = Query(None),
    action_code: Optional[str] = Query(None),
    origin: Optional[str] = Query(None),
    user=Depends(get_current_user),
):
    fmt = (format or "xlsx").lower().strip()
    if fmt not in {"xlsx", "csv", "pdf"}:
        raise HTTPException(status_code=422, detail="Formato de exportação inválido.")
    selected_modules = list(dict.fromkeys(
        part.strip() for part in (modules or "").split(",") if part.strip()
    ))
    if not selected_modules:
        raise HTTPException(status_code=422, detail="Selecione ao menos uma categoria para exportar.")

    client = get_supabase_admin()
    period = _normalized_period(period, date_from, date_to)
    df, dt = _parse_period(period, date_from, date_to)
    filters = {
        "date_from": df,
        "date_to": dt,
        "q": q,
        "result": result,
        "module": module,
        "actor_user_id": actor_user_id,
        "action_code": action_code,
        "origin": origin,
    }
    content, total = action_history_service.export_actions_file(
        client, actor=user, filters=filters, modules=selected_modules, fmt=fmt,
    )
    if total == 0:
        raise HTTPException(status_code=422, detail="Nenhum registro encontrado com essas opções.")

    action_history_service.record_action(
        client,
        actor=user,
        action_code="HISTORICO_EXPORTADO",
        action_label=f"Exportou histórico de ações ({total} registros)",
        module="historico",
        result="sucesso",
        origin="manual",
        request=None,
        ip_address=None,
    )

    start, end = _export_range_dates(period, date_from, date_to)
    filename = f"historico-acoes_{start}_a_{end}.{fmt}"
    media_types = {
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "csv": "text/csv; charset=utf-8",
        "pdf": "application/pdf",
    }
    return Response(
        content=content,
        media_type=media_types[fmt],
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/actions/actors")
def list_actors(user=Depends(get_current_user)):
    client = get_supabase_admin()
    return action_history_service.list_visible_actors(client, actor=user)


@router.get("/actions/{action_id}")
def get_action(action_id: str, user=Depends(get_current_user)):
    client = get_supabase_admin()
    return action_history_service.get_action(client, actor=user, action_id=action_id)


@router.post("/events/login")
def register_login(request: Request, user=Depends(get_current_user)):
    client = get_supabase_admin()
    action_history_service.record_action(
        client,
        actor=user,
        action_code="LOGIN",
        action_label="Entrou no sistema",
        module="acesso",
        result="sucesso",
        origin="manual",
        target_type="perfil",
        target_id=str(user.get("id")),
        target_name=user.get("full_name") or user.get("email"),
        request=request,
    )
    return {"ok": True}


@router.post("/events/logout")
def register_logout(request: Request, user=Depends(get_current_user)):
    client = get_supabase_admin()
    action_history_service.record_action(
        client,
        actor=user,
        action_code="LOGOUT",
        action_label="Saiu do sistema",
        module="acesso",
        result="sucesso",
        origin="manual",
        target_type="perfil",
        target_id=str(user.get("id")),
        target_name=user.get("full_name") or user.get("email"),
        request=request,
    )
    return {"ok": True}

@router.post("/events/terms-accepted")
def register_terms_accepted(payload: dict, request: Request, user=Depends(get_current_user)):
    client = get_supabase_admin()
    version = str((payload or {}).get("version") or "busca-automatica-v1")
    action_history_service.record_action(
        client,
        actor=user,
        action_code="TERMOS_ACEITOS",
        action_label=f"Aceitou os termos ({version})",
        module="configuracoes",
        result="sucesso",
        origin="manual",
        target_type="perfil",
        target_id=str(user.get("id")),
        target_name=user.get("full_name") or user.get("email"),
        details={"version": version, "tipo": str((payload or {}).get("tipo") or "busca_automatica")},
        request=request,
    )
    return {"ok": True}



@router.get("/notifications")
def list_notifications(limit: int = Query(20, ge=1, le=50), offset: int = Query(0, ge=0), user=Depends(get_current_user)):
    client = get_supabase_admin()
    return action_history_service.list_notifications(client, actor=user, limit=limit, offset=offset)


@router.post("/notifications/read-all")
def read_all_notifications(user=Depends(get_current_user)):
    client = get_supabase_admin()
    return action_history_service.mark_all_notifications_read(client, actor=user)


@router.post("/notifications/{notification_id}/read")
def read_notification(notification_id: str, user=Depends(get_current_user)):
    client = get_supabase_admin()
    return action_history_service.mark_notification_read(client, actor=user, notification_id=notification_id)
