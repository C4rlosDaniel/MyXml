"""Quem pode autorizar/gerenciar a busca automática de um certificado/empresa.

Regra de negócio:
- O perfil que cadastrou o certificado no cofre (company_certificates.uploaded_by)
  pode autorizar a busca automática.
- Perfis com quem o dono compartilhou o certificado (profile_certificates) também
  podem autorizar, desde que o vínculo tenha sido criado pelo próprio dono.
  No caso do Gestor, apenas os Contadores que ele compartilhou.
- O perfil ADM não tem acesso implícito à autorização de certificado de outro
  perfil só por ser ADM.
"""

from __future__ import annotations

from typing import Any

from app.services.access import allowed_company_ids


def _load_certificates(client: Any, company_id: str | None = None) -> list[dict[str, Any]]:
    try:
        query = client.from_("company_certificates").select("company_id, uploaded_by")
        if company_id:
            query = query.eq("company_id", company_id)
        rows = query.execute().data or []
    except Exception:
        # Compatibilidade antes da migration 0048 (coluna uploaded_by ausente).
        query = client.from_("company_certificates").select("company_id")
        if company_id:
            query = query.eq("company_id", company_id)
        rows = query.execute().data or []
        rows = [{**dict(row), "uploaded_by": None} for row in rows]
    return [dict(row) for row in rows if row.get("company_id")]


def _links_by_company(client: Any, user_id: str) -> dict[str, dict[str, Any]]:
    rows = (
        client.from_("profile_certificates")
        .select("company_id, created_by")
        .eq("user_id", user_id)
        .execute()
        .data
        or []
    )
    return {
        str(row["company_id"]): dict(row)
        for row in rows
        if row.get("company_id")
    }


def _is_authorized(
    cert: dict[str, Any],
    link: dict[str, Any] | None,
    user_id: str,
    role: str | None = None,
) -> bool:
    owner_id = str(cert.get("uploaded_by") or "") or None
    if owner_id and owner_id == user_id:
        return True
    if not link:
        # Certificados anteriores à migration 0048 não têm proprietário.
        # ADM/GESTOR com acesso à empresa continuam podendo gerenciá-los.
        return str(role or "").lower() in {"admin", "gestor"} and not owner_id
    if not owner_id:
        # Legado sem dono registrado: mantém quem recebeu vínculo explícito.
        return True
    shared_by = str(link.get("created_by") or "") or None
    if shared_by and shared_by != owner_id:
        return False
    return True


def authorizable_company_ids(user: dict[str, Any], client: Any) -> set[str]:
    """Empresas cujo certificado o usuário pode autorizar/gerenciar na busca automática."""
    user_id = str(user.get("id") or "")
    if not user_id:
        return set()

    allowed = allowed_company_ids(user, client)
    allowed_ids = None if allowed is None else {str(cid) for cid in allowed}

    certificates = _load_certificates(client)
    links = _links_by_company(client, user_id)

    result: set[str] = set()
    for cert in certificates:
        company_id = str(cert.get("company_id") or "")
        if not company_id:
            continue
        if allowed_ids is not None and company_id not in allowed_ids:
            continue
        if _is_authorized(cert, links.get(company_id), user_id, user.get("role")):
            result.add(company_id)
    return result


def can_authorize_certificate(user: dict[str, Any], company_id: str, client: Any) -> bool:
    company_id = str(company_id or "")
    if not company_id:
        return False
    return company_id in authorizable_company_ids(user, client)
