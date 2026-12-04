"""Etiquetas por empresa para organizar documentos fiscais (metadados)."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Query
from postgrest.exceptions import APIError

from app.config import settings
from app.security import get_current_user
from app.services.access import allowed_company_ids
from app.services.supabase_client import get_supabase_admin, maybe_data

router = APIRouter(prefix="/tags", tags=["tags"])

HEX_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _guard() -> None:
    if settings.mock_mode:
        raise HTTPException(status_code=501, detail="Configure o Supabase para usar este endpoint.")


def _acesso_empresa(company_id: str, user: dict, client) -> None:
    ids = allowed_company_ids(user, client)
    if ids is not None and company_id not in ids:
        raise HTTPException(status_code=403, detail="Sem acesso a esta empresa.")


def _normalizar_nome(nome: object) -> str:
    texto = " ".join(str(nome or "").strip().split())
    if not texto:
        raise HTTPException(status_code=422, detail="Informe o nome da etiqueta.")
    if len(texto) > 60:
        raise HTTPException(status_code=422, detail="O nome da etiqueta deve ter até 60 caracteres.")
    return texto


def _normalizar_cor(cor: object) -> str | None:
    if cor is None or str(cor).strip() == "":
        return None
    valor = str(cor).strip().upper()
    if not HEX_COLOR.match(valor):
        raise HTTPException(status_code=422, detail="Cor inválida. Use formato #RRGGBB.")
    return valor


def _payload_nome_cor(payload: dict, *, parcial: bool) -> dict:
    dados: dict[str, object] = {}
    if not parcial or "name" in payload:
        nome = _normalizar_nome(payload.get("name"))
        dados["name"] = nome
        dados["name_normalized"] = nome.lower()
    if "color" in payload:
        dados["color"] = _normalizar_cor(payload.get("color"))
    if not dados:
        raise HTTPException(status_code=422, detail="Informe ao menos um campo para atualizar.")
    return dados


@router.get("")
def listar_tags(
    company_id: str = Query(..., min_length=1),
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    client = get_supabase_admin()
    _acesso_empresa(company_id, user, client)
    resp = (
        client.from_("tags")
        .select("id, company_id, name, name_normalized, color, created_at")
        .eq("company_id", company_id)
        .order("name_normalized")
        .execute()
    )
    return {"items": resp.data or []}


@router.post("", status_code=201)
def criar_tag(payload: dict, user: dict = Depends(get_current_user)) -> dict:
    _guard()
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
    return resp.data[0]


@router.patch("/{tag_id}")
def atualizar_tag(tag_id: str, payload: dict, user: dict = Depends(get_current_user)) -> dict:
    _guard()
    client = get_supabase_admin()
    atual = maybe_data(
        client.from_("tags").select("id, company_id, name, color").eq("id", tag_id).maybe_single().execute()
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
    return resp.data[0]


@router.delete("/{tag_id}")
def excluir_tag(tag_id: str, user: dict = Depends(get_current_user)) -> dict:
    _guard()
    client = get_supabase_admin()
    atual = maybe_data(
        client.from_("tags").select("id, company_id, name").eq("id", tag_id).maybe_single().execute()
    )
    if not atual:
        raise HTTPException(status_code=404, detail="Etiqueta não encontrada.")
    _acesso_empresa(str(atual["company_id"]), user, client)

    client.from_("tags").delete().eq("id", tag_id).eq("company_id", atual["company_id"]).execute()
    return {"message": "Etiqueta excluída."}
