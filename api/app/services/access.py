"""Escopo de acesso por empresa.

O cliente admin usa service role e ignora RLS, então o filtro por
company_members precisa ser aplicado explicitamente nas consultas.
"""

from __future__ import annotations

from typing import Any


def allowed_company_ids(user: dict[str, Any], client: Any) -> list[str] | None:
    """Retorna os ids de empresa do usuário, ou None para administradores (todas).

    Para CONTADOR com vínculo de certificados (profile_certificates), esse
    vínculo é a fonte de verdade e vale imediatamente. Contadores legados sem
    vínculo continuam restritos apenas às memberships, como antes.

    GESTOR usa as empresas atribuídas pelo ADM (company_members), não vínculos
    de certificado de contador. Assim, um perfil promovido de contador para
    gestor não fica preso aos vínculos antigos.
    """
    if user.get("role") == "admin":
        return None

    if user.get("role") == "contador":
        vinculados = (
            client.from_("profile_certificates")
            .select("company_id")
            .eq("user_id", user["id"])
            .execute()
            .data
            or []
        )
        if vinculados:
            return [str(row["company_id"]) for row in vinculados if row.get("company_id")]

    response = (
        client.from_("company_members")
        .select("company_id")
        .eq("user_id", user["id"])
        .execute()
    )
    return [str(row["company_id"]) for row in (response.data or [])]
