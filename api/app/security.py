"""Autenticação e autorização da API."""

from __future__ import annotations

import json
from typing import Any

from fastapi import Depends, Header, HTTPException, Request, status

from app.config import settings
from app.services import device_service
from app.services.permissions import is_allowed_all, required_modules_for_request
from app.services.supabase_client import get_supabase_admin, maybe_data


def _mock_user() -> dict[str, Any]:
    return {
        "id": "00000000-0000-0000-0000-000000000001",
        "email": "admin@myxml.com.br",
        "role": "admin",
        "name": "Administrador MyXml (mock)",
        "permissions": None,
        "created_by": None,
        "max_contadores": None,
        "device_binding_required": False,
    }


async def _document_types(request: Request) -> list[str]:
    """Coleta todos os tipos de documento citados na requisição.

    Consultas, exportações e ZIPs em lote podem citar mais de um tipo. A
    checagem de permissão precisa considerar cada um deles.
    """
    values: list[str] = []
    for key in ("document_type", "tipo", "type"):
        values.extend(request.query_params.getlist(key))

    if request.method in {"POST", "PUT", "PATCH"}:
        content_type = request.headers.get("content-type", "")
        if "application/json" in content_type:
            try:
                data = json.loads(await request.body() or b"{}")
            except Exception:
                data = None
            if isinstance(data, dict):
                for key in ("document_type", "tipo", "type"):
                    value = data.get(key)
                    if isinstance(value, str):
                        values.append(value)
                for key in ("types", "document_types"):
                    value = data.get(key)
                    if isinstance(value, list):
                        values.extend(str(item) for item in value)
                items = data.get("items")
                if isinstance(items, list):
                    for item in items:
                        if not isinstance(item, dict):
                            continue
                        for key in ("document_type", "tipo", "type"):
                            value = item.get(key)
                            if isinstance(value, str):
                                values.append(value)

    result: list[str] = []
    for value in values:
        tipo = str(value).strip().lower()
        if tipo and tipo not in result:
            result.append(tipo)
    return result


async def get_current_user(
    request: Request,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    """Valida o JWT do Supabase e aplica vínculo de dispositivo + permissões.

    Em MOCK_MODE devolve um usuário administrador local para desenvolvimento.
    """
    if settings.mock_mode:
        return _mock_user()

    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de acesso ausente ou inválido.",
        )

    token = authorization.split(" ", 1)[1].strip()
    client = get_supabase_admin()
    try:
        response = client.auth.get_user(token)
        auth_user = response.user
    except Exception as exc:  # noqa: BLE001 - traduz erro do provedor
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sessão expirada. Entre novamente.",
        ) from exc

    if auth_user is None:
        raise HTTPException(status_code=401, detail="Sessão inválida.")

    metadata = {**(auth_user.app_metadata or {}), **(auth_user.user_metadata or {})}
    profile = maybe_data(
        client.from_("profiles")
        .select("id, full_name, email, role, permissions, created_by, max_contadores, device_binding_required")
        .eq("id", auth_user.id)
        .maybe_single()
        .execute()
    ) or {}

    if not profile:
        # Sem perfil não há papel/permissões confiáveis. Falha fechada.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Perfil não encontrado. Contate o administrador.",
        )

    permissions = profile.get("permissions")
    if isinstance(permissions, str):
        try:
            permissions = json.loads(permissions)
        except Exception:
            # JSON inválido não pode ser interpretado como perfil legado (null).
            permissions = {}

    user = {
        "id": auth_user.id,
        "email": profile.get("email") or auth_user.email,
        # O papel vem SEMPRE do perfil (fonte de verdade). Metadados do Auth
        # podem ser alterados pelo próprio usuário e não servem para autorização.
        "role": profile.get("role") or "contador",
        "name": profile.get("full_name") or metadata.get("full_name") or auth_user.email,
        "permissions": permissions,
        "created_by": profile.get("created_by"),
        "max_contadores": profile.get("max_contadores"),
        "device_binding_required": bool(profile.get("device_binding_required")),
    }

    path = request.url.path
    role = str(user.get("role") or "")

        # 1) V?nculo do dispositivo (desativado por ora).
    # O acesso segue por login + situa??o da licen?a. O c?digo de licen?a
    # permanece no cadastro/perfis para controle administrativo.
    _device_binding_enabled = False
    if (
        _device_binding_enabled
        and role in {"gestor", "contador"}
        and user["device_binding_required"]
        and not path.startswith("/auth")
    ):
        machine = device_service.find_machine(
            client, str(user["id"]), device_service.read_token(request)
        )
        if machine is None:
            raise HTTPException(
                status_code=403,
                detail="Este dispositivo n?o est? vinculado. Informe o c?digo de licen?a.",
                headers={"X-Device-Binding": "required"},
            )
    # 2) Permissões granulares do CONTADOR (legado com permissions=null passa).
    if role == "contador" and user.get("permissions") is not None:
        required = required_modules_for_request(path, await _document_types(request))
        if not is_allowed_all(user, required):
            raise HTTPException(
                status_code=403,
                detail="Seu perfil não tem permissão para acessar este módulo.",
            )

    return user


async def admin_required(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Ação restrita a administradores.")
    return user


async def gestor_or_admin(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    if user.get("role") not in {"admin", "gestor"}:
        raise HTTPException(status_code=403, detail="Ação restrita a administradores e gestores.")
    return user
