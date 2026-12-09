from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from app.config import settings
from app.security import get_current_user
from app.services import retention_service

router = APIRouter(prefix="/admin/retention", tags=["admin-retention"])


def _require_admin(user: dict) -> None:
    if str(user.get("role") or "") != "admin":
        raise HTTPException(status_code=403, detail="Apenas administradores podem executar esta ação.")


@router.get("/xml/dry-run")
def dry_run_retencao_xml(
    limite: int | None = Query(default=None, ge=1, le=5000),
    user: dict = Depends(get_current_user),
) -> dict:
    if settings.mock_mode:
        raise HTTPException(status_code=501, detail="Configure o Supabase para usar este endpoint.")
    _require_admin(user)
    return retention_service.executar_limpeza(apply=False, limite=limite)


@router.post("/xml/apply")
def aplicar_retencao_xml(
    payload: dict | None = None,
    user: dict = Depends(get_current_user),
) -> dict:
    if settings.mock_mode:
        raise HTTPException(status_code=501, detail="Configure o Supabase para usar este endpoint.")
    _require_admin(user)
    payload = payload or {}
    confirm = str(payload.get("confirm") or "").strip().upper()
    if confirm != "APAGAR_XML_ANTIGOS":
        raise HTTPException(status_code=422, detail='Confirmação obrigatória. Envie {"confirm":"APAGAR_XML_ANTIGOS"}.')
    limite = payload.get("limite")
    if limite is not None:
        limite = int(limite)
        if limite < 1 or limite > 5000:
            raise HTTPException(status_code=422, detail="Limite inválido.")
    return retention_service.executar_limpeza(apply=True, limite=limite)
