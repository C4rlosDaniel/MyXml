"""Gestão de perfis: ADM cria Gestor/Contador; Gestor cria apenas Contador."""

from __future__ import annotations
import time

from fastapi import APIRouter, Depends, HTTPException, Request

from app.config import settings
from app.schemas.profile import (
    CertificateOut,
    LicenseCodeOut,
    MessageOut,
    PasswordResetIn,
    ProfileCreateIn,
    ProfileCreatedOut,
    ProfileListOut,
    ProfileOut,
    ProfileUpdateIn,
)
from app.security import gestor_or_admin
from app.services import profile_service
from app.services.action_history_service import get_client_ip
from app.services.supabase_client import get_supabase_admin

router = APIRouter(prefix="/profiles", tags=["profiles"])


def _guard() -> None:
    if settings.mock_mode:
        raise HTTPException(status_code=501, detail="Configure o Supabase para gerenciar perfis.")


_PROFILES_CACHE: dict[str, tuple[float, dict]] = {}
_PROFILES_CACHE_TTL = 60.0


def _invalidate_profiles_cache() -> None:
    _PROFILES_CACHE.clear()


@router.get("", response_model=ProfileListOut)
def listar_perfis(actor: dict = Depends(gestor_or_admin)) -> dict:
    _guard()
    key = str(actor.get("id") or "")
    agora = time.monotonic()
    cached = _PROFILES_CACHE.get(key)
    if cached and (agora - cached[0]) < _PROFILES_CACHE_TTL:
        return cached[1]
    data = profile_service.list_profiles(actor, get_supabase_admin())
    _PROFILES_CACHE[key] = (agora, data)
    return data


@router.get("/certificates/available", response_model=list[CertificateOut])
def certificados_disponiveis(actor: dict = Depends(gestor_or_admin)) -> list[dict]:
    _guard()
    return profile_service.available_certificates(actor, client=get_supabase_admin())


@router.post("", response_model=ProfileCreatedOut, status_code=201)
def criar_perfil(
    payload: ProfileCreateIn,
    request: Request,
    actor: dict = Depends(gestor_or_admin),
) -> dict:
    _guard()
    result = profile_service.create_profile(
        actor,
        payload.model_dump(),
        client=get_supabase_admin(),
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    _invalidate_profiles_cache()
    return result


@router.patch("/{user_id}", response_model=ProfileOut)
def atualizar_perfil(
    user_id: str,
    payload: ProfileUpdateIn,
    actor: dict = Depends(gestor_or_admin),
) -> dict:
    _guard()
    dados = {k: v for k, v in payload.model_dump().items() if v is not None}
    result = profile_service.update_profile(
        actor, user_id, dados, client=get_supabase_admin()
    )
    _invalidate_profiles_cache()
    return result


@router.delete("/{user_id}", response_model=MessageOut)
def excluir_perfil(user_id: str, actor: dict = Depends(gestor_or_admin)) -> dict:
    _guard()
    _invalidate_profiles_cache()
    profile_service.delete_profile(actor, user_id, client=get_supabase_admin())
    return {"message": "Perfil removido do sistema."}


@router.post("/{user_id}/password", response_model=MessageOut)
def redefinir_senha(
    user_id: str,
    payload: PasswordResetIn,
    actor: dict = Depends(gestor_or_admin),
) -> dict:
    _guard()
    _invalidate_profiles_cache()
    profile_service.reset_password(
        actor, user_id, payload.password, client=get_supabase_admin()
    )
    return {"message": "Senha redefinida."}


@router.post("/{user_id}/license-code", response_model=LicenseCodeOut)
def gerar_codigo(
    user_id: str,
    request: Request,
    actor: dict = Depends(gestor_or_admin),
) -> dict:
    _guard()
    code = profile_service.generate_new_code(
        actor,
        user_id,
        client=get_supabase_admin(),
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    target = profile_service._target_or_404(get_supabase_admin(), user_id)
    return {
        "user_id": user_id,
        "role_scope": target.get("role"),
        "code": code,
    }


@router.get("/{user_id}/machines")
def listar_maquinas(user_id: str, actor: dict = Depends(gestor_or_admin)) -> list[dict]:
    _guard()
    return profile_service.list_machines(actor, user_id, client=get_supabase_admin())


@router.post("/{user_id}/machines/{machine_id}/revoke", response_model=MessageOut)
def revogar_maquina(
    user_id: str,
    machine_id: str,
    actor: dict = Depends(gestor_or_admin),
) -> dict:
    _guard()
    _invalidate_profiles_cache()
    profile_service.revoke_machine(
        actor, user_id, machine_id, client=get_supabase_admin()
    )
    return {"message": "Vínculo da máquina revogado. Um novo código será necessário."}
