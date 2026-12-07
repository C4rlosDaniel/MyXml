"""Progresso de jobs de etiquetagem em lote."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.config import settings
from app.security import get_current_user
from app.services.access import allowed_company_ids
from app.services.supabase_client import get_supabase_admin, maybe_data

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("/{job_id}")
def obter_job(job_id: str, user: dict = Depends(get_current_user)) -> dict:
    if settings.mock_mode:
        raise HTTPException(status_code=501, detail="Configure o Supabase para usar este endpoint.")
    client = get_supabase_admin()
    row = maybe_data(
        client.from_("tag_jobs")
        .select("id, company_id, status, total, processed, affected, error_message, created_at, started_at, finished_at")
        .eq("id", job_id)
        .maybe_single()
        .execute()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Job não encontrado.")
    ids = allowed_company_ids(user, client)
    if ids is not None and str(row.get("company_id")) not in ids:
        raise HTTPException(status_code=403, detail="Sem acesso a este job.")

    total = int(row.get("total") or 0)
    processed = int(row.get("processed") or 0)
    return {
        "id": str(row["id"]),
        "status": str(row.get("status") or "queued"),
        "total": total,
        "processed": processed,
        "affected": int(row.get("affected") or 0),
        "progress": min(100, round(processed / total * 100)) if total else 0,
        "error": row.get("error_message"),
        "created_at": row.get("created_at"),
        "started_at": row.get("started_at"),
        "finished_at": row.get("finished_at"),
    }
