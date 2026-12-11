from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.schemas.terms import TermsAcceptIn, TermsAcceptanceOut, TermsDeleteIn, TermsStatusOut
from app.security import admin_required, get_current_user
from app.services import terms_service

router = APIRouter(prefix="/terms", tags=["terms"])


@router.get("/status", response_model=TermsStatusOut)
def get_terms_status(user=Depends(get_current_user)) -> TermsStatusOut:
    return TermsStatusOut(**terms_service.get_status(user))


@router.post("/accept", response_model=TermsAcceptanceOut)
def accept_terms(payload: TermsAcceptIn, request: Request, user=Depends(get_current_user)) -> TermsAcceptanceOut:
    ip = request.headers.get("x-forwarded-for")
    if ip:
        ip = ip.split(",")[0].strip()
    else:
        ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    row = terms_service.accept_terms(
        user=user,
        accepted_name=payload.accepted_name,
        accepted_cnpj=payload.accepted_cnpj,
        accepted=payload.accepted,
        term_version=payload.term_version,
        term_hash=payload.term_hash,
        ip_address=ip,
        user_agent=user_agent,
    )
    return TermsAcceptanceOut(**row)


@router.get("/acceptances", response_model=list[TermsAcceptanceOut])
def list_acceptances(admin=Depends(admin_required)) -> list[TermsAcceptanceOut]:
    return [TermsAcceptanceOut(**row) for row in terms_service.list_acceptances()]


@router.delete("/acceptances/{acceptance_id}")
def delete_acceptance(acceptance_id: str, payload: TermsDeleteIn, admin=Depends(admin_required)) -> dict:
    terms_service.delete_acceptance(admin=admin, acceptance_id=acceptance_id, admin_password_value=payload.admin_password)
    return {"message": "Registro excluído."}
