"""WebAuthn/Passkey — prova principal de que o dispositivo foi autorizado.

A credencial fica no autenticador (Windows Hello, Touch ID, chave de segurança)
e não é apagada quando o usuário limpa cookies. Depois de uma autenticação
WebAuthn bem-sucedida emitimos um novo cookie HttpOnly para as requisições da API.

Se a biblioteca `webauthn` não estiver instalada no ambiente, os endpoints
retornam 503 e o fallback por código/cookie continua funcionando.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException

from app.config import settings
from app.services import device_service
from app.services.supabase_client import maybe_data

try:  # pragma: no cover - depende do ambiente de deploy
    import webauthn
    from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
    from webauthn.helpers.structs import (
        PublicKeyCredentialDescriptor,
    )

    WEBAUTHN_AVAILABLE = True
except Exception:  # noqa: BLE001
    webauthn = None  # type: ignore[assignment]
    WEBAUTHN_AVAILABLE = False


def available() -> bool:
    return WEBAUTHN_AVAILABLE


def _ensure_available() -> None:
    if not WEBAUTHN_AVAILABLE:
        raise HTTPException(
            status_code=503,
            detail="Reconhecimento do dispositivo indisponível neste servidor. Use o código de licença.",
        )


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _store_challenge(client: Any, user_id: str, challenge: bytes, kind: str) -> None:
    client.from_("webauthn_challenges").insert({
        "user_id": user_id,
        "challenge": bytes_to_base64url(challenge),
        "kind": kind,
        "expires_at": (_now() + timedelta(minutes=5)).isoformat(),
    }).execute()


def _pop_challenge(client: Any, user_id: str, kind: str) -> bytes:
    rows = (
        client.from_("webauthn_challenges")
        .select("id, challenge, expires_at")
        .eq("user_id", user_id)
        .eq("kind", kind)
        .order("created_at", desc=True)
        .limit(1)
        .execute()
        .data
        or []
    )
    if not rows:
        raise HTTPException(status_code=400, detail="Desafio de segurança expirado. Tente novamente.")
    row = rows[0]
    try:
        client.from_("webauthn_challenges").delete().eq("id", row["id"]).execute()
    except Exception:
        pass
    try:
        expires = datetime.fromisoformat(str(row["expires_at"]).replace("Z", "+00:00"))
        if expires < _now():
            raise HTTPException(status_code=400, detail="Desafio de segurança expirado. Tente novamente.")
    except HTTPException:
        raise
    except Exception:
        pass
    return base64url_to_bytes(str(row["challenge"]))


def _credentials(client: Any, user_id: str) -> list[dict[str, Any]]:
    return (
        client.from_("webauthn_credentials")
        .select("*")
        .eq("user_id", user_id)
        .execute()
        .data
        or []
    )


def has_credentials(client: Any, user_id: str) -> bool:
    if not WEBAUTHN_AVAILABLE:
        return False
    rows = (
        client.from_("webauthn_credentials")
        .select("id")
        .eq("user_id", user_id)
        .limit(1)
        .execute()
        .data
        or []
    )
    return bool(rows)


def registration_options(client: Any, user: dict[str, Any]) -> dict[str, Any]:
    _ensure_available()
    existing = _credentials(client, user["id"])
    descriptors = [
        PublicKeyCredentialDescriptor(id=base64url_to_bytes(str(c["credential_id"])))
        for c in existing
    ]
    options = webauthn.generate_registration_options(
        rp_id=settings.webauthn_rp_id,
        rp_name=settings.webauthn_rp_name,
        user_id=str(user["id"]).encode("utf-8"),
        user_name=str(user.get("email") or "usuario@myxml"),
        user_display_name=str(user.get("name") or user.get("email") or "Usuário MyXml"),
        exclude_credentials=descriptors,
    )
    _store_challenge(client, str(user["id"]), options.challenge, "registration")
    return json.loads(webauthn.options_to_json(options))


def verify_registration(
    client: Any,
    user: dict[str, Any],
    credential: dict[str, Any],
    *,
    machine_id: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    _ensure_available()
    challenge = _pop_challenge(client, str(user["id"]), "registration")
    try:
        verified = webauthn.verify_registration_response(
            credential=json.dumps(credential),
            expected_challenge=challenge,
            expected_rp_id=settings.webauthn_rp_id,
            expected_origin=settings.webauthn_origin,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail="Não foi possível validar este dispositivo.") from exc

    credential_id = bytes_to_base64url(verified.credential_id)
    public_key = bytes_to_base64url(verified.credential_public_key)
    transports = ",".join(str(t) for t in (credential.get("response", {}).get("transports") or []))
    payload = {
        "user_id": str(user["id"]),
        "machine_id": machine_id,
        "credential_id": credential_id,
        "public_key": public_key,
        "sign_count": int(verified.sign_count or 0),
        "transports": transports or None,
        "aaguid": str(getattr(verified, "aaguid", "") or ""),
        "nickname": device_service.nickname_from_user_agent(user_agent),
        "created_at": _now().isoformat(),
    }
    response = client.from_("webauthn_credentials").insert(payload).execute()
    if not response.data:
        raise HTTPException(status_code=500, detail="Não foi possível guardar a credencial do dispositivo.")
    return response.data[0]


def authentication_options(client: Any, user: dict[str, Any]) -> dict[str, Any]:
    _ensure_available()
    existing = _credentials(client, str(user["id"]))
    if not existing:
        raise HTTPException(status_code=404, detail="Nenhum dispositivo reconhecido para este usuário.")
    descriptors = [
        PublicKeyCredentialDescriptor(id=base64url_to_bytes(str(c["credential_id"])))
        for c in existing
    ]
    options = webauthn.generate_authentication_options(
        rp_id=settings.webauthn_rp_id,
        allow_credentials=descriptors,
    )
    _store_challenge(client, str(user["id"]), options.challenge, "authentication")
    return json.loads(webauthn.options_to_json(options))


def verify_authentication(
    client: Any,
    user: dict[str, Any],
    credential: dict[str, Any],
    *,
    user_agent: str | None = None,
) -> dict[str, Any]:
    _ensure_available()
    credential_id = str(credential.get("id") or "")
    if not credential_id:
        raise HTTPException(status_code=400, detail="Credencial do dispositivo inválida.")
    row = maybe_data(
        client.from_("webauthn_credentials")
        .select("*")
        .eq("user_id", str(user["id"]))
        .eq("credential_id", credential_id)
        .maybe_single()
        .execute()
    )
    if not row:
        raise HTTPException(status_code=400, detail="Dispositivo não reconhecido.")

    challenge = _pop_challenge(client, str(user["id"]), "authentication")
    try:
        verified = webauthn.verify_authentication_response(
            credential=json.dumps(credential),
            expected_challenge=challenge,
            expected_rp_id=settings.webauthn_rp_id,
            expected_origin=settings.webauthn_origin,
            credential_public_key=base64url_to_bytes(str(row["public_key"])),
            credential_current_sign_count=int(row.get("sign_count") or 0),
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail="Não foi possível confirmar este dispositivo.") from exc

    client.from_("webauthn_credentials").update({
        "sign_count": int(verified.new_sign_count or 0),
        "last_used_at": _now().isoformat(),
    }).eq("id", row["id"]).execute()

    token = device_service.new_token()
    machine_id = row.get("machine_id")
    if machine_id:
        current = maybe_data(
            client.from_("user_machines")
            .select("id, status")
            .eq("id", machine_id)
            .maybe_single()
            .execute()
        )
        if not current or current.get("status") != "active":
            raise HTTPException(
                status_code=403,
                detail="Este dispositivo foi revogado. Peça um novo código de licença.",
            )
        device_service.rotate_machine_token(client, str(machine_id), token)
        machine = maybe_data(
            client.from_("user_machines").select("*").eq("id", machine_id).maybe_single().execute()
        ) or {"id": machine_id}
    else:
        machine = device_service.create_machine(
            client, str(user["id"]), token, user_agent, kind="webauthn"
        )
        client.from_("webauthn_credentials").update({
            "machine_id": machine["id"],
        }).eq("id", row["id"]).execute()

    return {"machine": machine, "token": token}
