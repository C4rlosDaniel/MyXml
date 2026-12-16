"""Regras de perfis ADM / GESTOR / CONTADOR.

Toda regra de propriedade, limite e permissão é aplicada aqui, no back-end.
O front nunca é fonte de verdade.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException

from app.services import action_history_service, certificate_vault, device_service, license_code_service, password_vault
from app.services.access import allowed_company_ids
from app.services.permissions import normalize_permissions
from app.services.supabase_client import get_supabase_admin, maybe_data

_GESTOR_LIMIT_MSG = (
    "Limite de perfis atingido. O administrador precisa aumentar o limite "
    "de contadores deste Gestor."
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_permissions(value: Any) -> dict[str, bool] | None:
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except Exception:
            # Formato inválido não pode virar acesso total (null = legado).
            return {}
    if not isinstance(value, dict):
        return {}
    return {str(k): bool(v) for k, v in value.items()}


def _user_from_auth_response(response: Any) -> Any:
    user = getattr(response, "user", None)
    if user is None and isinstance(response, dict):
        user = response.get("user")
    return user


def _target_or_404(client: Any, user_id: str) -> dict[str, Any]:
    row = maybe_data(
        client.from_("profiles")
        .select("id, full_name, email, cnpj_responsavel, role, created_by, max_contadores, permissions, device_binding_required, created_at")
        .eq("id", user_id)
        .maybe_single()
        .execute()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Perfil não encontrado.")
    row = dict(row)
    row["permissions"] = _parse_permissions(row.get("permissions"))
    return row


def can_manage(actor: dict[str, Any], target: dict[str, Any]) -> bool:
    role = actor.get("role")
    if role == "admin":
        return True
    if role != "gestor":
        return False
    return (
        target.get("role") == "contador"
        and str(target.get("created_by") or "") == str(actor.get("id") or "")
    )


def _authorize(actor: dict[str, Any], target: dict[str, Any]) -> None:
    if not can_manage(actor, target):
        raise HTTPException(
            status_code=403,
            detail="Você não tem permissão para gerenciar este perfil.",
        )


def count_contadores(client: Any, gestor_id: str) -> int:
    rows = (
        client.from_("profiles")
        .select("id")
        .eq("created_by", gestor_id)
        .eq("role", "contador")
        .execute()
        .data
        or []
    )
    return len(rows)


def enforce_limit(actor: dict[str, Any], used: int) -> None:
    """Valida o limite de contadores do Gestor. Admin não é limitado."""
    if actor.get("role") != "gestor":
        return
    limite = int(actor.get("max_contadores") or 0)
    if used >= limite:
        raise HTTPException(status_code=403, detail=_GESTOR_LIMIT_MSG)


def _license_row(client: Any, user_id: str) -> dict[str, Any] | None:
    return maybe_data(
        client.from_("licenses")
        .select("id, status, valid_until, max_certificados_empresas")
        .eq("user_id", user_id)
        .maybe_single()
        .execute()
    )


def _certificate_company_ids(client: Any, user_id: str) -> list[str]:
    rows = (
        client.from_("profile_certificates")
        .select("company_id")
        .eq("user_id", user_id)
        .execute()
        .data
        or []
    )
    return [str(r["company_id"]) for r in rows if r.get("company_id")]


def _member_company_ids(client: Any, user_id: str) -> list[str]:
    rows = (
        client.from_("company_members")
        .select("company_id")
        .eq("user_id", user_id)
        .execute()
        .data
        or []
    )
    return [str(r["company_id"]) for r in rows if r.get("company_id")]


def _gestor_certificate_company_ids(client: Any, user_id: str) -> list[str]:
    ids = _member_company_ids(client, user_id)
    if not ids:
        return []
    rows = (
        client.from_("company_certificates")
        .select("company_id")
        .in_("company_id", ids)
        .execute()
        .data
        or []
    )
    return [str(r["company_id"]) for r in rows if r.get("company_id")]


def _machines(client: Any, user_id: str) -> list[dict[str, Any]]:
    try:
        return device_service.user_machines(client, user_id)
    except Exception:
        return []


def _profile_out(client: Any, row: dict[str, Any]) -> dict[str, Any]:
    row = dict(row)
    row["permissions"] = _parse_permissions(row.get("permissions"))
    lic = _license_row(client, str(row["id"])) or {}
    terms_accepted = True
    role = str(row.get("role") or "")
    if role != "admin":
        try:
            from app.services.terms_service import TERM_VERSION, TERM_HASH
            ta = client.from_("terms_acceptances").select("id").eq("user_id", str(row["id"])).eq("term_version", TERM_VERSION).eq("term_hash", TERM_HASH).limit(1).execute()
            terms_accepted = bool(ta.data)
        except Exception:
            terms_accepted = False
    return {
        "id": str(row["id"]),
        "full_name": str(row.get("full_name") or ""),
        "email": str(row.get("email") or ""),
        "cnpj_responsavel": row.get("cnpj_responsavel"),
        "terms_accepted": terms_accepted,
        "role": str(row.get("role") or "contador"),
        "created_by": str(row["created_by"]) if row.get("created_by") else None,
        "max_contadores": row.get("max_contadores"),
        "permissions": row.get("permissions"),
        "device_binding_required": bool(row.get("device_binding_required")),
        "created_at": row.get("created_at"),
        "license_id": str(lic["id"]) if lic.get("id") else None,
        "license_status": lic.get("status"),
        "valid_until": lic.get("valid_until"),
        "max_certificados_empresas": lic.get("max_certificados_empresas"),
        "certificate_company_ids": (
            _certificate_company_ids(client, str(row["id"]))
            if row.get("role") == "contador"
            else _gestor_certificate_company_ids(client, str(row["id"]))
            if row.get("role") == "gestor"
            else []
        ),
        "machines": _machines(client, str(row["id"]))
        if row.get("role") in {"gestor", "contador"} else [],
    }


def list_profiles(actor: dict[str, Any], client: Any | None = None) -> dict[str, Any]:
    client = client or get_supabase_admin()
    if actor.get("role") not in {"admin", "gestor"}:
        raise HTTPException(status_code=403, detail="Acesso restrito a administradores e gestores.")

    query = client.from_("profiles").select(
        "id, full_name, email, cnpj_responsavel, role, created_by, max_contadores, permissions, device_binding_required, created_at"
    )
    if actor.get("role") == "gestor":
        query = query.eq("created_by", actor["id"]).eq("role", "contador")
    rows = query.order("created_at", desc=True).execute().data or []

    items = [_profile_out(client, dict(row)) for row in rows]
    used = count_contadores(client, str(actor["id"])) if actor.get("role") == "gestor" else None
    return {
        "items": items,
        "role": actor.get("role"),
        "limit": {
            "used": used,
            "max": actor.get("max_contadores") if actor.get("role") == "gestor" else None,
        },
    }


def _validate_company_ids(
    client: Any,
    actor: dict[str, Any],
    company_ids: list[str],
) -> list[str]:
    ids = list(dict.fromkeys(str(c) for c in company_ids if c))
    if not ids:
        return []
    allowed = allowed_company_ids(actor, client)
    if allowed is not None:
        proibidos = [c for c in ids if c not in allowed]
        if proibidos:
            raise HTTPException(
                status_code=403,
                detail="Você só pode vincular certificados das empresas da sua conta.",
            )
    rows = (
        client.from_("company_certificates")
        .select("company_id")
        .in_("company_id", ids)
        .execute()
        .data
        or []
    )
    encontrados = {str(r["company_id"]) for r in rows if r.get("company_id")}
    ausentes = [c for c in ids if c not in encontrados]
    if ausentes:
        raise HTTPException(
            status_code=422,
            detail="Um ou mais certificados selecionados não existem mais. Atualize a lista.",
        )
    return ids


def _sync_certificates(
    client: Any,
    *,
    target: dict[str, Any],
    actor: dict[str, Any],
    company_ids: list[str],
) -> None:
    user_id = str(target["id"])
    atuais = set(_certificate_company_ids(client, user_id))
    desejados = set(_validate_company_ids(client, actor, company_ids))

    for company_id in desejados - atuais:
        client.from_("profile_certificates").insert({
            "user_id": user_id,
            "company_id": company_id,
            "created_by": actor["id"],
        }).execute()
        try:
            client.from_("company_members").upsert({
                "company_id": company_id,
                "user_id": user_id,
                "role": "contador",
            }, on_conflict="company_id,user_id").execute()
        except Exception:
            pass

    for company_id in atuais - desejados:
        client.from_("profile_certificates").delete().eq("user_id", user_id).eq(
            "company_id", company_id
        ).execute()
        # O vínculo é a fonte de verdade; removê-lo reflete imediatamente a
        # perda de acesso à empresa/certificado.
        try:
            client.from_("company_members").delete().eq("user_id", user_id).eq(
                "company_id", company_id
            ).execute()
        except Exception:
            pass


def _sync_gestor_companies(
    client: Any,
    *,
    gestor_id: str,
    actor: dict[str, Any],
    company_ids: list[str],
) -> None:
    """ADM define quais empresas/certificados ficam sob responsabilidade do Gestor."""
    atuais = set(_member_company_ids(client, gestor_id))
    desejados = set(_validate_company_ids(client, actor, company_ids))
    for company_id in desejados - atuais:
        client.from_("company_members").upsert({
            "company_id": company_id,
            "user_id": gestor_id,
            "role": "gestor",
        }, on_conflict="company_id,user_id").execute()
    for company_id in atuais - desejados:
        client.from_("company_members").delete().eq("user_id", gestor_id).eq(
            "company_id", company_id
        ).execute()


def _create_auth_user(
    client: Any,
    *,
    full_name: str,
    email: str,
    password: str,
    role: str,
) -> str:
    try:
        response = client.auth.admin.create_user({
            "email": email,
            "password": password,
            "email_confirm": True,
            "user_metadata": {"role": role, "full_name": full_name},
        })
    except Exception as exc:  # noqa: BLE001 - traduz erro do provedor
        texto = str(exc).lower()
        if "already" in texto or "registered" in texto or "existe" in texto:
            raise HTTPException(status_code=409, detail="Já existe um usuário com este e-mail.") from exc
        raise HTTPException(status_code=400, detail="Não foi possível criar o usuário.") from exc

    user = _user_from_auth_response(response)
    if user is None or not getattr(user, "id", None):
        raise HTTPException(status_code=400, detail="O provedor não retornou o usuário criado.")
    return str(user.id)


def create_profile(
    actor: dict[str, Any],
    payload: dict[str, Any],
    *,
    client: Any | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    if actor.get("role") not in {"admin", "gestor"}:
        raise HTTPException(status_code=403, detail="Acesso restrito a administradores e gestores.")
    client = client or get_supabase_admin()

    role = str(payload.get("role") or "").strip().lower()
    if role not in {"gestor", "contador"}:
        raise HTTPException(status_code=422, detail="Perfil inválido.")

    if actor.get("role") == "gestor" and role != "contador":
        raise HTTPException(status_code=403, detail="O Gestor só pode criar perfis de Contador.")

    if actor.get("role") == "gestor":
        enforce_limit(actor, count_contadores(client, str(actor["id"])))
    if role == "gestor" and actor.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Somente o administrador cria Gestores.")

    full_name = str(payload.get("full_name") or "").strip()
    email = str(payload.get("email") or "").strip().lower()
    password = str(payload.get("password") or "")
    cnpj_responsavel = str(payload.get("cnpj_responsavel") or "").strip()
    if len(full_name) < 2:
        raise HTTPException(status_code=422, detail="Informe o nome do usu?rio.")
    from app.services import cnpj as cnpj_service
    cnpj_responsavel = cnpj_service.normalizar(cnpj_responsavel)
    if not cnpj_service.valido(cnpj_responsavel):
        raise HTTPException(status_code=422, detail="Informe um CNPJ v?lido da empresa que o usu?rio responde.")
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(status_code=422, detail="E-mail inválido.")
    if len(password) < 6:
        raise HTTPException(status_code=422, detail="A senha deve ter pelo menos 6 caracteres.")

    if maybe_data(
        client.from_("profiles").select("id").eq("email", email).maybe_single().execute()
    ):
        raise HTTPException(status_code=409, detail="Já existe um usuário com este e-mail.")

    max_contadores = 0
    if role == "gestor":
        max_contadores = int(payload.get("max_contadores") or 0)
        if max_contadores < 0:
            raise HTTPException(status_code=422, detail="Limite de perfis inválido.")

    permissions = None
    if role == "contador":
        try:
            permissions = normalize_permissions(payload.get("permissions"))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if permissions is None:
            permissions = {}

    user_id = _create_auth_user(
        client,
        full_name=full_name,
        email=email,
        password=password,
        role=role,
    )

    try:
        client.from_("profiles").update({
            "full_name": full_name,
            "cnpj_responsavel": cnpj_responsavel,
            "created_by": actor["id"],
            "max_contadores": max_contadores,
            "permissions": permissions,
            # V?nculo de m?quina desativado por ora: acesso segue por login+licen?a.
            "device_binding_required": False,
        }).eq("id", user_id).execute()

        days = int(payload.get("days") or 30)
        valid_until = None if days <= 0 else (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()
        lic_patch: dict[str, Any] = {
            # Perfil nasce pendente: acesso só após validar o código de licença.
            "status": "pendente",
            "valid_until": valid_until,
            "activated_by": actor["id"],
            "updated_at": _now(),
        }
        max_cert = payload.get("max_certificados_empresas")
        if actor.get("role") == "admin" and max_cert is not None:
            lic_patch["max_certificados_empresas"] = int(max_cert)
        client.from_("licenses").update(lic_patch).eq("user_id", user_id).execute()

        lic = maybe_data(
            client.from_("licenses").select("id").eq("user_id", user_id).maybe_single().execute()
        )
        if lic and lic.get("id"):
            try:
                password_vault.save(str(lic["id"]), password)
            except Exception:
                pass

        if role == "contador":
            company_ids = payload.get("certificate_company_ids") or []
            _sync_certificates(
                client,
                target={"id": user_id, "created_by": actor.get("id"), "role": "contador"},
                actor=actor,
                company_ids=company_ids,
            )
        elif role == "gestor":
            _sync_gestor_companies(
                client,
                gestor_id=user_id,
                actor=actor,
                company_ids=payload.get("certificate_company_ids") or [],
            )

        code = license_code_service.generate_code(
            client,
            user_id=user_id,
            role_scope=role,
            generated_by=str(actor["id"]),
            ip=ip,
            user_agent=user_agent,
        )

        profile = _profile_out(client, _target_or_404(client, user_id))
        try:
            action_history_service.record_action(
                client,
                actor=actor,
                action_code="PERFIL_CRIADO",
                action_label=f"Criou o perfil {full_name} ({role})",
                module="perfis",
                result="sucesso",
                target_type="perfil",
                target_id=user_id,
                target_name=full_name,
                details={"role": role, "email": email, "max_contadores": max_contadores},
                ip_address=ip,
            )
        except Exception:
            pass
        return {"profile": profile, "license_code": code}
    except Exception:
        # Rollback best-effort: não deixa usuário órfão no Auth.
        try:
            client.auth.admin.delete_user(user_id)
        except Exception:
            pass
        raise


def update_profile(
    actor: dict[str, Any],
    user_id: str,
    payload: dict[str, Any],
    *,
    client: Any | None = None,
    ip: str | None = None,
) -> dict[str, Any]:
    client = client or get_supabase_admin()
    target = _target_or_404(client, user_id)
    _authorize(actor, target)
    target_name = target.get("full_name") or target.get("email") or str(user_id)
    target_role = str(target.get("role") or "")

    # estado antes (para auditoria)
    before = {
        "full_name": target.get("full_name"),
        "permissions": _parse_permissions(target.get("permissions")),
        "max_contadores": target.get("max_contadores"),
    }
    lic_before = maybe_data(client.from_("licenses").select("id,status,valid_until,max_certificados_empresas").eq("user_id", user_id).maybe_single().execute()) or {}
    before["status_licenca"] = lic_before.get("status")
    before["valid_until"] = lic_before.get("valid_until")
    before["max_certificados_empresas"] = lic_before.get("max_certificados_empresas")
    if target_role == "contador":
        before["certificate_company_ids"] = _certificate_company_ids(client, user_id)
    elif target_role == "gestor":
        before["certificate_company_ids"] = _gestor_certificate_company_ids(client, user_id)

    changes: dict[str, Any] = {}
    if "full_name" in payload:
        full_name = str(payload.get("full_name") or "").strip()
        if len(full_name) < 2:
            raise HTTPException(status_code=422, detail="Informe o nome do usuário.")
        changes["full_name"] = full_name

    if "permissions" in payload:
        if target.get("role") != "contador":
            raise HTTPException(status_code=422, detail="Permissões são exclusivas de Contadores.")
        try:
            changes["permissions"] = normalize_permissions(payload.get("permissions"))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if changes["permissions"] is None:
            changes["permissions"] = {}

    if "max_contadores" in payload:
        if actor.get("role") != "admin":
            raise HTTPException(status_code=403, detail="Somente o administrador edita o limite de perfis.")
        if target.get("role") != "gestor":
            raise HTTPException(status_code=422, detail="Limite de perfis é exclusivo de Gestores.")
        limite = int(payload.get("max_contadores") or 0)
        if limite < 0:
            raise HTTPException(status_code=422, detail="Limite de perfis inválido.")
        changes["max_contadores"] = limite

    if changes:
        client.from_("profiles").update(changes).eq("id", user_id).execute()

    certs_changed = False
    if "certificate_company_ids" in payload:
        certs_changed = True
        if target.get("role") == "contador":
            _sync_certificates(
                client,
                target=target,
                actor=actor,
                company_ids=payload.get("certificate_company_ids") or [],
            )
        elif target.get("role") == "gestor":
            if actor.get("role") != "admin":
                raise HTTPException(
                    status_code=403,
                    detail="Somente o administrador define as empresas/certificados do Gestor.",
                )
            _sync_gestor_companies(
                client,
                gestor_id=str(target["id"]),
                actor=actor,
                company_ids=payload.get("certificate_company_ids") or [],
            )
        else:
            raise HTTPException(status_code=422, detail="Perfil inválido para vínculo de certificados.")

    lic_changes: dict[str, Any] = {}
    if "status" in payload:
        status_value = str(payload.get("status") or "").strip().lower()
        if status_value not in {"ativo", "bloqueado", "expirado", "pendente"}:
            raise HTTPException(status_code=422, detail="Situação de licença inválida.")
        lic_changes["status"] = status_value
        if status_value == "ativo" and actor.get("role") in {"admin", "gestor"}:
            lic_changes["activated_by"] = actor["id"]
    if "days" in payload and payload.get("days") is not None:
        days = int(payload.get("days") or 0)
        lic_changes["valid_until"] = None if days <= 0 else (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()
    if "valid_until" in payload:
        lic_changes["valid_until"] = payload.get("valid_until")
    if "max_certificados_empresas" in payload:
        if actor.get("role") != "admin":
            raise HTTPException(status_code=403, detail="Somente o administrador define o limite de certificados.")
        value = payload.get("max_certificados_empresas")
        lic_changes["max_certificados_empresas"] = None if value in (None, "") else int(value)
    if lic_changes:
        lic = maybe_data(client.from_("licenses").select("id").eq("user_id", user_id).maybe_single().execute())
        if lic:
            lic_changes["updated_at"] = _now()
            client.from_("licenses").update(lic_changes).eq("id", lic["id"]).execute()

    # auditoria
    try:
        after = {
            "full_name": changes.get("full_name", before.get("full_name")),
            "permissions": changes.get("permissions", before.get("permissions")),
            "max_contadores": changes.get("max_contadores", before.get("max_contadores")),
            "status_licenca": lic_changes.get("status", before.get("status_licenca")),
            "valid_until": lic_changes.get("valid_until", before.get("valid_until")),
            "max_certificados_empresas": lic_changes.get("max_certificados_empresas", before.get("max_certificados_empresas")),
        }
        if certs_changed:
            after["certificate_company_ids"] = payload.get("certificate_company_ids") or []
        else:
            after["certificate_company_ids"] = before.get("certificate_company_ids")

        def _changed(key: str) -> bool:
            return str(before.get(key)) != str(after.get(key))

        # permissão concedida/revogada (contador)
        if "permissions" in payload and target_role == "contador":
            bperms = before.get("permissions") or {}
            aperms = after.get("permissions") or {}
            granted = [k for k, v in aperms.items() if v and not bperms.get(k)]
            revoked = [k for k, v in bperms.items() if v and not aperms.get(k)]
            if granted or revoked:
                label_parts = []
                if granted: label_parts.append(f"concedeu {len(granted)} permissão(ões)")
                if revoked: label_parts.append(f"revogou {len(revoked)} permissão(ões)")
                action_code = "HISTORICO_ACESSO_CONCEDIDO" if granted and not revoked else ("HISTORICO_ACESSO_REVOGADO" if revoked and not granted else "PERMISSOES_ALTERADAS")
                action_history_service.record_action(
                    client, actor=actor, action_code=action_code,
                    action_label=f"{' e '.join(label_parts).capitalize()} de {target_name}",
                    module="perfis", result="sucesso",
                    target_type="perfil", target_id=str(user_id), target_name=target_name,
                    details={"before": {"permissions": bperms}, "after": {"permissions": aperms}, "concedidas": granted, "revogadas": revoked},
                    ip_address=ip,
                )

        # limite
        if "max_contadores" in payload and _changed("max_contadores"):
            action_history_service.record_action(
                client, actor=actor, action_code="PERFIL_LIMITE_ALTERADO",
                action_label=f"Alterou o limite de contadores de {target_name} ({before.get('max_contadores')} → {after.get('max_contadores')})",
                module="perfis", result="sucesso",
                target_type="perfil", target_id=str(user_id), target_name=target_name,
                details={"before": {"max_contadores": before.get("max_contadores")}, "after": {"max_contadores": after.get("max_contadores")}},
                ip_address=ip,
            )

        # status licença
        if "status" in payload and _changed("status_licenca"):
            action_history_service.record_action(
                client, actor=actor, action_code="PERFIL_STATUS_ALTERADO",
                action_label=f"Alterou a situação de {target_name} ({before.get('status_licenca')} → {after.get('status_licenca')})",
                module="perfis", result="sucesso",
                target_type="perfil", target_id=str(user_id), target_name=target_name,
                details={"before": {"status_licenca": before.get("status_licenca")}, "after": {"status_licenca": after.get("status_licenca")}},
                ip_address=ip,
            )

        # vínculos cert/empresa
        if certs_changed and str(before.get("certificate_company_ids")) != str(after.get("certificate_company_ids")):
            before_ids = {str(x) for x in (before.get("certificate_company_ids") or [])}
            after_ids = {str(x) for x in (after.get("certificate_company_ids") or [])}
            added = sorted(after_ids - before_ids)
            removed = sorted(before_ids - after_ids)
            action_history_service.record_action(
                client, actor=actor, action_code="PERFIL_VINCULOS_ALTERADOS",
                action_label=f"Alterou vínculos de empresas/certificados de {target_name}",
                module="perfis", result="sucesso",
                target_type="perfil", target_id=str(user_id), target_name=target_name,
                details={"before": {"certificate_company_ids": before.get("certificate_company_ids")}, "after": {"certificate_company_ids": after.get("certificate_company_ids")}, "adicionados": added, "removidos": removed},
                ip_address=ip,
            )
            for cid in added:
                action_history_service.record_action(
                    client, actor=actor, action_code="CERT_VINCULADO",
                    action_label=f"Vinculou certificado/empresa ao perfil {target_name}",
                    module="certificados", result="sucesso", origin="manual",
                    target_type="perfil", target_id=str(user_id), target_name=target_name,
                    company_id=cid,
                    details={"perfil_id": str(user_id), "company_id": cid},
                    ip_address=ip,
                )
            for cid in removed:
                action_history_service.record_action(
                    client, actor=actor, action_code="CERT_DESVINCULADO",
                    action_label=f"Desvinculou certificado/empresa do perfil {target_name}",
                    module="certificados", result="sucesso", origin="manual",
                    target_type="perfil", target_id=str(user_id), target_name=target_name,
                    company_id=cid,
                    details={"perfil_id": str(user_id), "company_id": cid},
                    ip_address=ip,
                )

        # nome/outros
        other_changes = []
        if "full_name" in payload and _changed("full_name"): other_changes.append("nome")
        if "days" in payload or "valid_until" in payload:
            if _changed("valid_until"): other_changes.append("validade")
        if "max_certificados_empresas" in payload and _changed("max_certificados_empresas"): other_changes.append("limite de certificados")
        if other_changes:
            action_history_service.record_action(
                client, actor=actor, action_code="PERFIL_ATUALIZADO",
                action_label=f"Atualizou {', '.join(other_changes)} de {target_name}",
                module="perfis", result="sucesso",
                target_type="perfil", target_id=str(user_id), target_name=target_name,
                details={"before": {k: before.get(k) for k in ["full_name","valid_until","max_certificados_empresas"]},
                          "after": {k: after.get(k) for k in ["full_name","valid_until","max_certificados_empresas"]}},
                ip_address=ip,
            )
    except Exception:
        pass

    return _profile_out(client, _target_or_404(client, user_id))


def delete_profile(
    actor: dict[str, Any],
    user_id: str,
    *,
    client: Any | None = None,
    ip: str | None = None,
) -> None:
    client = client or get_supabase_admin()
    target = _target_or_404(client, user_id)
    _authorize(actor, target)
    if str(user_id) == str(actor.get("id")):
        raise HTTPException(status_code=400, detail="Você não pode apagar o próprio usuário.")
    target_name = target.get("full_name") or target.get("email") or str(user_id)
    target_role = str(target.get("role") or "")
    admin_id = str(actor.get("id") or "") if actor.get("role") == "admin" else ""
    if not admin_id:
        admin = maybe_data(
            client.from_("profiles")
            .select("id")
            .eq("role", "admin")
            .limit(1)
            .maybe_single()
            .execute()
        )
        admin_id = str((admin or {}).get("id") or "")
    if admin_id:
        # O certificado e o ambiente fiscal sobrevivem à exclusão do perfil.
        certificate_vault.transfer_ownership(client, str(user_id), admin_id)
    try:
        client.auth.admin.delete_user(user_id)
    except Exception as exc:  # noqa: BLE001
        try:
            action_history_service.record_action(
                client,
                actor=actor,
                action_code="PERFIL_EXCLUIDO",
                action_label=f"Tentou excluir o perfil {target_name} ({target_role})",
                module="perfis",
                result="falha",
                result_reason="Não foi possível apagar o usuário.",
                target_type="perfil",
                target_id=str(user_id),
                target_name=target_name,
                ip_address=ip,
            )
        except Exception:
            pass
        raise HTTPException(status_code=400, detail="Não foi possível apagar o usuário.") from exc
    try:
        action_history_service.record_action(
            client,
            actor=actor,
            action_code="PERFIL_EXCLUIDO",
            action_label=f"Excluiu o perfil {target_name} ({target_role})",
            module="perfis",
            result="sucesso",
            target_type="perfil",
            target_id=str(user_id),
            target_name=target_name,
            details={"role": target_role, "email": target.get("email")},
            ip_address=ip,
        )
    except Exception:
        pass


def reset_password(
    actor: dict[str, Any],
    user_id: str,
    password: str,
    *,
    client: Any | None = None,
    ip: str | None = None,
) -> None:
    client = client or get_supabase_admin()
    target = _target_or_404(client, user_id)
    _authorize(actor, target)
    if len(password or "") < 6:
        raise HTTPException(status_code=422, detail="A senha deve ter pelo menos 6 caracteres.")
    target_name = target.get("full_name") or target.get("email") or str(user_id)
    try:
        client.auth.admin.update_user_by_id(user_id, {"password": password})
    except Exception as exc:  # noqa: BLE001
        try:
            action_history_service.record_action(
                client, actor=actor, action_code="SENHA_REDEFINIDA",
                action_label=f"Tentou redefinir a senha de {target_name}",
                module="perfis", result="falha", result_reason="Não foi possível redefinir a senha.",
                target_type="perfil", target_id=str(user_id), target_name=target_name,
            )
        except Exception:
            pass
        raise HTTPException(status_code=400, detail="Não foi possível redefinir a senha.") from exc
    lic = maybe_data(
        client.from_("licenses").select("id").eq("user_id", user_id).maybe_single().execute()
    )
    if lic and lic.get("id"):
        try:
            password_vault.save(str(lic["id"]), password)
        except Exception:
            pass
    try:
        action_history_service.record_action(
            client, actor=actor, action_code="SENHA_REDEFINIDA",
            action_label=f"Redefiniu a senha de {target_name}",
            module="perfis", result="sucesso",
            target_type="perfil", target_id=str(user_id), target_name=target_name,
        )
    except Exception:
        pass

def generate_new_code(
    actor: dict[str, Any],
    user_id: str,
    *,
    client: Any | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> str:
    client = client or get_supabase_admin()
    target = _target_or_404(client, user_id)
    _authorize(actor, target)
    role = str(target.get("role") or "")
    if role not in {"gestor", "contador"}:
        raise HTTPException(status_code=422, detail="Este perfil não usa código de licença.")
    if actor.get("role") == "gestor" and role != "contador":
        raise HTTPException(status_code=403, detail="O Gestor só gera códigos para Contadores.")
    code = license_code_service.generate_code(
        client,
        user_id=str(user_id),
        role_scope=role,
        generated_by=str(actor["id"]),
        ip=ip,
        user_agent=user_agent,
    )
    try:
        target_name = target.get("full_name") or target.get("email") or str(user_id)
        action_history_service.record_action(
            client,
            actor=actor,
            action_code="CODIGO_LICENCA_GERADO",
            action_label=f"Gerou novo código de acesso para {target_name}",
            module="perfis",
            result="sucesso",
            target_type="perfil",
            target_id=str(user_id),
            target_name=target_name,
            ip_address=ip,
        )
    except Exception:
        pass
    return code



def list_machines(
    actor: dict[str, Any],
    user_id: str,
    *,
    client: Any | None = None,
) -> list[dict[str, Any]]:
    client = client or get_supabase_admin()
    target = _target_or_404(client, user_id)
    _authorize(actor, target)
    return device_service.user_machines(client, user_id)


def revoke_machine(
    actor: dict[str, Any],
    user_id: str,
    machine_id: str,
    *,
    client: Any | None = None,
) -> None:
    client = client or get_supabase_admin()
    target = _target_or_404(client, user_id)
    _authorize(actor, target)
    machine = maybe_data(
        client.from_("user_machines")
        .select("id, user_id")
        .eq("id", machine_id)
        .maybe_single()
        .execute()
    )
    if not machine or str(machine.get("user_id")) != str(user_id):
        raise HTTPException(status_code=404, detail="Máquina não encontrada.")
    device_service.revoke_machine(client, machine_id, str(actor["id"]))
    # Revogar o dispositivo também invalida a passkey associada.
    try:
        client.from_("webauthn_credentials").delete().eq("machine_id", machine_id).execute()
    except Exception:
        pass
    try:
        client.from_("license_audit_events").insert({
            "event_type": "machine_unbound",
            "user_id": user_id,
            "actor_id": actor["id"],
            "machine_id": machine_id,
        }).execute()
    except Exception:
        pass


def available_certificates(actor: dict[str, Any], *, client: Any | None = None) -> list[dict[str, Any]]:
    if actor.get("role") not in {"admin", "gestor"}:
        raise HTTPException(status_code=403, detail="Acesso restrito a administradores e gestores.")
    client = client or get_supabase_admin()

    query = client.from_("company_certificates").select(
        "company_id, cnpj, razao_social, valido_ate, fingerprint_sha256"
    )
    allowed = allowed_company_ids(actor, client)
    if allowed is not None:
        if not allowed:
            return []
        query = query.in_("company_id", allowed)
    rows = query.execute().data or []
    if not rows:
        return []

    company_ids = [str(r["company_id"]) for r in rows if r.get("company_id")]
    empresas = (
        client.from_("companies")
        .select("id, nome_exibicao, razao_social")
        .in_("id", company_ids)
        .execute()
        .data
        or []
    )
    nomes = {str(e["id"]): (e.get("nome_exibicao") or e.get("razao_social") or "") for e in empresas}
    return [
        {
            "company_id": str(r["company_id"]),
            "cnpj": str(r.get("cnpj") or ""),
            "razao_social": str(r.get("razao_social") or ""),
            "nome_exibicao": nomes.get(str(r["company_id"]), "") or str(r.get("razao_social") or ""),
            "valido_ate": r.get("valido_ate"),
            "fingerprint_sha256": r.get("fingerprint_sha256"),
        }
        for r in rows
    ]
