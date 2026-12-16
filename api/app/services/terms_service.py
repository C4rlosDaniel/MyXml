from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from app.services import action_history_service, admin_password, cnpj as cnpj_service
from app.services.supabase_client import get_supabase_admin

TERM_VERSION = "MyXml Web 0.1.0 - 2026-12-10"
TERM_HASH = "41fd036111fbc15aa482fd13d9003ec9eb80c5fb856a3b877961c0e30cb790ed"
TERM_TITLE = "MyXml - Termos de Uso e Licença, Política de Privacidade e DPA"


def _is_admin(user: dict[str, Any]) -> bool:
    return str(user.get("role") or "").lower() == "admin"


def _invalidate_profiles_cache_best_effort() -> None:
    """Garante que a coluna Situação em Perfis reflita o aceite imediatamente."""
    try:
        from app.routers.profiles import _invalidate_profiles_cache

        _invalidate_profiles_cache()
    except Exception:
        pass


def _requires_terms(user: dict[str, Any]) -> bool:
    # ADM (dev) isento; gestor/contador devem aceitar
    return not _is_admin(user)


def _get_profile(client: Any, user_id: str) -> dict[str, Any]:
    res = (
        client.from_("profiles")
        .select("id, full_name, email, role, cnpj_responsavel")
        .eq("id", user_id)
        .maybe_single()
        .execute()
    )
    row = res.data or None
    if not row:
        raise HTTPException(status_code=404, detail="Perfil não encontrado.")
    return row


def _get_latest_acceptance(client: Any, user_id: str) -> dict[str, Any] | None:
    res = (
        client.from_("terms_acceptances")
        .select("*")
        .eq("user_id", user_id)
        .eq("term_version", TERM_VERSION)
        .eq("term_hash", TERM_HASH)
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    rows = res.data or []
    return rows[0] if rows else None


def get_status(user: dict[str, Any]) -> dict[str, Any]:
    client = get_supabase_admin()
    profile = _get_profile(client, str(user["id"]))
    acceptance = _get_latest_acceptance(client, str(user["id"]))
    required = _requires_terms(user)
    accepted = acceptance is not None
    return {
        "required": required,
        "accepted": accepted,
        "current_version": TERM_VERSION,
        "current_hash": TERM_HASH,
        "current_title": TERM_TITLE,
        "profile_cnpj": profile.get("cnpj_responsavel"),
        "acceptance": acceptance,
    }


def accept_terms(
    *,
    user: dict[str, Any],
    accepted_name: str,
    accepted_cnpj: str,
    accepted: bool,
    term_version: str,
    term_hash: str,
    ip_address: str | None,
    user_agent: str | None,
) -> dict[str, Any]:
    if not accepted:
        raise HTTPException(status_code=400, detail="Você precisa aceitar os termos para continuar.")
    if term_version != TERM_VERSION or term_hash != TERM_HASH:
        raise HTTPException(status_code=400, detail="A versão do termo está desatualizada. Recarregue a página.")

    client = get_supabase_admin()
    profile = _get_profile(client, str(user["id"]))

    if _is_admin(user):
        # ADM isento, mas se registrar por algum motivo, permitimos não bloquear.
        pass

    profile_cnpj = cnpj_service.normalizar(profile.get("cnpj_responsavel"))
    if not cnpj_service.valido(profile_cnpj):
        raise HTTPException(
            status_code=400,
            detail="O perfil não possui CNPJ válido cadastrado. Atualize o cadastro do perfil antes de aceitar o termo.",
        )

    accepted_cnpj_norm = cnpj_service.normalizar(accepted_cnpj)
    if accepted_cnpj_norm != profile_cnpj:
        raise HTTPException(status_code=400, detail="O CNPJ informado não confere com o CNPJ cadastrado no perfil.")

    existing = _get_latest_acceptance(client, str(user["id"]))
    if existing:
        return existing

    # tenta pegar license_id atual
    license_id = None
    try:
        lic = (
            client.from_("licenses")
            .select("id")
            .eq("user_id", str(user["id"]))
            .maybe_single()
            .execute()
        )
        if lic.data and lic.data.get("id"):
            license_id = lic.data["id"]
    except Exception:
        license_id = None

    row = {
        "user_id": str(user["id"]),
        "user_email": str(profile.get("email") or user.get("email") or ""),
        "user_role": str(profile.get("role") or user.get("role") or ""),
        "user_name": profile.get("full_name") or user.get("name"),
        "accepted_name": accepted_name,
        "accepted_cnpj": accepted_cnpj_norm,
        "profile_cnpj": profile_cnpj,
        "term_version": TERM_VERSION,
        "term_hash": TERM_HASH,
        "term_title": TERM_TITLE,
        "ip_address": ip_address,
        "user_agent": user_agent,
        "license_id": license_id,
        "source": "web",
    }
    res = client.from_("terms_acceptances").insert(row).execute()
    data = (res.data or [None])[0]
    if not data:
        raise HTTPException(status_code=500, detail="Não foi possível registrar o aceite do termo.")

    try:
        action_history_service.record_action(
            client,
            actor=user,
            action_code="TERMOS_ACEITOS",
            action_label=f"Aceitou os termos ({TERM_VERSION})",
            module="termos",
            target_type="terms_acceptance",
            target_id=str(data.get("id")),
            target_name=accepted_name,
            details={
                "term_version": TERM_VERSION,
                "term_hash": TERM_HASH,
                "accepted_cnpj": cnpj_service.mascarar(accepted_cnpj_norm),
                "profile_cnpj": cnpj_service.mascarar(profile_cnpj),
            },
        )
    except Exception:
        pass

    _invalidate_profiles_cache_best_effort()
    return data


def list_acceptances() -> list[dict[str, Any]]:
    client = get_supabase_admin()
    res = (
        client.from_("terms_acceptances")
        .select("id, created_at, user_id, user_email, user_role, user_name, accepted_name, accepted_cnpj, profile_cnpj, term_version, term_hash, term_title, ip_address")
        .order("created_at", desc=True)
        .limit(500)
        .execute()
    )
    return list(res.data or [])


def delete_acceptance(*, admin: dict[str, Any], acceptance_id: str, admin_password_value: str) -> None:
    admin_password.verify(admin, admin_password_value)
    client = get_supabase_admin()
    existing = (
        client.from_("terms_acceptances")
        .select("id, user_email, accepted_name, term_version")
        .eq("id", acceptance_id)
        .maybe_single()
        .execute()
    )
    row = existing.data or None
    if not row:
        raise HTTPException(status_code=404, detail="Registro de aceite não encontrado.")

    client.from_("terms_acceptances").delete().eq("id", acceptance_id).execute()
    _invalidate_profiles_cache_best_effort()

    try:
        action_history_service.record_action(
            client,
            actor=admin,
            action_code="TERMOS_EXCLUIDOS",
            action_label=f"Excluiu registro de aceite de termo ({row.get('user_email')})",
            module="termos",
            target_type="terms_acceptance",
            target_id=str(acceptance_id),
            target_name=str(row.get("accepted_name") or row.get("user_email") or acceptance_id),
            details={"term_version": row.get("term_version")},
        )
    except Exception:
        pass
