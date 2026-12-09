"""Etiquetas por empresa para organizar documentos fiscais (metadados)."""

from __future__ import annotations

import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from postgrest.exceptions import APIError

from app.config import settings
from app.security import get_current_user
from app.services.access import allowed_company_ids
from app.services.supabase_client import get_supabase_admin, maybe_data

router = APIRouter(prefix="/tags", tags=["tags"])

HEX_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")
STATUS_VALIDOS = {"ativa", "inativa"}


def _guard() -> None:
    if settings.mock_mode:
        raise HTTPException(status_code=501, detail="Configure o Supabase para usar este endpoint.")


def _acesso_empresa(company_id: str, user: dict, client) -> None:
    ids = allowed_company_ids(user, client)
    if ids is not None and company_id not in ids:
        raise HTTPException(status_code=403, detail="Sem acesso a esta empresa.")


def _exige_gestao(user: dict) -> None:
    """Criar/editar/inativar/excluir: permitido para perfis com acesso ? empresa (admin/gestor/contador)."""
    role = str(user.get("role") or "").strip().lower()
    if role not in {"admin", "gestor", "contador"}:
        raise HTTPException(status_code=403, detail="A??o n?o permitida para este perfil.")


def _normalizar_nome(nome: object) -> str:
    texto = " ".join(str(nome or "").strip().split())
    if not texto:
        raise HTTPException(status_code=422, detail="Informe o nome da etiqueta.")
    if len(texto) > 30:
        raise HTTPException(status_code=422, detail="O nome da etiqueta deve ter até 30 caracteres.")
    return texto


def _normalizar_cor(cor: object) -> str | None:
    if cor is None or str(cor).strip() == "":
        return None
    valor = str(cor).strip().upper()
    if not HEX_COLOR.match(valor):
        raise HTTPException(status_code=422, detail="Cor inválida. Use formato #RRGGBB.")
    return valor


def _normalizar_status(status: object) -> str:
    valor = str(status or "ativa").strip().lower()
    if valor not in STATUS_VALIDOS:
        raise HTTPException(status_code=422, detail="Status inválido. Use ativa ou inativa.")
    return valor


def _payload_nome_cor(payload: dict, *, parcial: bool) -> dict:
    dados: dict[str, object] = {}
    if not parcial or "name" in payload:
        nome = _normalizar_nome(payload.get("name"))
        dados["name"] = nome
        dados["name_normalized"] = nome.lower()
    if "color" in payload:
        dados["color"] = _normalizar_cor(payload.get("color"))
    if "status" in payload:
        dados["status"] = _normalizar_status(payload.get("status"))
    if not dados:
        raise HTTPException(status_code=422, detail="Informe ao menos um campo para atualizar.")
    dados["updated_at"] = datetime.now(timezone.utc).isoformat()
    return dados


def _contagens_uso(client, company_id: str, tag_ids: list[str]) -> dict[str, int]:
    """Contagem derivada: usa a coluna mantida por trigger, com fallback para mocks."""
    linhas = (
        client.from_("document_tags")
        .select("tag_id")
        .eq("company_id", company_id)
        .execute()
        .data
        or []
    )
    contagens: dict[str, int] = {}
    for linha in linhas:
        tag_id = str(linha.get("tag_id") or "")
        if tag_id in tag_ids:
            contagens[tag_id] = contagens.get(tag_id, 0) + 1
    return contagens


def _serializar(row: dict, contagens: dict[str, int]) -> dict:
    tag_id = str(row.get("id") or "")
    return {
        "id": tag_id,
        "company_id": row.get("company_id"),
        "name": str(row.get("name") or ""),
        "name_normalized": str(row.get("name_normalized") or ""),
        "color": row.get("color"),
        "status": str(row.get("status") or "ativa"),
        "usage_count": int(row.get("usage_count") if row.get("usage_count") is not None else contagens.get(tag_id, 0)),
        "created_by": row.get("created_by"),
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
    }


@router.get("")
def listar_tags(
    company_id: str = Query(..., min_length=1),
    search: str = Query(default=""),
    status: str = Query(default=""),
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    client = get_supabase_admin()
    _acesso_empresa(company_id, user, client)
    resp = (
        client.from_("tags")
        .select("id, company_id, name, name_normalized, color, status, usage_count, created_by, created_at, updated_at")
        .eq("company_id", company_id)
        .order("name_normalized")
        .execute()
    )
    linhas = resp.data or []
    ids = [str(row.get("id")) for row in linhas]
    contagens = _contagens_uso(client, company_id, ids)
    itens = [_serializar(row, contagens) for row in linhas]

    status_filtro = status.strip().lower() if isinstance(status, str) else ""
    if status_filtro and status_filtro != "todas":
        itens = [item for item in itens if item["status"] == status_filtro]
    termo = search.strip().casefold() if isinstance(search, str) else ""
    if termo:
        itens = [item for item in itens if termo in item["name_normalized"].casefold()]
    return {"items": itens}


@router.get("/events")
def listar_eventos(
    company_id: str = Query(..., min_length=1),
    limit: int = Query(default=50, ge=1, le=200),
    user: dict = Depends(get_current_user),
) -> dict:
    """Trilha de aplicação/remoção para o Histórico de Ações."""
    _guard()
    client = get_supabase_admin()
    _acesso_empresa(company_id, user, client)
    resp = (
        client.from_("document_tag_events")
        .select("id, document_type, document_key, tag_name, action, actor_user_id, created_at")
        .eq("company_id", company_id)
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
    )
    return {"items": resp.data or []}


@router.post("", status_code=201)
def criar_tag(payload: dict, user: dict = Depends(get_current_user)) -> dict:
    _guard()
    _exige_gestao(user)
    client = get_supabase_admin()
    company_id = str(payload.get("company_id", "")).strip()
    if not company_id:
        raise HTTPException(status_code=422, detail="Empresa não informada.")
    _acesso_empresa(company_id, user, client)

    dados = _payload_nome_cor(payload, parcial=False)
    dados["company_id"] = company_id
    dados["created_by"] = user.get("id")

    try:
        resp = client.from_("tags").insert(dados).execute()
    except APIError as exc:
        if getattr(exc, "code", None) == "23505":
            raise HTTPException(status_code=409, detail="Já existe uma etiqueta com esse nome nesta empresa.") from exc
        raise
    if not resp.data:
        raise HTTPException(status_code=400, detail="Não foi possível criar a etiqueta.")
    return _serializar(resp.data[0], {})


@router.patch("/{tag_id}")
def atualizar_tag(tag_id: str, payload: dict, user: dict = Depends(get_current_user)) -> dict:
    _guard()
    _exige_gestao(user)
    client = get_supabase_admin()
    atual = maybe_data(
        client.from_("tags").select("id, company_id, name, color, status").eq("id", tag_id).maybe_single().execute()
    )
    if not atual:
        raise HTTPException(status_code=404, detail="Etiqueta não encontrada.")
    _acesso_empresa(str(atual["company_id"]), user, client)

    dados = _payload_nome_cor(payload, parcial=True)
    try:
        resp = client.from_("tags").update(dados).eq("id", tag_id).eq("company_id", atual["company_id"]).execute()
    except APIError as exc:
        if getattr(exc, "code", None) == "23505":
            raise HTTPException(status_code=409, detail="Já existe uma etiqueta com esse nome nesta empresa.") from exc
        raise
    if not resp.data:
        raise HTTPException(status_code=404, detail="Etiqueta não encontrada.")
    return _serializar(resp.data[0], {})


@router.delete("/{tag_id}")
def excluir_tag(tag_id: str, user: dict = Depends(get_current_user)) -> dict:
    _guard()
    _exige_gestao(user)
    client = get_supabase_admin()
    atual = maybe_data(
        client.from_("tags").select("id, company_id, name").eq("id", tag_id).maybe_single().execute()
    )
    if not atual:
        raise HTTPException(status_code=404, detail="Etiqueta não encontrada.")
    _acesso_empresa(str(atual["company_id"]), user, client)

    vinculos = (
        client.from_("document_tags")
        .select("tag_id")
        .eq("company_id", atual["company_id"])
        .eq("tag_id", tag_id)
        .execute()
        .data
        or []
    )
    client.from_("tags").delete().eq("id", tag_id).eq("company_id", atual["company_id"]).execute()
    return {"message": "Etiqueta excluída.", "affected": len(vinculos)}
