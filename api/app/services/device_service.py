"""Vínculo do usuário à máquina/dispositivo.

Sistema 100% web (sem agente local). A prova principal é WebAuthn/Passkey; o
cookie HttpOnly é o fallback e também o transporte usado nas requisições da API.

- O cookie guarda um token aleatório. No banco fica somente o hash.
- Se o cookie for apagado, a passkey (se existir) revalida o dispositivo e
  emite um novo cookie, sem pedir novo código de licença.
- Se cookie e passkey não existirem, o dispositivo é desconhecido e exige um
  novo código de licença.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timezone
from typing import Any

from fastapi import Request, Response

from app.config import settings
from app.services.supabase_client import get_supabase_admin, maybe_data

_COOKIE = settings.device_cookie_name


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


def nickname_from_user_agent(user_agent: str | None) -> str:
    ua = (user_agent or "").lower()
    navegador = "Navegador"
    if "edg/" in ua:
        navegador = "Microsoft Edge"
    elif "chrome/" in ua and "chromium" not in ua:
        navegador = "Google Chrome"
    elif "firefox/" in ua:
        navegador = "Firefox"
    elif "safari/" in ua:
        navegador = "Safari"
    sistema = ""
    if "windows" in ua:
        sistema = "Windows"
    elif "mac os" in ua:
        sistema = "macOS"
    elif "android" in ua:
        sistema = "Android"
    elif "iphone" in ua or "ipad" in ua:
        sistema = "iOS"
    elif "linux" in ua:
        sistema = "Linux"
    return f"{navegador} — {sistema}".strip(" —") or "Dispositivo web"


def read_token(request: Request) -> str | None:
    return request.cookies.get(_COOKIE)


def set_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=_COOKIE,
        value=token,
        max_age=settings.device_cookie_max_age,
        httponly=True,
        secure=settings.device_cookie_secure,
        samesite="none" if settings.device_cookie_secure else "lax",
        path="/",
    )


def clear_cookie(response: Response) -> None:
    response.delete_cookie(_COOKIE, path="/")


def find_machine(client: Any, user_id: str, token: str | None) -> dict[str, Any] | None:
    if not token:
        return None
    row = maybe_data(
        client.from_("user_machines")
        .select("*")
        .eq("user_id", user_id)
        .eq("identifier_hash", token_hash(token))
        .eq("status", "active")
        .maybe_single()
        .execute()
    )
    if not row:
        return None
    try:
        client.from_("user_machines").update({
            "last_seen_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }).eq("id", row["id"]).execute()
    except Exception:
        # Atualização de telemetria não pode derrubar a requisição.
        pass
    return row


def create_machine(
    client: Any,
    user_id: str,
    token: str,
    user_agent: str | None,
    *,
    kind: str = "cookie",
) -> dict[str, Any]:
    payload = {
        "user_id": user_id,
        "identifier_hash": token_hash(token),
        "kind": kind,
        "nickname": nickname_from_user_agent(user_agent),
        "status": "active",
        "bound_at": datetime.now(timezone.utc).isoformat(),
        "last_seen_at": datetime.now(timezone.utc).isoformat(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    response = client.from_("user_machines").insert(payload).execute()
    if not response.data:
        raise RuntimeError("Não foi possível vincular este dispositivo.")
    return response.data[0]


def rotate_machine_token(client: Any, machine_id: str, token: str) -> None:
    client.from_("user_machines").update({
        "identifier_hash": token_hash(token),
        "last_seen_at": datetime.now(timezone.utc).isoformat(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }).eq("id", machine_id).execute()


def revoke_machine(client: Any, machine_id: str, revoked_by: str) -> None:
    client.from_("user_machines").update({
        "status": "revoked",
        "revoked_at": datetime.now(timezone.utc).isoformat(),
        "revoked_by": revoked_by,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }).eq("id", machine_id).execute()


def user_machines(client: Any, user_id: str) -> list[dict[str, Any]]:
    rows = (
        client.from_("user_machines")
        .select("id, kind, nickname, status, bound_at, last_seen_at, revoked_at")
        .eq("user_id", user_id)
        .order("bound_at", desc=True)
        .execute()
        .data
        or []
    )
    return rows


def has_active_device(client: Any, user_id: str) -> bool:
    rows = (
        client.from_("user_machines")
        .select("id")
        .eq("user_id", user_id)
        .eq("status", "active")
        .limit(1)
        .execute()
        .data
        or []
    )
    return bool(rows)


def default_client() -> Any:
    return get_supabase_admin()
