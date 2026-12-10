"""Códigos de licença de uso único, vinculados ao usuário e à máquina.

Regras:
  - aleatoriedade criptográfica (secrets);
  - banco guarda somente o hash (com pepper opcional);
  - comparação em tempo constante;
  - uso único; gerar novo código revoga o anterior ainda disponível;
  - role_scope garante que código de GESTOR só sirva para GESTOR e o de
    GESTOR só possa ser gerado para CONTADOR (validado no serviço de perfis);
  - rate limit / bloqueio temporário por código.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException

from app.config import settings
from app.services import device_service
from app.services.supabase_client import get_supabase_admin, maybe_data

_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # sem I/O/0/1
_MAX_ATTEMPTS = 5
_LOCK_MINUTES = 15
_GENERIC_ERROR = "Código de licença inválido ou expirado. Confira e tente novamente."


def normalize_code(code: str) -> str:
    return "".join(ch for ch in (code or "").upper() if ch.isalnum())


def _hash(code: str) -> str:
    raw = normalize_code(code).encode("utf-8")
    pepper = (settings.license_code_pepper or "").encode("utf-8")
    return hmac.new(pepper, raw, hashlib.sha256).hexdigest()


def _generate_raw_code() -> str:
    bloco = lambda: "".join(secrets.choice(_ALPHABET) for _ in range(4))  # noqa: E731
    return "MYXML-" + "-".join(bloco() for _ in range(4))


def _audit(
    client: Any,
    event_type: str,
    *,
    user_id: str | None = None,
    actor_id: str | None = None,
    code_id: str | None = None,
    machine_id: str | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
    detail: dict | None = None,
) -> None:
    try:
        client.from_("license_audit_events").insert({
            "event_type": event_type,
            "user_id": user_id,
            "actor_id": actor_id,
            "code_id": code_id,
            "machine_id": machine_id,
            "ip": ip,
            "user_agent": user_agent,
            "detail": detail or {},
        }).execute()
    except Exception:
        # Auditoria nunca impede a operação principal.
        pass


def generate_code(
    client: Any,
    *,
    user_id: str,
    role_scope: str,
    generated_by: str,
    ip: str | None = None,
    user_agent: str | None = None,
) -> str:
    """Revoga códigos disponíveis anteriores e cria um novo. Devolve o código cru."""
    if role_scope not in {"gestor", "contador"}:
        raise ValueError("Escopo de código inválido.")

    # Invalida códigos anteriores ainda não usados.
    client.from_("license_codes").update({
        "status": "revogado",
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }).eq("user_id", user_id).eq("status", "disponivel").execute()

    raw = _generate_raw_code()
    response = client.from_("license_codes").insert({
        "user_id": user_id,
        "code_hash": _hash(raw),
        "status": "disponivel",
        "role_scope": role_scope,
        "generated_by": generated_by,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "failed_attempts": 0,
    }).execute()
    if not response.data:
        raise RuntimeError("Não foi possível gerar o código de licença.")
    code_id = response.data[0].get("id")
    _audit(
        client,
        "code_generated",
        user_id=user_id,
        actor_id=generated_by,
        code_id=code_id,
        ip=ip,
        user_agent=user_agent,
        detail={"role_scope": role_scope},
    )
    return raw


def _latest_available(client: Any, user_id: str) -> dict[str, Any] | None:
    rows = (
        client.from_("license_codes")
        .select("*")
        .eq("user_id", user_id)
        .eq("status", "disponivel")
        .order("generated_at", desc=True)
        .limit(1)
        .execute()
        .data
        or []
    )
    return rows[0] if rows else None


def _lock_remaining(row: dict[str, Any]) -> int:
    locked = row.get("locked_until")
    if not locked:
        return 0
    try:
        until = datetime.fromisoformat(str(locked).replace("Z", "+00:00"))
    except ValueError:
        return 0
    restante = int((until - datetime.now(timezone.utc)).total_seconds())
    return max(restante, 0)


def _validate_available_code(
    client, *, user_id, user_role, code, ip, user_agent):
    row = _latest_available(client, user_id)
    if not row:
        _audit(client, "code_failed", user_id=user_id, ip=ip, user_agent=user_agent,
               detail={"motivo": "sem_codigo_disponivel"})
        raise HTTPException(status_code=400, detail=_GENERIC_ERROR)
    if _lock_remaining(row):
        raise HTTPException(status_code=429, detail="Muitas tentativas. Aguarde alguns minutos e tente novamente.")
    if str(row.get("role_scope")) != str(user_role):
        _registrar_falha(client, row, user_id, ip, user_agent, "escopo_incompativel")
        raise HTTPException(status_code=400, detail=_GENERIC_ERROR)
    if not hmac.compare_digest(str(row.get("code_hash") or ""), _hash(code)):
        _registrar_falha(client, row, user_id, ip, user_agent, "codigo_invalido")
        raise HTTPException(status_code=400, detail=_GENERIC_ERROR)
    return row

def _consume_code(client, row, *, machine_id=None):
    used = client.from_("license_codes").update({
        "status": "usado",
        "used_at": datetime.now(timezone.utc).isoformat(),
        "machine_id": machine_id,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }).eq("id", row["id"]).eq("status", "disponivel").execute()
    if not used.data:
        raise HTTPException(status_code=400, detail=_GENERIC_ERROR)

def redeem_code(client, *, user_id, user_role, code, ip=None, user_agent=None):
    """Valida o codigo de uso unico e ativa a licenca (sem vinculo de maquina)."""
    row = _validate_available_code(client, user_id=user_id, user_role=user_role, code=code, ip=ip, user_agent=user_agent)
    _consume_code(client, row)
    client.from_("licenses").update({"status": "ativo", "updated_at": datetime.now(timezone.utc).isoformat()}).eq("user_id", user_id).execute()
    _audit(client, "code_used", user_id=user_id, actor_id=user_id, code_id=row["id"], ip=ip, user_agent=user_agent, detail={"modo": "redeem"})
    return {"ok": True}

def bind_code(client, *, user_id, user_role, code, user_agent, ip=None):
    """Valida o codigo e vincula a maquina. Devolve machine + token do cookie."""
    row = _validate_available_code(client, user_id=user_id, user_role=user_role, code=code, ip=ip, user_agent=user_agent)
    token = device_service.new_token()
    machine = device_service.create_machine(client, user_id, token, user_agent, kind="cookie")
    try:
        _consume_code(client, row, machine_id=machine["id"])
    except HTTPException:
        try:
            device_service.revoke_machine(client, machine["id"], user_id)
        except Exception:
            pass
        _audit(client, "code_failed", user_id=user_id, actor_id=user_id, code_id=row["id"], ip=ip, user_agent=user_agent, detail={"motivo": "codigo_ja_utilizado"})
        raise
    client.from_("licenses").update({"status": "ativo", "updated_at": datetime.now(timezone.utc).isoformat()}).eq("user_id", user_id).execute()
    _audit(client, "code_used", user_id=user_id, actor_id=user_id, code_id=row["id"], machine_id=machine["id"], ip=ip, user_agent=user_agent)
    _audit(client, "machine_bound", user_id=user_id, actor_id=user_id, code_id=row["id"], machine_id=machine["id"], ip=ip, user_agent=user_agent, detail={"kind": "cookie"})
    return {"machine": machine, "token": token}


def _registrar_falha(
    client: Any,
    row: dict[str, Any],
    user_id: str,
    ip: str | None,
    user_agent: str | None,
    motivo: str,
) -> None:
    attempts = int(row.get("failed_attempts") or 0) + 1
    changes: dict[str, Any] = {
        "failed_attempts": attempts,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    if attempts >= _MAX_ATTEMPTS:
        changes["locked_until"] = (
            datetime.now(timezone.utc) + timedelta(minutes=_LOCK_MINUTES)
        ).isoformat()
    client.from_("license_codes").update(changes).eq("id", row["id"]).execute()
    _audit(
        client,
        "code_failed",
        user_id=user_id,
        actor_id=user_id,
        code_id=row["id"],
        ip=ip,
        user_agent=user_agent,
        detail={"motivo": motivo, "tentativa": attempts},
    )


def latest_code_info(client: Any, user_id: str) -> dict[str, Any] | None:
    rows = (
        client.from_("license_codes")
        .select("id, status, role_scope, generated_at, used_at, failed_attempts, locked_until")
        .eq("user_id", user_id)
        .order("generated_at", desc=True)
        .limit(1)
        .execute()
        .data
        or []
    )
    return rows[0] if rows else None


def default_client() -> Any:
    return get_supabase_admin()
