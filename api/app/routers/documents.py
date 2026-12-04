"""Operações sobre documentos fiscais (etiquetas/filtros) sem chamadas externas."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Query

from app.config import settings
from app.security import get_current_user
from app.services.access import allowed_company_ids
from app.services.supabase_client import get_supabase_admin

router = APIRouter(prefix="/documents", tags=["documents"])

TIPOS_VALIDOS = {"nfce", "nfe_recebida", "nfe_emitida", "nfse"}
CHAVE_RE = re.compile(r"\d{44}")


def _guard() -> None:
    if settings.mock_mode:
        raise HTTPException(status_code=501, detail="Configure o Supabase para usar este endpoint.")


def _acesso_empresa(company_id: str, user: dict, client) -> None:
    ids = allowed_company_ids(user, client)
    if ids is not None and company_id not in ids:
        raise HTTPException(status_code=403, detail="Sem acesso a esta empresa.")


def _normalizar_tipo(valor: object) -> str:
    tipo = str(valor or "").strip().lower()
    if tipo not in TIPOS_VALIDOS:
        raise HTTPException(status_code=422, detail="Tipo de documento inválido.")
    return tipo


def _normalizar_chave(valor: object) -> str:
    bruto = str(valor or "").strip()
    if not bruto:
        raise HTTPException(status_code=422, detail="Chave do documento não informada.")
    # NF-e/NFC-e: normaliza para 44 dígitos quando existir.
    somente_digitos = re.sub(r"\D", "", bruto)
    if len(somente_digitos) == 44:
        return somente_digitos
    # NFS-e/outros: mantém identificador textual limpo.
    chave = re.sub(r"\s+", "", bruto)
    if len(chave) > 120:
        raise HTTPException(status_code=422, detail="Identificador do documento inválido.")
    return chave


def _normalizar_tag_ids(valor: object) -> list[str]:
    if not isinstance(valor, list) or not valor:
        raise HTTPException(status_code=422, detail="Informe ao menos uma etiqueta.")
    ids: list[str] = []
    vistos: set[str] = set()
    for item in valor:
        tag_id = str(item or "").strip()
        if not tag_id or tag_id in vistos:
            continue
        vistos.add(tag_id)
        ids.append(tag_id)
    if not ids:
        raise HTTPException(status_code=422, detail="Informe ao menos uma etiqueta.")
    return ids


def _normalizar_items(payload: dict) -> list[dict[str, str]]:
    itens_raw = payload.get("items")
    if isinstance(itens_raw, list) and itens_raw:
        itens: list[dict[str, str]] = []
        vistos: set[tuple[str, str]] = set()
        for item in itens_raw:
            if not isinstance(item, dict):
                continue
            tipo = _normalizar_tipo(item.get("document_type"))
            chave = _normalizar_chave(item.get("document_key"))
            chave_item = (tipo, chave)
            if chave_item in vistos:
                continue
            vistos.add(chave_item)
            itens.append({"document_type": tipo, "document_key": chave})
        if itens:
            return itens
    # Compat: item único
    tipo = _normalizar_tipo(payload.get("document_type"))
    chave = _normalizar_chave(payload.get("document_key"))
    return [{"document_type": tipo, "document_key": chave}]


def _validar_tags_empresa(client, company_id: str, tag_ids: list[str]) -> dict[str, str]:
    resp = (
        client.from_("tags")
        .select("id, name")
        .eq("company_id", company_id)
        .in_("id", tag_ids)
        .execute()
    )
    encontradas = {str(row["id"]): str(row.get("name") or "") for row in (resp.data or [])}
    faltando = [tag_id for tag_id in tag_ids if tag_id not in encontradas]
    if faltando:
        raise HTTPException(status_code=404, detail="Uma ou mais etiquetas não foram encontradas nesta empresa.")
    return encontradas


def _aplicar(client, company_id: str, itens: list[dict[str, str]], tag_ids: list[str], user_id: str | None, nomes: dict[str, str]) -> int:
    linhas = []
    eventos = []
    for item in itens:
        for tag_id in tag_ids:
            linhas.append({
                "company_id": company_id,
                "document_type": item["document_type"],
                "document_key": item["document_key"],
                "tag_id": tag_id,
                "created_by": user_id,
            })
            eventos.append({
                "company_id": company_id,
                "document_type": item["document_type"],
                "document_key": item["document_key"],
                "tag_id": tag_id,
                "tag_name": nomes.get(tag_id, ""),
                "action": "aplicada",
                "actor_user_id": user_id,
            })
    if not linhas:
        return 0
    client.from_("document_tags").upsert(linhas, on_conflict="company_id,document_type,document_key,tag_id").execute()
    # Auditoria: registra intenção de aplicação (idempotente no vínculo, mas útil para trilha).
    client.from_("document_tag_events").insert(eventos).execute()
    return len(linhas)


def _remover(client, company_id: str, itens: list[dict[str, str]], tag_ids: list[str], user_id: str | None, nomes: dict[str, str]) -> int:
    removidos = 0
    for item in itens:
        resp = (
            client.from_("document_tags")
            .delete()
            .eq("company_id", company_id)
            .eq("document_type", item["document_type"])
            .eq("document_key", item["document_key"])
            .in_("tag_id", tag_ids)
            .execute()
        )
        removidos += len(resp.data or [])
        eventos = [{
            "company_id": company_id,
            "document_type": item["document_type"],
            "document_key": item["document_key"],
            "tag_id": tag_id,
            "tag_name": nomes.get(tag_id, ""),
            "action": "removida",
            "actor_user_id": user_id,
        } for tag_id in tag_ids]
        client.from_("document_tag_events").insert(eventos).execute()
    return removidos


@router.post("/tags")
def aplicar_etiquetas(payload: dict, user: dict = Depends(get_current_user)) -> dict:
    _guard()
    client = get_supabase_admin()
    company_id = str(payload.get("company_id", "")).strip()
    if not company_id:
        raise HTTPException(status_code=422, detail="Empresa não informada.")
    _acesso_empresa(company_id, user, client)
    itens = _normalizar_items(payload)
    tag_ids = _normalizar_tag_ids(payload.get("tag_ids"))
    nomes = _validar_tags_empresa(client, company_id, tag_ids)
    afetados = _aplicar(client, company_id, itens, tag_ids, user.get("id"), nomes)
    return {"message": "Etiqueta aplicada.", "affected": afetados}


@router.delete("/tags")
def remover_etiquetas(payload: dict, user: dict = Depends(get_current_user)) -> dict:
    _guard()
    client = get_supabase_admin()
    company_id = str(payload.get("company_id", "")).strip()
    if not company_id:
        raise HTTPException(status_code=422, detail="Empresa não informada.")
    _acesso_empresa(company_id, user, client)
    itens = _normalizar_items(payload)
    tag_ids = _normalizar_tag_ids(payload.get("tag_ids"))
    nomes = _validar_tags_empresa(client, company_id, tag_ids)
    afetados = _remover(client, company_id, itens, tag_ids, user.get("id"), nomes)
    return {"message": "Etiqueta removida.", "affected": afetados}


@router.post("/tags/bulk")
def etiquetar_em_lote(payload: dict, user: dict = Depends(get_current_user)) -> dict:
    _guard()
    client = get_supabase_admin()
    company_id = str(payload.get("company_id", "")).strip()
    if not company_id:
        raise HTTPException(status_code=422, detail="Empresa não informada.")
    _acesso_empresa(company_id, user, client)

    action = str(payload.get("action", "apply")).strip().lower()
    if action not in {"apply", "remove"}:
        raise HTTPException(status_code=422, detail="Ação inválida.")

    itens = _normalizar_items(payload)
    if len(itens) > 500:
        raise HTTPException(status_code=422, detail="Selecione no máximo 500 documentos por operação.")
    tag_ids = _normalizar_tag_ids(payload.get("tag_ids"))
    nomes = _validar_tags_empresa(client, company_id, tag_ids)

    if action == "apply":
        afetados = _aplicar(client, company_id, itens, tag_ids, user.get("id"), nomes)
        return {"message": "Etiquetas aplicadas.", "affected": afetados}

    afetados = _remover(client, company_id, itens, tag_ids, user.get("id"), nomes)
    return {"message": "Etiquetas removidas.", "affected": afetados}


@router.get("/tags")
def listar_etiquetas_do_documento(
    company_id: str = Query(..., min_length=1),
    document_type: str = Query(..., min_length=1),
    document_key: str = Query(..., min_length=1),
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    client = get_supabase_admin()
    _acesso_empresa(company_id, user, client)
    tipo = _normalizar_tipo(document_type)
    chave = _normalizar_chave(document_key)
    resp = (
        client.from_("document_tags")
        .select("tag_id, created_at, tags(id,name,color)")
        .eq("company_id", company_id)
        .eq("document_type", tipo)
        .eq("document_key", chave)
        .execute()
    )
    itens = []
    for row in (resp.data or []):
        tag = row.get("tags") or {}
        itens.append({
            "id": str(tag.get("id") or row.get("tag_id")),
            "name": str(tag.get("name") or ""),
            "color": tag.get("color"),
        })
    return {"items": itens}
