from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from app.config import settings
from app.security import get_current_user
from app.services.access import allowed_company_ids
from app.services.supabase_client import get_supabase_admin

router = APIRouter(prefix="/sync", tags=["sync"])
DOC_TYPES = {"nfce", "nfe_recebida", "nfe_emitida", "nfse"}


def _guard() -> None:
    if settings.mock_mode:
        raise HTTPException(status_code=501, detail="Configure o Supabase para usar este endpoint.")


def _acesso_empresa(company_id: str, user: dict, client) -> None:
    ids = allowed_company_ids(user, client)
    if ids is not None and company_id not in ids:
        raise HTTPException(status_code=403, detail="Sem acesso a esta empresa.")


@router.get("/schedules")
def list_schedules(company_id: str = Query(..., min_length=1), user: dict = Depends(get_current_user)) -> dict:
    _guard()
    client = get_supabase_admin()
    _acesso_empresa(company_id, user, client)
    rows = (
        client.from_("document_sync_schedules")
        .select("*")
        .eq("company_id", company_id)
        .order("created_at", desc=True)
        .execute()
        .data or []
    )
    return {"items": rows}


@router.post("/schedules")
def create_schedule(payload: dict, user: dict = Depends(get_current_user)) -> dict:
    _guard()
    client = get_supabase_admin()
    company_id = str(payload.get("company_id") or "").strip()
    if not company_id:
        raise HTTPException(status_code=422, detail="Empresa não informada.")
    _acesso_empresa(company_id, user, client)
    doc_type = str(payload.get("document_type") or "").strip()
    if doc_type not in DOC_TYPES:
        raise HTTPException(status_code=422, detail="Tipo de documento inválido.")
    mode = str(payload.get("mode") or "completa").strip()
    if mode not in {"completa", "resumo"}:
        raise HTTPException(status_code=422, detail="Modo inválido.")
    row = {
        "company_id": company_id,
        "owner_user_id": user.get("id"),
        "scope": "company",
        "document_type": doc_type,
        "mode": mode,
        "enabled": bool(payload.get("enabled", True)),
        "run_at_time": str(payload.get("run_at_time") or "06:00:00"),
        "timezone": str(payload.get("timezone") or "America/Sao_Paulo"),
    }
    res = client.from_("document_sync_schedules").insert(row).execute()
    return {"item": (res.data or [row])[0]}


@router.post("/jobs")
def enqueue_job(payload: dict, user: dict = Depends(get_current_user)) -> dict:
    _guard()
    client = get_supabase_admin()
    company_id = str(payload.get("company_id") or "").strip()
    if not company_id:
        raise HTTPException(status_code=422, detail="Empresa não informada.")
    _acesso_empresa(company_id, user, client)
    doc_type = str(payload.get("document_type") or "").strip()
    if doc_type not in DOC_TYPES:
        raise HTTPException(status_code=422, detail="Tipo de documento inválido.")
    mode = str(payload.get("mode") or "completa").strip()
    if mode not in {"completa", "resumo"}:
        raise HTTPException(status_code=422, detail="Modo inválido.")
    row = {
        "company_id": company_id,
        "document_type": doc_type,
        "mode": mode,
        "status": "queued",
        "requested_by": user.get("id"),
        "reason": str(payload.get("reason") or "manual"),
    }
    res = client.from_("document_sync_jobs").insert(row).execute()
    return {"item": (res.data or [row])[0]}


@router.get("/jobs")
def list_jobs(company_id: str = Query(..., min_length=1), user: dict = Depends(get_current_user)) -> dict:
    _guard()
    client = get_supabase_admin()
    _acesso_empresa(company_id, user, client)
    rows = (
        client.from_("document_sync_jobs")
        .select("*")
        .eq("company_id", company_id)
        .order("created_at", desc=True)
        .limit(100)
        .execute()
        .data or []
    )
    return {"items": rows}
