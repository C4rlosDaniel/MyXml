"""Vínculo do dispositivo: código de licença e WebAuthn/Passkey."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.config import settings
from app.schemas.device import BindCodeIn, CredentialIn, DeviceStatusOut, MessageOut
from app.security import get_current_user
from app.services import device_service, license_code_service, webauthn_service
from app.services.supabase_client import get_supabase_admin, maybe_data

router = APIRouter(prefix="/auth/device", tags=["device"])


def _guard() -> None:
    if settings.mock_mode:
        raise HTTPException(status_code=501, detail="Configure o Supabase para vincular dispositivos.")


def _audit(client, event_type: str, user: dict, *, machine_id: str | None = None, request: Request | None = None) -> None:
    try:
        client.from_("license_audit_events").insert({
            "event_type": event_type,
            "user_id": user["id"],
            "actor_id": user["id"],
            "machine_id": machine_id,
            "ip": request.client.host if request and request.client else None,
            "user_agent": request.headers.get("user-agent") if request else None,
        }).execute()
    except Exception:
        pass


def _current_machine(client, user: dict, request: Request) -> dict | None:
    return device_service.find_machine(
        client, str(user["id"]), device_service.read_token(request)
    )


@router.get("/status", response_model=DeviceStatusOut)
def status_dispositivo(
    request: Request,
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    client = get_supabase_admin()
    # Vínculo de máquina desativado por ora.
    device_binding_enabled = False
    required = (
        device_binding_enabled
        and str(user.get("role")) in {"gestor", "contador"}
        and bool(user.get("device_binding_required"))
    )
    machine = _current_machine(client, user, request) if required else None
    has_passkey = webauthn_service.has_credentials(client, str(user["id"])) if required else False
    return {
        "required": required,
        "bound": bool(machine) if required else True,
        "has_passkey": has_passkey,
        "webauthn_available": webauthn_service.available() if required else False,
        "machine": machine,
    }


@router.post("/bind", response_model=DeviceStatusOut)
def vincular_com_codigo(
    payload: BindCodeIn,
    request: Request,
    response: Response,
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    client = get_supabase_admin()
    # Modo sem vinculo de maquina/cookie: valida o codigo e ativa a licenca.
    device_binding_enabled = False
    if not device_binding_enabled or not bool(user.get("device_binding_required")):
        license_code_service.redeem_code(
            client,
            user_id=str(user["id"]),
            user_role=str(user.get("role") or ""),
            code=payload.code,
            ip=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
        )
        return {
            "required": False,
            "bound": True,
            "has_passkey": False,
            "webauthn_available": False,
            "machine": None,
        }

    result = license_code_service.bind_code(
        client,
        user_id=str(user["id"]),
        user_role=str(user.get("role") or ""),
        code=payload.code,
        user_agent=request.headers.get("user-agent"),
        ip=request.client.host if request.client else None,
    )
    device_service.set_cookie(response, result["token"])
    return {
        "required": True,
        "bound": True,
        "has_passkey": webauthn_service.has_credentials(client, str(user["id"])),
        "webauthn_available": webauthn_service.available(),
        "machine": result["machine"],
    }


@router.post("/webauthn/register/options")
def opcoes_registro(
    request: Request,
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    client = get_supabase_admin()
    machine = _current_machine(client, user, request)
    if machine is None:
        raise HTTPException(
            status_code=403,
            detail="Vincule este dispositivo com o código de licença antes de ativar o reconhecimento.",
        )
    return webauthn_service.registration_options(client, user)


@router.post("/webauthn/register/verify", response_model=MessageOut)
def concluir_registro(
    payload: CredentialIn,
    request: Request,
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    client = get_supabase_admin()
    machine = _current_machine(client, user, request)
    if machine is None:
        raise HTTPException(
            status_code=403,
            detail="Vincule este dispositivo com o código de licença antes de ativar o reconhecimento.",
        )
    credential = webauthn_service.verify_registration(
        client,
        user,
        payload.credential,
        machine_id=str(machine["id"]),
        user_agent=request.headers.get("user-agent"),
    )
    client.from_("user_machines").update({
        "kind": "webauthn",
        "nickname": device_service.nickname_from_user_agent(request.headers.get("user-agent")),
    }).eq("id", machine["id"]).execute()
    _audit(client, "webauthn_registered", user, machine_id=str(machine["id"]), request=request)
    return {
        "message": "Reconhecimento deste dispositivo ativado.",
        "credential_id": credential.get("credential_id"),
    }


@router.post("/webauthn/authenticate/options")
def opcoes_autenticacao(
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    client = get_supabase_admin()
    return webauthn_service.authentication_options(client, user)


@router.post("/webauthn/authenticate/verify", response_model=DeviceStatusOut)
def concluir_autenticacao(
    payload: CredentialIn,
    request: Request,
    response: Response,
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    client = get_supabase_admin()
    result = webauthn_service.verify_authentication(
        client, user, payload.credential, user_agent=request.headers.get("user-agent")
    )
    device_service.set_cookie(response, result["token"])
    _audit(client, "webauthn_authenticated", user, machine_id=str(result["machine"].get("id")), request=request)
    return {
        "required": True,
        "bound": True,
        "has_passkey": True,
        "webauthn_available": True,
        "machine": result["machine"],
    }
