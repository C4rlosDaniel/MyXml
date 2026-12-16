"""Operações sobre documentos fiscais (etiquetas/filtros) sem chamadas externas."""

from __future__ import annotations

import re
import time

from datetime import datetime, timezone
from typing import Any
import io, zipfile

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
import tempfile
from openpyxl.cell import WriteOnlyCell

from app.config import settings
from app.security import get_current_user
from app.services import danfe_service, tag_service
from app.services.action_history_service import get_client_ip, record_action
from app.services.access import allowed_company_ids
from app.services.document_index_schema import tem_colunas_filtros, tem_colunas_papeis
from app.services.document_refs import (
    TIPOS_VALIDOS,
    normalizar_chave as _normalizar_chave,
    normalizar_tipo as _normalizar_tipo,
)
from app.services.supabase_client import get_supabase_admin, maybe_data

router = APIRouter(prefix="/documents", tags=["documents"])

CHAVE_RE = re.compile(r"\d{44}")

# Situações finais permitidas nos filtros.
STATUS_FILTRO_VALIDOS = {
    "autorizada",
    "cancelada",
    "denegada",
    "substituida",
    "normal",
}

# Campos derivados que dependem da migration 0031.
CAMPOS_FILTROS_0031 = {
    "autorizada_em",
    "formas_pagamento",
    "consumidor_documento",
    "tipo_operacao",
    "natureza_operacao",
    "modalidade_frete",
    "transportador_cnpj",
    "transportador_nome",
    "citada_como",
    "competencia",
    "municipio_incidencia",
    "codigo_servico",
    "iss_retido",
    "aliquota",
    "prestador_nome",
    "tomador_nome",
    "intermediario_cnpj",
    "intermediario_nome",
}

FORMAS_PAGAMENTO_LABEL = {
    "dinheiro": "Dinheiro",
    "pix": "PIX",
    "cartao_credito": "Cartão de crédito",
    "cartao_debito": "Cartão de débito",
    "voucher": "Vale/Voucher",
    "outros": "Outros",
}

MODALIDADE_FRETE_LABEL = {
    "remetente": "Contratação pelo remetente",
    "destinatario": "Contratação pelo destinatário",
    "terceiros": "Contratação por terceiros",
    "proprio_remetente": "Próprio remetente",
    "proprio_destinatario": "Próprio destinatário",
    "sem_frete": "Sem frete",
}

CITADA_COMO_LABEL = {
    "autxml": "Autorizada a emitir XML",
    "retirada": "Local de retirada",
    "entrega": "Local de entrega",
}


def _guard() -> None:
    if settings.mock_mode:
        raise HTTPException(status_code=501, detail="Configure o Supabase para usar este endpoint.")


def _acesso_empresa(company_id: str, user: dict, client) -> None:
    ids = allowed_company_ids(user, client)
    if ids is not None and company_id not in ids:
        raise HTTPException(status_code=403, detail="Sem acesso a esta empresa.")


def _lista_param(valor: object) -> list:
    """Normaliza listas de query string, inclusive em chamadas diretas de teste."""
    if isinstance(valor, str):
        return [valor]
    if isinstance(valor, (list, tuple)):
        return list(valor)
    return []


def _normalizar_tag_mode(valor: object) -> str:
    """Legacy any/all + novo and/or (E/OU na UI)."""
    modo = str(valor if isinstance(valor, str) else "any").strip().lower()
    if modo in {"and", "all", "todos"}:
        return "all"
    if modo in {"or", "any", "qualquer"}:
        return "any"
    raise HTTPException(status_code=422, detail="Modo de etiqueta inválido.")


def _normalizar_lista_tag_ids(*listas: object) -> list[str]:
    ids: list[str] = []
    vistos: set[str] = set()
    for lista in listas:
        if not isinstance(lista, (list, tuple)):
            continue
        for valor in lista:
            for item in str(valor).split(","):
                tag_id = item.strip()
                if tag_id and tag_id not in vistos:
                    vistos.add(tag_id)
                    ids.append(tag_id)
    return ids


def _chaves_etiquetadas(client, company_id: str) -> set[tuple[str, str]]:
    linhas = (
        client.from_("document_tags")
        .select("document_type, document_key")
        .eq("company_id", company_id)
        .execute()
        .data
        or []
    )
    return {(str(r.get("document_type")), str(r.get("document_key"))) for r in linhas}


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


@router.post("/tags/selection-state")
def estado_tags_selecao(payload: dict, user: dict = Depends(get_current_user)) -> dict:
    """Contagem por etiqueta na seleção (tri-state do painel de lote)."""
    _guard()
    client = get_supabase_admin()
    company_id = str(payload.get("company_id", "")).strip()
    if not company_id:
        raise HTTPException(status_code=422, detail="Empresa não informada.")
    _acesso_empresa(company_id, user, client)
    refs = tag_service.normalizar_refs(payload.get("documentIds") or payload.get("items") or [])
    filtro = payload.get("filter") if isinstance(payload.get("filter"), dict) else None
    if not refs and filtro is not None:
        exclude_refs = tag_service.normalizar_refs(payload.get("excludeIds") or [])
        refs = tag_service.resolver_filtro(client, company_id, filtro, exclude_refs)
    if len(refs) > 5000:
        refs = refs[:5000]
    return tag_service.estado_selecao(client, company_id, refs)


@router.post("/tags/apply")
def aplicar_tags_em_lote(payload: dict, user: dict = Depends(get_current_user)):
    """Endpoint único para aplicar/remover etiquetas em lote.

    Idempotente e atômico (RPC `apply_document_tags`). Quando o pedido vem por
    filtro — "selecionar todas as N" — ou passa de 100 documentos, vira job
    assíncrono (202) e o filtro é resolvido no backend, sem enviar N ids.
    """
    _guard()
    client = get_supabase_admin()
    company_id = str(payload.get("company_id", "")).strip()
    if not company_id:
        raise HTTPException(status_code=422, detail="Empresa não informada.")
    _acesso_empresa(company_id, user, client)

    def _ids(campo: str) -> list[str]:
        valor = payload.get(campo) or []
        if not isinstance(valor, list):
            raise HTTPException(status_code=422, detail=f"{campo} deve ser uma lista.")
        return [str(v).strip() for v in valor if str(v).strip()]

    changes = payload.get("changes")
    refs = tag_service.normalizar_refs(payload.get("documentIds") or payload.get("items") or [])
    exclude_refs = tag_service.normalizar_refs(payload.get("excludeIds") or [])
    filtro = payload.get("filter") if isinstance(payload.get("filter"), dict) else None
    total = int(payload.get("total") or len(refs))

    if isinstance(changes, list) and changes:
        if filtro is not None:
            raise HTTPException(
                status_code=422,
                detail="Alterações por etiqueta exigem a lista explícita de documentos.",
            )
        if not refs:
            raise HTTPException(status_code=422, detail="Selecione ao menos uma nota.")
        preparado = tag_service.preparar_changes(client, company_id, refs, changes)
        resultado = tag_service.mutar_changes(
            client, company_id, preparado["ops"], user.get("id")
        )
        return {
            "message": preparado["message"],
            "added": resultado["added"],
            "removed": resultado["removed"],
            "affected": resultado["affected"],
            "summary": preparado["summary"],
            "undo": preparado["undo"],
            "async": False,
        }

    add = list(dict.fromkeys(_ids("tagIdsToAdd") or _ids("tag_ids_to_add")))
    remove = list(dict.fromkeys(_ids("tagIdsToRemove") or _ids("tag_ids_to_remove")))
    if not add and not remove:
        raise HTTPException(status_code=422, detail="Informe ao menos uma etiqueta para aplicar ou remover.")

    tag_service.validar_tags(client, company_id, add, exigir_ativas=True)
    tag_service.validar_tags(client, company_id, remove, exigir_ativas=False)

    if filtro is not None or len(refs) > tag_service.LIMITE_SYNC:
        job = tag_service.criar_job(
            client,
            company_id,
            user.get("id"),
            add=add,
            remove=remove,
            refs=refs,
            filtro=filtro,
            exclude_refs=exclude_refs,
            total=total,
        )
        return JSONResponse(
            status_code=202,
            content={
                "message": "Operação em lote iniciada.",
                "jobId": str(job.get("id") or ""),
                "total": total,
                "async": True,
            },
        )

    resultado = tag_service.mutar_tags(client, company_id, refs, add, remove, user.get("id"))
    return {
        "message": "Etiquetas atualizadas.",
        "added": resultado["added"],
        "removed": resultado["removed"],
        "affected": resultado["affected"],
        "async": False,
    }


def _parse_date(valor: str | None, *, fim: bool = False) -> datetime | None:
    if not valor:
        return None
    v = valor.strip()
    if not v:
        return None
    try:
        # aceita YYYY-MM-DD
        if len(v) == 10:
            dt = datetime.fromisoformat(v)
            if fim:
                dt = dt.replace(hour=23, minute=59, second=59, microsecond=999999)
            return dt.replace(tzinfo=timezone.utc)
        dt = datetime.fromisoformat(v.replace('Z', '+00:00'))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=422, detail="Data inválida. Use AAAA-MM-DD.") from exc


def _norm_text(valor: Any) -> str:
    return str(valor or "").strip()


def _norm_dt(valor: Any) -> str | None:
    if not valor:
        return None
    return str(valor)


def _match_q(item: dict, q: str) -> bool:
    if not q:
        return True
    qn = re.sub(r"\D", "", q)
    hay = " ".join([
        _norm_text(item.get("chave")),
        _norm_text(item.get("numero")),
        _norm_text(item.get("serie")),
        _norm_text(item.get("emitente_cnpj")),
        _norm_text(item.get("destinatario_cnpj")),
        _norm_text(item.get("emitente_nome")),
        _norm_text(item.get("destinatario_nome")),
    ]).lower()
    if q.lower() in hay:
        return True
    if qn and qn in re.sub(r"\D", "", hay):
        return True
    return False


def _map_nfe_emitida(row: dict) -> dict:
    return {
        "id": str(row.get("id")),
        "company_id": str(row.get("company_id")),
        "document_type": "nfe_emitida",
        "tipo_label": "NF-e emitida",
        "chave": _norm_text(row.get("chave")),
        "numero": _norm_text(row.get("numero")),
        "serie": _norm_text(row.get("serie")),
        "emitida_em": _norm_dt(row.get("emitida_em")),
        "valor": float(row.get("valor") or 0),
        "situacao": _norm_text(row.get("situacao")) or "autorizada",
        "emitente_cnpj": _norm_text(row.get("emitente_cnpj")),
        "destinatario_cnpj": _norm_text(row.get("destinatario_cnpj")),
        "emitente_nome": "",
        "destinatario_nome": "",
        "storage_path": row.get("storage_path"),
        "xml_disponivel": bool(row.get("storage_path")),
    }


def _map_nfe_recebida(row: dict) -> dict:
    return {
        "id": str(row.get("id")),
        "company_id": str(row.get("company_id")),
        "document_type": "nfe_recebida",
        "tipo_label": "NF-e recebida",
        "chave": _norm_text(row.get("chave")),
        "numero": _norm_text(row.get("numero")),
        "serie": _norm_text(row.get("serie")),
        "emitida_em": _norm_dt(row.get("emitida_em")),
        "valor": float(row.get("valor") or 0),
        "situacao": _norm_text(row.get("situacao")) or "autorizada",
        "emitente_cnpj": _norm_text(row.get("emitente_cnpj")),
        "destinatario_cnpj": _norm_text(row.get("destinatario_cnpj")),
        "emitente_nome": "",
        "destinatario_nome": "",
        "storage_path": row.get("storage_path"),
        "xml_disponivel": bool(row.get("storage_path")),
    }


def _map_nfce(row: dict) -> dict:
    return {
        "id": str(row.get("id")),
        "company_id": str(row.get("company_id")),
        "document_type": "nfce",
        "tipo_label": "NFC-e",
        "chave": _norm_text(row.get("chave")),
        "numero": _norm_text(row.get("numero")),
        "serie": _norm_text(row.get("serie")),
        "emitida_em": _norm_dt(row.get("emitida_em")),
        "valor": float(row.get("valor") or 0),
        "situacao": _norm_text(row.get("situacao")) or "autorizada",
        "emitente_cnpj": "",
        "destinatario_cnpj": "",
        "emitente_nome": "",
        "destinatario_nome": _norm_text(row.get("client_name")),
        "storage_path": row.get("storage_path"),
        "xml_disponivel": bool(row.get("storage_path")),
    }


def _map_nfse(row: dict) -> dict:
    return {
        "id": str(row.get("id")),
        "company_id": str(row.get("company_id")),
        "document_type": "nfse",
        "tipo_label": "NFS-e",
        "chave": _norm_text(row.get("chave")) or _norm_text(row.get("nsu")),
        "numero": _norm_text(row.get("numero")),
        "serie": _norm_text(row.get("serie")),
        "emitida_em": _norm_dt(row.get("emitida_em")),
        "valor": float(row.get("valor") or 0),
        "situacao": _norm_text(row.get("situacao")) or "autorizada",
        "emitente_cnpj": _norm_text(row.get("prestador_cnpj")),
        "destinatario_cnpj": _norm_text(row.get("tomador_cnpj")),
        "emitente_nome": "",
        "destinatario_nome": "",
        "storage_path": row.get("storage_path"),
        "xml_disponivel": bool(row.get("storage_path")),
    }


def _fetch_table(client, table: str, select: str, company_id: str, issue_from: datetime | None, issue_to: datetime | None, status: list[str] | None, date_field: str = 'emitida_em') -> list[dict]:
    q = client.from_(table).select(select).eq("company_id", company_id)
    if status:
        q = q.in_("situacao", status)
    col = date_field if date_field in {'emitida_em', 'created_at'} else 'emitida_em'
    if issue_from:
        q = q.gte(col, issue_from.isoformat())
    if issue_to:
        q = q.lte(col, issue_to.isoformat())
    q = q.order(col, desc=True).limit(2000)
    return q.execute().data or []


@router.get("")
def listar_documentos(
    company_id: str = Query(..., min_length=1),
    type: list[str] = Query(default=[]),
    tag: list[str] = Query(default=[]),
    tag_ids: list[str] = Query(default=[]),
    tag_mode: str = Query(default="any"),
    untagged: bool = Query(default=False),
    issue_from: str | None = Query(default=None),
    issue_to: str | None = Query(default=None),
    status: list[str] = Query(default=[]),
    q: str | None = Query(default=None),
    date_field: str = Query(default="emitida_em"),
    serie: str | None = Query(default=None),
    origem: str | None = Query(default=None),
    valor_min: float | None = Query(default=None),
    valor_max: float | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=15, ge=1, le=50),
    sort: str = Query(default="issue_desc"),
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    client = get_supabase_admin()
    _acesso_empresa(company_id, user, client)
    untagged = untagged is True
    # Chamadas diretas (testes) recebem objetos Query como default; normalize.
    issue_from = issue_from if isinstance(issue_from, str) else None
    issue_to = issue_to if isinstance(issue_to, str) else None
    status_bruto = _lista_param(status)
    q = q if isinstance(q, str) else None
    serie = serie if isinstance(serie, str) else None
    origem = origem if isinstance(origem, str) else None
    sort = sort if isinstance(sort, str) else 'issue_desc'
    page = page if isinstance(page, int) else 1
    page_size = page_size if isinstance(page_size, int) else 15

    tipos = [_normalizar_tipo(t) for t in _lista_param(type)] or ["nfce", "nfe_recebida", "nfe_emitida", "nfse"]
    tag_mode = _normalizar_tag_mode(tag_mode)
    ids_filtro = _normalizar_lista_tag_ids(tag, tag_ids)
    dt_from = _parse_date(issue_from, fim=False)
    dt_to = _parse_date(issue_to, fim=True)
    status_lista = _normalizar_status_lista(status_bruto)
    status_norm = status_lista or None
    q_norm = str(q or "").strip()
    date_field_norm = 'created_at' if str(date_field).strip().lower() == 'created_at' else 'emitida_em'

    tag_match: dict[tuple[str, str], set[str]] | None = None
    if ids_filtro:
        tag_rows = (
            client.from_("document_tags")
            .select("document_type, document_key, tag_id")
            .eq("company_id", company_id)
            .in_("tag_id", ids_filtro)
            .execute()
            .data or []
        )
        tag_match = {}
        for row in tag_rows:
            key = (str(row.get("document_type")), str(row.get("document_key")))
            tag_match.setdefault(key, set()).add(str(row.get("tag_id")))
        if tag_mode == "all":
            wanted = set(ids_filtro)
            tag_match = {k: v for k, v in tag_match.items() if wanted.issubset(v)}

    chaves_etiquetadas = _chaves_etiquetadas(client, company_id) if untagged else set()

    items: list[dict] = []
    if "nfe_emitida" in tipos:
        for row in _fetch_table(client, "nfe_emitidas_notes", "id, company_id, chave, numero, serie, emitida_em, valor, situacao, emitente_cnpj, destinatario_cnpj, storage_path", company_id, dt_from, dt_to, status_norm, date_field_norm):
            items.append(_map_nfe_emitida(row))
    if "nfe_recebida" in tipos:
        for row in _fetch_table(client, "nfe_notes", "id, company_id, chave, numero, serie, emitida_em, valor, situacao, emitente_cnpj, destinatario_cnpj, storage_path", company_id, dt_from, dt_to, status_norm, date_field_norm):
            items.append(_map_nfe_recebida(row))
    if "nfce" in tipos:
        for row in _fetch_table(client, "notes", "id, company_id, chave, numero, serie, emitida_em, valor, situacao, client_name, storage_path", company_id, dt_from, dt_to, status_norm, date_field_norm):
            items.append(_map_nfce(row))
    if "nfse" in tipos:
        for row in _fetch_table(client, "nfse_notes", "id, company_id, nsu, chave, numero, serie, emitida_em, valor, situacao, prestador_cnpj, tomador_cnpj, storage_path", company_id, dt_from, dt_to, status_norm, date_field_norm):
            items.append(_map_nfse(row))

    if tag_match is not None or untagged:
        items = [
            it for it in items
            if (tag_match is None or (it["document_type"], it["chave"]) in tag_match)
            and (not untagged or (it["document_type"], it["chave"]) not in chaves_etiquetadas)
        ]

    if q_norm:
        items = [it for it in items if _match_q(it, q_norm)]

    # carregar tags dos documentos da página depois de ordenar/paginar? primeiro ordenar
    reverse = sort != "issue_asc"
    items.sort(key=lambda it: (it.get("emitida_em") or ""), reverse=reverse)

    total = len(items)
    start = (page - 1) * page_size
    end = start + page_size
    page_items = items[start:end]

    # anexar tags das linhas da página
    if page_items:
        keys = [(it["document_type"], it["chave"]) for it in page_items]
        # buscar todas as tags da empresa e mapear (simples e confiável)
        tag_rows = (
            client.from_("document_tags")
            .select("document_type, document_key, tag_id, tags(id,name,color)")
            .eq("company_id", company_id)
            .execute()
            .data or []
        )
        tag_map: dict[tuple[str, str], list[dict]] = {}
        for row in tag_rows:
            key = (str(row.get("document_type")), str(row.get("document_key")))
            tag_obj = row.get("tags") or {}
            tag_map.setdefault(key, []).append({
                "id": str(tag_obj.get("id") or row.get("tag_id")),
                "name": str(tag_obj.get("name") or ""),
                "color": tag_obj.get("color"),
            })
        for it in page_items:
            it["tags"] = tag_map.get((it["document_type"], it["chave"]), [])

    return {"items": page_items, "total": total, "page": page, "page_size": page_size}




def _index_tipo_label(tipo: str) -> str:
    return {
        "nfce": "NFC-e",
        "nfe_recebida": "NF-e recebida",
        "nfe_emitida": "NF-e emitida",
        "nfse": "NFS-e",
    }.get(tipo, tipo)


def _map_index_row(row: dict) -> dict:
    tipo = _norm_text(row.get("document_type"))
    emitente_nome = _norm_text(row.get("emitente_nome")) or _norm_text(row.get("prestador_nome"))
    destinatario_nome = _norm_text(row.get("destinatario_nome")) or _norm_text(row.get("tomador_nome"))
    return {
        "id": str(row.get("source_id") or row.get("id") or ""),
        "company_id": str(row.get("company_id") or ""),
        "document_type": tipo,
        "tipo_label": _index_tipo_label(tipo),
        "chave": _norm_text(row.get("document_key")),
        "numero": _norm_text(row.get("numero")),
        "serie": _norm_text(row.get("serie")),
        "emitida_em": _norm_dt(row.get("emitida_em")),
        "valor": float(row.get("valor") or 0),
        "situacao": _norm_text(row.get("situacao")) or None,
        "emitente_cnpj": _norm_text(row.get("emitente_cnpj")),
        "destinatario_cnpj": _norm_text(row.get("destinatario_cnpj")),
        "emitente_nome": emitente_nome,
        "destinatario_nome": destinatario_nome,
        "storage_path": row.get("storage_path"),
        "xml_disponivel": bool(row.get("xml_disponivel")) if row.get("xml_disponivel") is not None else bool(row.get("storage_path")),
        "documento_nivel": _norm_text(row.get("documento_nivel")) or "completo",
        "origem": _norm_text(row.get("origem")) or None,
        "cfops": row.get("cfops") or [],
        "eventos_tipos": row.get("eventos_tipos") or [],
        "finalidade": _norm_text(row.get("finalidade")) or None,
        "imported_at": _norm_dt(row.get("imported_at")),
        "aba": _norm_text(row.get("aba")) or None,
        "papeis": row.get("papeis") or [],
    }


def _pg_array_elem(valor: str) -> str:
    escapado = str(valor).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escapado}"'


def _aplicar_array(query, campo: str, valores: list[str] | None):
    limpos = [str(v).strip() for v in (valores or []) if str(v).strip()]
    if not limpos:
        return query
    if len(limpos) == 1:
        return query.contains(campo, limpos)
    expressao = ",".join(f"{campo}.cs.{{{_pg_array_elem(v)}}}" for v in limpos)
    return query.or_(expressao)


def _aplicar_parte(query, cnpj_col: str, nome_col: str, valor: str | None):
    termo = str(valor or "").strip()
    if not termo:
        return query
    digitos = re.sub(r"\D", "", termo)
    if len(digitos) >= 11:
        return query.eq(cnpj_col, digitos)
    return query.ilike(nome_col, f"%{termo}%")


def _normalizar_status_lista(
    valores: list[str] | None, tipos: list[str] | None = None
) -> list[str]:
    permitidos = STATUS_FILTRO_VALIDOS
    if tipos:
        permitidos = {"autorizada", "cancelada"}
        if any(t in {"nfce", "nfe_recebida", "nfe_emitida"} for t in tipos):
            permitidos.add("denegada")
            if "nfe_recebida" in tipos:
                permitidos.add("pendente_xml")
        if any(t == "nfse" for t in tipos):
            permitidos.add("substituida")
        permitidos.add("normal")
    saida: list[str] = []
    for bruto in valores or []:
        valor = str(bruto or "").strip().lower()
        if not valor:
            continue
        if valor not in permitidos:
            raise HTTPException(status_code=422, detail="Situação de documento inválida.")
        if valor == "normal":
            valor = "autorizada"
        if valor not in saida:
            saida.append(valor)
    return saida


def _apply_index_filters(
    query,
    *,
    tipos: list[str],
    dt_from,
    dt_to,
    status_norm: str | None,
    q_norm: str,
    date_field_norm: str,
    serie: str | None = None,
    origem: str | None = None,
    valor_min: float | None = None,
    valor_max: float | None = None,
    q_field: str = "conteudo",
    aba: str | None = None,
    status_list: list[str] | None = None,
    numero: str | None = None,
    chave: str | None = None,
    cfop: list[str] | None = None,
    finalidade: str | None = None,
    eventos: list[str] | None = None,
    nivel: str | None = None,
    tipo_operacao: str | None = None,
    natureza: str | None = None,
    modalidade_frete: str | None = None,
    transportador: str | None = None,
    citada_como: list[str] | None = None,
    municipio: str | None = None,
    codigo_servico: list[str] | None = None,
    iss_retido: bool | None = None,
    aliquota_min: float | None = None,
    aliquota_max: float | None = None,
    consumidor_documento: str | None = None,
    forma_pagamento: str | None = None,
    emitente: str | None = None,
    destinatario: str | None = None,
    prestador: str | None = None,
    tomador: str | None = None,
    intermediario: str | None = None,
    manifestacao: str | None = None,
):
    query = query.in_("document_type", tipos)
    status_aplicar = _normalizar_status_lista(status_list, tipos)
    if status_aplicar:
        query = query.in_("situacao", status_aplicar)
    elif status_norm:
        query = query.eq("situacao", status_norm)
    if serie:
        query = query.eq("serie", serie)
    if origem:
        query = query.eq("origem", origem)
    if aba:
        query = query.eq("aba", aba)
    if valor_min is not None:
        query = query.gte("valor", valor_min)
    if valor_max is not None:
        query = query.lte("valor", valor_max)

    if numero:
        normalizado = str(numero).strip().lstrip("0") or "0"
        query = query.eq("numero", normalizado)
    if chave:
        termo = str(chave).strip()
        digitos = re.sub(r"\D", "", termo)
        if len(digitos) == 44:
            query = query.eq("document_key", digitos)
        elif digitos:
            query = query.ilike("document_key", f"%{digitos}%")
        elif termo:
            query = query.ilike("document_key", f"%{termo}%")
    query = _aplicar_array(query, "cfops", cfop)
    if finalidade:
        query = query.eq("finalidade", finalidade)
    query = _aplicar_array(query, "eventos_tipos", eventos)
    if nivel:
        query = query.eq("documento_nivel", nivel)
    if tipo_operacao:
        query = query.eq("tipo_operacao", tipo_operacao)
    if natureza:
        query = query.ilike("natureza_operacao", f"%{natureza.strip()}%")
    if modalidade_frete:
        query = query.eq("modalidade_frete", modalidade_frete)
    if transportador:
        query = _aplicar_parte(
            query, "transportador_cnpj", "transportador_nome", transportador
        )
    query = _aplicar_array(query, "citada_como", citada_como)
    if municipio:
        query = query.eq("municipio_incidencia", municipio)
    query = _aplicar_array(query, "codigo_servico", codigo_servico)
    if iss_retido is not None:
        query = query.eq("iss_retido", bool(iss_retido))
    if aliquota_min is not None:
        query = query.gte("aliquota", aliquota_min)
    if aliquota_max is not None:
        query = query.lte("aliquota", aliquota_max)
    if consumidor_documento:
        digitos = re.sub(r"\D", "", str(consumidor_documento))
        if digitos:
            query = query.eq("consumidor_documento", digitos)
    if forma_pagamento:
        query = query.contains("formas_pagamento", [forma_pagamento])
    if emitente:
        query = _aplicar_parte(query, "emitente_cnpj", "emitente_nome", emitente)
    if destinatario:
        query = _aplicar_parte(
            query, "destinatario_cnpj", "destinatario_nome", destinatario
        )
    if prestador:
        query = _aplicar_parte(query, "emitente_cnpj", "prestador_nome", prestador)
    if tomador:
        query = _aplicar_parte(query, "destinatario_cnpj", "tomador_nome", tomador)
    if intermediario:
        query = _aplicar_parte(
            query, "intermediario_cnpj", "intermediario_nome", intermediario
        )
    if manifestacao:
        query = query.eq("manifestacao_situacao", manifestacao)

    col = "created_at" if date_field_norm == "created_at" else "emitida_em"
    if date_field_norm in {"autorizada_em", "competencia"}:
        col = date_field_norm
    incluir_resumos_sem_data = (
        date_field_norm == "emitida_em"
        and "nfe_recebida" in tipos
        and (not status_aplicar or "pendente_xml" in status_aplicar)
    )
    if dt_from and incluir_resumos_sem_data:
        valor_inicio = dt_from.isoformat()
        valor_fim = dt_to.isoformat() if dt_to else "9999-12-31T23:59:59+00:00"
        query = query.or_(
            f"and(emitida_em.gte.{valor_inicio},emitida_em.lte.{valor_fim}),emitida_em.is.null"
        )
    elif dt_from:
        valor_inicio = (
            dt_from.date().isoformat()
            if date_field_norm == "competencia"
            else dt_from.isoformat()
        )
        query = query.gte(col, valor_inicio)
    if dt_to and not incluir_resumos_sem_data:
        valor_fim = (
            dt_to.date().isoformat()
            if date_field_norm == "competencia"
            else dt_to.isoformat()
        )
        query = query.lte(col, valor_fim)
    if q_norm:
        digits = re.sub(r"\D", "", q_norm)
        qf = (q_field or "conteudo").strip().lower()
        if qf == "chave" and digits:
            query = query.ilike("document_key", f"%{digits}%")
        elif qf == "numero" and digits:
            query = query.ilike("numero", f"%{digits}%")
        elif qf == "nome_cnpj":
            term = digits if digits else q_norm.lower().strip()
            # busca em CNPJs/nomes via search_text (conservador, sem coluna dedicada combinada)
            query = query.ilike("search_text", f"%{term}%")
        else:
            # conteudo (padrão): chave/numero/cnpj por dígitos; senão texto livre
            if digits and len(digits) >= 6:
                query = query.ilike("search_text", f"%{digits.lower()}%")
            else:
                term = q_norm.lower().strip()
                query = query.ilike("search_text", f"%{term}%")
    return query



def _fallback_sync_state(client, company_id: str, tipo: str) -> dict | None:
    """Fallback: usa ultima execucao real quando document_sync_state nao foi preenchido."""
    run_tables = {
        "nfe_recebida": "nfe_download_runs",
        "nfe_emitida": "nfe_emitidas_runs",
        "nfse": "nfse_download_runs",
        "nfce": "download_runs",
    }
    table = run_tables.get(tipo)
    if not table:
        return None
    try:
        rows = (
            client.from_(table)
            .select("status,finished_at,atualizado_em,started_at,mensagem")
            .eq("company_id", company_id)
            .order("finished_at", desc=True)
            .limit(5)
            .execute()
            .data or []
        )
    except Exception:
        return None
    # pega a ultima concluida/com resultado; se nao houver, a mais recente
    chosen = None
    for r in rows:
        st = str(r.get("status") or "").lower()
        if st in {"concluido", "concluida", "sucesso", "done", "completed", "ok"}:
            chosen = r
            break
    if not chosen and rows:
        chosen = rows[0]
    if not chosen:
        return None
    when = chosen.get("finished_at") or chosen.get("atualizado_em") or chosen.get("started_at")
    if not when:
        return None
    status = str(chosen.get("status") or "")
    return {
        "company_id": company_id,
        "document_type": tipo,
        "last_full_sync_at": when,
        "last_full_sync_status": status or "concluido",
        "last_full_sync_run_id": None,
        "last_full_sync_result": None,
        "updated_at": when,
    }


@router.get("/sync-state")
def estado_sincronizacao(
    company_id: str = Query(..., min_length=1),
    document_type: str = Query(..., min_length=1),
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    client = get_supabase_admin()
    _acesso_empresa(company_id, user, client)
    tipo = _normalizar_tipo(document_type)
    row = maybe_data(
        client.from_("document_sync_state")
        .select("company_id, document_type, last_full_sync_at, last_full_sync_status, last_full_sync_run_id, last_full_sync_result, updated_at")
        .eq("company_id", company_id)
        .eq("document_type", tipo)
        .maybe_single()
        .execute()
    )
    if not row or not row.get("last_full_sync_at"):
        fallback = _fallback_sync_state(client, company_id, tipo)
        if fallback:
            # preserva campos existentes se houver
            if row:
                merged = {**row, **{k: v for k, v in fallback.items() if v is not None}}
                return merged
            return fallback
    if not row:
        return {"company_id": company_id, "document_type": tipo, "last_full_sync_at": None, "last_full_sync_status": "nunca"}
    return row


def _facets_opcoes(mapa: dict[str, int], labels: dict[str, str] | None = None, limite: int = 200) -> list[dict]:
    itens = [
        {
            "value": valor,
            "label": (labels or {}).get(valor, valor),
            "count": quantidade,
        }
        for valor, quantidade in mapa.items()
        if valor
    ]
    itens.sort(key=lambda item: (-int(item["count"]), str(item["label"]).lower()))
    return itens[:limite]


def _facets_contar(mapa: dict[str, int], valor: object) -> None:
    texto = _norm_text(valor)
    if texto:
        mapa[texto] = mapa.get(texto, 0) + 1


@router.get("/sync-states")
def estados_sincronizacao(
    company_id: str = Query(..., min_length=1),
    type: list[str] = Query(default=[]),
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    client = get_supabase_admin()
    _acesso_empresa(company_id, user, client)
    tipos = [_normalizar_tipo(t) for t in _lista_param(type)] or ["nfce", "nfe_recebida", "nfe_emitida", "nfse"]
    rows = (
        client.from_("document_sync_state")
        .select("company_id, document_type, last_full_sync_at, last_full_sync_status, last_full_sync_run_id, last_full_sync_result, updated_at")
        .eq("company_id", company_id)
        .in_("document_type", tipos)
        .execute()
        .data or []
    )
    by_type = {str(r.get("document_type")): r for r in rows if r.get("document_type")}
    items = []
    for t in tipos:
        row = by_type.get(t)
        if not row or not row.get("last_full_sync_at"):
            fallback = _fallback_sync_state(client, company_id, t)
            if fallback:
                if row:
                    row = {**row, **{k: v for k, v in fallback.items() if v is not None}}
                else:
                    row = fallback
        if not row:
            items.append({"company_id": company_id, "document_type": t, "last_full_sync_at": None, "last_full_sync_status": "nunca"})
        else:
            items.append(row)
    return {"company_id": company_id, "items": items}


@router.get("/facets")
def facets_documentos(
    company_id: str = Query(..., min_length=1),
    type: list[str] = Query(default=[]),
    aba: str | None = Query(default=None),
    user: dict = Depends(get_current_user),
) -> dict:
    """Opções dinâmicas dos filtros, sempre isoladas por empresa."""
    if not settings.document_index_enabled:
        raise HTTPException(status_code=404, detail="Consulta por índice desabilitada.")
    _guard()
    client = get_supabase_admin()
    _acesso_empresa(company_id, user, client)
    tipos = [_normalizar_tipo(t) for t in _lista_param(type)] or [
        "nfce",
        "nfe_recebida",
        "nfe_emitida",
        "nfse",
    ]
    tem_filtros = tem_colunas_filtros(client)
    tem_papeis = tem_colunas_papeis(client)
    aba_norm: str | None = None
    if isinstance(aba, str) and aba.strip():
        aba_raw = aba.strip().lower()
        aba_norm = {
            "recebidas": "recebida",
            "emitidas": "emitida",
            "transportes": "transporte",
            "citadas": "citada",
        }.get(aba_raw, aba_raw)

    campos = [
        "document_type",
        "situacao",
        "cfops",
        "eventos_tipos",
        "finalidade",
        "documento_nivel",
    ]
    if tem_filtros:
        campos.extend(
            [
                "formas_pagamento",
                "tipo_operacao",
                "natureza_operacao",
                "modalidade_frete",
                "transportador_cnpj",
                "transportador_nome",
                "citada_como",
                "municipio_incidencia",
                "codigo_servico",
                "prestador_nome",
                "tomador_nome",
                "intermediario_cnpj",
                "intermediario_nome",
            ]
        )
    if tem_papeis:
        campos.append("aba")

    def _carregar(selecao: list[str]) -> list[dict]:
        linhas: list[dict] = []
        off = 0
        chunk = 1000
        while off < 50000:
            qy = (
                client.from_("document_index")
                .select(",".join(selecao))
                .eq("company_id", company_id)
                .in_("document_type", tipos)
            )
            if aba_norm and tem_papeis:
                qy = qy.eq("aba", aba_norm)
            resp = qy.range(off, off + chunk - 1).execute()
            parte = resp.data or []
            linhas.extend(parte)
            if len(parte) < chunk:
                break
            off += chunk
        return linhas

    try:
        linhas = _carregar(campos)
    except Exception:
        # Degradação segura se a sonda de colunas estiver adiantada em relação ao banco.
        tem_filtros = False
        campos = [
            "document_type",
            "situacao",
            "cfops",
            "eventos_tipos",
            "finalidade",
            "documento_nivel",
        ]
        if tem_papeis:
            campos.append("aba")
        linhas = _carregar(campos)

    status: dict[str, int] = {}
    cfops: dict[str, int] = {}
    eventos: dict[str, int] = {}
    finalidades: dict[str, int] = {}
    niveis: dict[str, int] = {}
    formas: dict[str, int] = {}
    tipos_operacao: dict[str, int] = {}
    naturezas: dict[str, int] = {}
    modalidades: dict[str, int] = {}
    citadas: dict[str, int] = {}
    municipios: dict[str, int] = {}
    servicos: dict[str, int] = {}
    transportadores: dict[str, dict] = {}

    for row in linhas:
        situacao = _norm_text(row.get("situacao")).lower()
        if situacao in STATUS_FILTRO_VALIDOS:
            status[situacao] = status.get(situacao, 0) + 1
        for cfop in row.get("cfops") or []:
            _facets_contar(cfops, cfop)
        for evento in row.get("eventos_tipos") or []:
            _facets_contar(eventos, evento)
        _facets_contar(finalidades, row.get("finalidade"))
        _facets_contar(niveis, row.get("documento_nivel"))
        _facets_contar(tipos_operacao, row.get("tipo_operacao"))
        _facets_contar(naturezas, row.get("natureza_operacao"))
        _facets_contar(modalidades, row.get("modalidade_frete"))
        _facets_contar(municipios, row.get("municipio_incidencia"))
        _facets_contar(servicos, row.get("codigo_servico"))
        for forma in row.get("formas_pagamento") or []:
            _facets_contar(formas, forma)
        for papel in row.get("citada_como") or []:
            _facets_contar(citadas, papel)
        cnpj_transportador = _norm_text(row.get("transportador_cnpj"))
        if cnpj_transportador:
            atual = transportadores.setdefault(
                cnpj_transportador,
                {
                    "value": cnpj_transportador,
                    "label": _norm_text(row.get("transportador_nome")) or cnpj_transportador,
                    "count": 0,
                },
            )
            atual["count"] += 1
            if not atual.get("label") and row.get("transportador_nome"):
                atual["label"] = _norm_text(row.get("transportador_nome"))

    transportadores_opcoes = sorted(
        transportadores.values(), key=lambda item: (-int(item["count"]), str(item["label"]).lower())
    )[:200]

    capabilities = {
        "status": True,
        "numero": True,
        "serie": True,
        "valor": True,
        "chave": True,
        "origem": True,
        "cfop": True,
        "finalidade": True,
        "eventos": True,
        "nivel": True,
        "autorizada_em": tem_filtros,
        "formas_pagamento": tem_filtros,
        "consumidor_documento": tem_filtros,
        "tipo_operacao": tem_filtros,
        "natureza_operacao": tem_filtros,
        "modalidade_frete": tem_filtros,
        "transportador": tem_filtros,
        "citada_como": tem_filtros,
        "competencia": tem_filtros,
        "municipio": tem_filtros,
        "codigo_servico": tem_filtros,
        "iss_retido": tem_filtros,
        "aliquota": tem_filtros,
        "prestador": tem_filtros,
        "tomador": tem_filtros,
        "intermediario": tem_filtros,
        "manifestacao": bool(settings.manifestacao_enabled),
    }

    return {
        "source": "document_index",
        "company_id": company_id,
        "aba": aba_norm,
        "capabilities": capabilities,
        "manifestacao_enabled": bool(settings.manifestacao_enabled),
        "statuses": _facets_opcoes(
            status,
            {
                "autorizada": "Autorizada",
                "cancelada": "Cancelada",
                "denegada": "Denegada",
                "substituida": "Substituída",
            },
        ),
        "cfops": _facets_opcoes(cfops),
        "eventos": _facets_opcoes(
            eventos,
            {
                "cancelamento": "Cancelamento",
                "cce": "Carta de correção",
                "manifestacao": "Manifestação",
            },
        ),
        "finalidades": _facets_opcoes(
            finalidades,
            {
                "normal": "Normal",
                "complementar": "Complementar",
                "ajuste": "Ajuste",
                "devolucao": "Devolução",
            },
        ),
        "niveis": _facets_opcoes(niveis, {"completo": "Completa", "resumo": "Resumo"}),
        "formas_pagamento": _facets_opcoes(formas, FORMAS_PAGAMENTO_LABEL),
        "tipos_operacao": _facets_opcoes(
            tipos_operacao, {"entrada": "Entrada", "saida": "Saída"}
        ),
        "naturezas": _facets_opcoes(naturezas),
        "modalidades_frete": _facets_opcoes(modalidades, MODALIDADE_FRETE_LABEL),
        "citadas_como": _facets_opcoes(citadas, CITADA_COMO_LABEL),
        "municipios": _facets_opcoes(municipios),
        "codigos_servico": _facets_opcoes(servicos),
        "transportadores": transportadores_opcoes,
    }


@router.get("/query")
def listar_documentos_query(
    company_id: str = Query(..., min_length=1),
    type: list[str] = Query(default=[]),
    tag: list[str] = Query(default=[]),
    tag_ids: list[str] = Query(default=[]),
    tag_mode: str = Query(default="any"),
    untagged: bool = Query(default=False),
    issue_from: str | None = Query(default=None),
    issue_to: str | None = Query(default=None),
    status: list[str] = Query(default=[]),
    q: str | None = Query(default=None),
    q_field: str = Query(default="conteudo"),
    date_field: str = Query(default="emitida_em"),
    serie: str | None = Query(default=None),
    origem: str | None = Query(default=None),
    valor_min: float | None = Query(default=None),
    valor_max: float | None = Query(default=None),
    aba: str | None = Query(default=None),
    numero: str | None = Query(default=None),
    chave: str | None = Query(default=None),
    cfop: list[str] = Query(default=[]),
    finalidade: str | None = Query(default=None),
    evento: list[str] = Query(default=[]),
    nivel: str | None = Query(default=None),
    tipo_operacao: str | None = Query(default=None),
    natureza: str | None = Query(default=None),
    modalidade_frete: str | None = Query(default=None),
    transportador: str | None = Query(default=None),
    citada_como: list[str] = Query(default=[]),
    municipio: str | None = Query(default=None),
    codigo_servico: list[str] = Query(default=[]),
    iss_retido: bool | None = Query(default=None),
    aliquota_min: float | None = Query(default=None),
    aliquota_max: float | None = Query(default=None),
    consumidor_documento: str | None = Query(default=None),
    forma_pagamento: str | None = Query(default=None),
    emitente: str | None = Query(default=None),
    destinatario: str | None = Query(default=None),
    prestador: str | None = Query(default=None),
    tomador: str | None = Query(default=None),
    intermediario: str | None = Query(default=None),
    manifestacao: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=15, ge=1, le=50),
    sort: str = Query(default="issue_desc"),
    user: dict = Depends(get_current_user),
) -> dict:
    """Fase 1.6: consulta via document_index (feature flag)."""
    if not settings.document_index_enabled:
        raise HTTPException(status_code=404, detail="Consulta por índice desabilitada.")
    _guard()
    client = get_supabase_admin()
    _acesso_empresa(company_id, user, client)
    untagged = untagged is True
    # Chamadas diretas (testes) recebem objetos Query como default; normalize.
    issue_from = issue_from if isinstance(issue_from, str) else None
    issue_to = issue_to if isinstance(issue_to, str) else None
    q = q if isinstance(q, str) else None
    serie = serie if isinstance(serie, str) else None
    origem = origem if isinstance(origem, str) else None
    sort = sort if isinstance(sort, str) else 'issue_desc'
    page = page if isinstance(page, int) else 1
    page_size = page_size if isinstance(page_size, int) else 15
    numero = numero if isinstance(numero, str) else None
    chave = chave if isinstance(chave, str) else None
    finalidade = finalidade if isinstance(finalidade, str) else None
    nivel = nivel if isinstance(nivel, str) else None
    tipo_operacao = tipo_operacao if isinstance(tipo_operacao, str) else None
    natureza = natureza if isinstance(natureza, str) else None
    modalidade_frete = modalidade_frete if isinstance(modalidade_frete, str) else None
    transportador = transportador if isinstance(transportador, str) else None
    municipio = municipio if isinstance(municipio, str) else None
    consumidor_documento = consumidor_documento if isinstance(consumidor_documento, str) else None
    forma_pagamento = forma_pagamento if isinstance(forma_pagamento, str) else None
    emitente = emitente if isinstance(emitente, str) else None
    destinatario = destinatario if isinstance(destinatario, str) else None
    prestador = prestador if isinstance(prestador, str) else None
    tomador = tomador if isinstance(tomador, str) else None
    intermediario = intermediario if isinstance(intermediario, str) else None
    manifestacao = manifestacao if isinstance(manifestacao, str) else None
    aba = aba if isinstance(aba, str) else None
    status_bruto = _lista_param(status)
    valor_min = valor_min if isinstance(valor_min, (int, float)) and not isinstance(valor_min, bool) else None
    valor_max = valor_max if isinstance(valor_max, (int, float)) and not isinstance(valor_max, bool) else None
    aliquota_min = aliquota_min if isinstance(aliquota_min, (int, float)) and not isinstance(aliquota_min, bool) else None
    aliquota_max = aliquota_max if isinstance(aliquota_max, (int, float)) and not isinstance(aliquota_max, bool) else None
    iss_retido = iss_retido if isinstance(iss_retido, bool) else None

    tipos = [_normalizar_tipo(t) for t in _lista_param(type)] or ["nfce", "nfe_recebida", "nfe_emitida", "nfse"]
    tag_mode = _normalizar_tag_mode(tag_mode)
    ids_filtro = _normalizar_lista_tag_ids(tag, tag_ids)
    dt_from = _parse_date(issue_from, fim=False)
    dt_to = _parse_date(issue_to, fim=True)
    status_lista = _normalizar_status_lista(status_bruto, tipos)
    status_norm = status_lista[0] if len(status_lista) == 1 else None
    q_norm = str(q or "").strip()
    q_field = q_field if isinstance(q_field, str) else 'conteudo'
    q_field_norm = q_field.strip().lower() or 'conteudo'
    date_field_norm = str(date_field if isinstance(date_field, str) else "emitida_em").strip().lower()
    if date_field_norm not in {"emitida_em", "created_at", "autorizada_em", "competencia"}:
        date_field_norm = "emitida_em"
    cfop_lista = [str(v).strip() for v in _lista_param(cfop) if str(v).strip()]
    evento_lista = [str(v).strip() for v in _lista_param(evento) if str(v).strip()]
    citada_lista = [str(v).strip() for v in _lista_param(citada_como) if str(v).strip()]
    servico_lista = [str(v).strip() for v in _lista_param(codigo_servico) if str(v).strip()]

    def _exige_tipo(ativo: bool, campo: str, permitidos: set[str]) -> None:
        if ativo and not any(t in permitidos for t in tipos):
            raise HTTPException(status_code=422, detail=f"Filtro indisponível para este tipo: {campo}.")

    _exige_tipo(date_field_norm == "autorizada_em", "date_field", {"nfce"})
    _exige_tipo(date_field_norm == "competencia", "date_field", {"nfse"})
    serie_ativa = bool(str(serie or "").strip())
    origem_ativa = bool(str(origem or "").strip())
    finalidade_ativa = bool(str(finalidade or "").strip())
    _exige_tipo(bool(cfop_lista), "cfop", {"nfe_recebida", "nfe_emitida"})
    _exige_tipo(finalidade_ativa, "finalidade", {"nfe_recebida", "nfe_emitida"})
    _exige_tipo(serie_ativa, "serie", {"nfce", "nfe_recebida", "nfe_emitida"})
    _exige_tipo(origem_ativa, "origem", {"nfce", "nfe_recebida", "nfe_emitida"})
    _exige_tipo(bool(str(consumidor_documento or "").strip()), "consumidor_documento", {"nfce"})
    _exige_tipo(bool(str(forma_pagamento or "").strip()), "forma_pagamento", {"nfce"})
    _exige_tipo(bool(str(emitente or "").strip()), "emitente", {"nfe_recebida", "nfe_emitida"})
    _exige_tipo(bool(str(destinatario or "").strip()), "destinatario", {"nfe_recebida", "nfe_emitida"})
    _exige_tipo(bool(str(tipo_operacao or "").strip()), "tipo_operacao", {"nfe_recebida", "nfe_emitida"})
    _exige_tipo(bool(str(natureza or "").strip()), "natureza_operacao", {"nfe_recebida", "nfe_emitida"})
    _exige_tipo(bool(evento_lista), "eventos", {"nfe_recebida", "nfe_emitida"})
    _exige_tipo(bool(str(nivel or "").strip()), "nivel", {"nfe_recebida", "nfe_emitida"})
    _exige_tipo(bool(str(modalidade_frete or "").strip()), "modalidade_frete", {"nfe_recebida", "nfe_emitida"})
    _exige_tipo(bool(str(transportador or "").strip()), "transportador", {"nfe_recebida"})
    _exige_tipo(bool(citada_lista), "citada_como", {"nfe_recebida"})
    _exige_tipo(bool(str(manifestacao or "").strip()), "manifestacao", {"nfe_recebida"})
    _exige_tipo(bool(str(prestador or "").strip()), "prestador", {"nfse"})
    _exige_tipo(bool(str(tomador or "").strip()), "tomador", {"nfse"})
    _exige_tipo(bool(str(intermediario or "").strip()), "intermediario", {"nfse"})
    _exige_tipo(bool(str(municipio or "").strip()), "municipio", {"nfse"})
    _exige_tipo(bool(servico_lista), "codigo_servico", {"nfse"})
    _exige_tipo(iss_retido is not None, "iss_retido", {"nfse"})
    _exige_tipo(aliquota_min is not None or aliquota_max is not None, "aliquota", {"nfse"})
    if manifestacao and not settings.manifestacao_enabled:
        raise HTTPException(status_code=422, detail="Filtro de manifestação indisponível.")
    tem_filtros = tem_colunas_filtros(client)
    precisa_filtros = bool(
        cfop_lista
        or finalidade
        or evento_lista
        or nivel
        or tipo_operacao
        or natureza
        or modalidade_frete
        or transportador
        or citada_lista
        or municipio
        or servico_lista
        or iss_retido is not None
        or aliquota_min is not None
        or aliquota_max is not None
        or consumidor_documento
        or forma_pagamento
        or emitente
        or destinatario
        or prestador
        or tomador
        or intermediario
        or date_field_norm in {"autorizada_em", "competencia"}
    )
    if precisa_filtros and not tem_filtros:
        raise HTTPException(
            status_code=409,
            detail="Filtros avançados indisponíveis até aplicar a migration 0031.",
        )


    # Aba: recebidas | emitidas | transporte | citadas (normaliza chaves com "s" plural).
    aba_norm: str | None = None
    if isinstance(aba, str) and aba.strip():
        aba_raw = aba.strip().lower()
        mapa = {
            "recebidas": "recebida", "emitidas": "emitida", "transportes": "transporte", "citadas": "citada",
            "recebida": "recebida", "emitida": "emitida", "transporte": "transporte", "citada": "citada",
        }
        aba_norm = mapa.get(aba_raw, aba_raw)

    # Filtro por tags (mesma lógica do endpoint legado)
    tag_match: dict[tuple[str, str], set[str]] | None = None
    if ids_filtro:
        tag_rows = (
            client.from_("document_tags")
            .select("document_type, document_key, tag_id")
            .eq("company_id", company_id)
            .in_("tag_id", ids_filtro)
            .execute()
            .data or []
        )
        tag_match = {}
        for row in tag_rows:
            key = (str(row.get("document_type")), str(row.get("document_key")))
            tag_match.setdefault(key, set()).add(str(row.get("tag_id")))
        if tag_mode == "all":
            wanted = set(ids_filtro)
            tag_match = {k: v for k, v in tag_match.items() if wanted.issubset(v)}

    chaves_etiquetadas = _chaves_etiquetadas(client, company_id) if untagged else set()

    # Se houver filtro por tags, precisamos restringir por chaves (conjunto).
    # Conservador: aplica filtro após consulta base (volume atual pequeno) mas mantendo company_id no DB.
    # Para volume maior, migrar para join/RPC.
    tem_papeis = tem_colunas_papeis(client)
    base_select = "id,company_id,document_type,source_id,document_key,numero,serie,emitida_em,imported_at,valor,situacao,emitente_cnpj,emitente_nome,destinatario_cnpj,destinatario_nome,storage_path,xml_disponivel,documento_nivel,origem,cfops,eventos_tipos,finalidade"
    tem_filtros = tem_colunas_filtros(client)
    if tem_filtros:
        base_select += ",prestador_nome,tomador_nome"
    if tem_papeis:
        base_select += ",aba,papeis"
    if aba_norm and not tem_papeis:
        # Migration 0030 ainda nao aplicada: degrada para "sem filtro de aba" em
        # vez de quebrar a consulta por coluna inexistente.
        aba_norm = None
    qy = client.from_("document_index").select(base_select, count="exact").eq("company_id", company_id)
    filtros = dict(
        tipos=tipos,
        dt_from=dt_from,
        dt_to=dt_to,
        status_norm=status_norm,
        q_norm=q_norm,
        date_field_norm=date_field_norm,
        serie=serie,
        origem=origem,
        valor_min=valor_min,
        valor_max=valor_max,
        q_field=q_field_norm,
        aba=aba_norm,
        status_list=status_lista,
        numero=numero,
        chave=chave,
        cfop=cfop_lista,
        finalidade=finalidade,
        eventos=evento_lista,
        nivel=nivel,
        tipo_operacao=tipo_operacao,
        natureza=natureza,
        modalidade_frete=modalidade_frete,
        transportador=transportador,
        citada_como=citada_lista,
        municipio=municipio,
        codigo_servico=servico_lista,
        iss_retido=iss_retido,
        aliquota_min=aliquota_min,
        aliquota_max=aliquota_max,
        consumidor_documento=consumidor_documento,
        forma_pagamento=forma_pagamento,
        emitente=emitente,
        destinatario=destinatario,
        prestador=prestador,
        tomador=tomador,
        intermediario=intermediario,
        manifestacao=manifestacao,
    )
    qy = _apply_index_filters(qy, **filtros)

    col = "created_at" if date_field_norm == "created_at" else "emitida_em"
    if date_field_norm in {"autorizada_em", "competencia"}:
        col = date_field_norm
    sort_norm = str(sort or "issue_desc").strip().lower()
    if sort_norm in ("valor", "valor_desc", "valor_descending", "valor_total"):
        col = "valor"
        desc = True
    elif sort_norm in ("valor_asc", "valorascending", "valor_total_asc"):
        col = "valor"
        desc = False
    else:
        desc = sort_norm != "issue_asc"
    qy = qy.order(col, desc=desc).order("id", desc=desc)

    # Se não há tag filter, podemos paginar no banco.
    if tag_match is None and not untagged:
        start = (page - 1) * page_size
        end = start + page_size - 1
        resp = qy.range(start, end).execute()
        rows = resp.data or []
        total = int(resp.count or 0)
        items = [_map_index_row(r) for r in rows]

        # valor_total: soma por chunks (mesmo WHERE, simples e seguro para volume atual).
        valor_total = 0.0
        # soma apenas se houver resultado
        if total > 0:
            off = 0
            chunk = 1000
            while off < total and off < 50000:
                vr = _apply_index_filters(
                    client.from_("document_index").select("valor").eq("company_id", company_id),
                    **filtros,
                ).range(off, off + chunk - 1).execute()
                part = vr.data or []
                if not part:
                    break
                for r in part:
                    try:
                        valor_total += float(r.get("valor") or 0)
                    except Exception:
                        pass
                if len(part) < chunk:
                    break
                off += chunk
    else:
        # Tag filter: busca em chunks e filtra.
        rows_all: list[dict] = []
        off = 0
        chunk = 1000
        while off < 50000:
            resp = qy.range(off, off + chunk - 1).execute()
            part = resp.data or []
            rows_all.extend(part)
            if len(part) < chunk:
                break
            off += chunk
        filtered = [
            r for r in rows_all
            if (tag_match is None or (str(r.get("document_type")), str(r.get("document_key"))) in tag_match)
            and (not untagged or (str(r.get("document_type")), str(r.get("document_key"))) not in chaves_etiquetadas)
        ]
        total = len(filtered)
        valor_total = 0.0
        for r in filtered:
            try:
                valor_total += float(r.get("valor") or 0)
            except Exception:
                pass
        start = (page - 1) * page_size
        end = start + page_size
        items = [_map_index_row(r) for r in filtered[start:end]]

    # Anexar tags da página
    if items:
        tag_rows = (
            client.from_("document_tags")
            .select("document_type, document_key, tag_id, tags(id,name,color)")
            .eq("company_id", company_id)
            .execute()
            .data or []
        )
        tag_map: dict[tuple[str, str], list[dict]] = {}
        for row in tag_rows:
            key = (str(row.get("document_type")), str(row.get("document_key")))
            tag_obj = row.get("tags") or {}
            tag_map.setdefault(key, []).append({
                "id": str(tag_obj.get("id") or row.get("tag_id")),
                "name": str(tag_obj.get("name") or ""),
                "color": tag_obj.get("color"),
            })
        for it in items:
            it["tags"] = tag_map.get((it["document_type"], it["chave"]), [])

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "valor_total": round(valor_total, 2),
        "source": "document_index",
        "aba": aba_norm,
    }

def _buscar_storage_path(client, company_id: str, document_type: str, document_key: str) -> str | None:
    if document_type == 'nfe_emitida':
        row = maybe_data(client.from_('nfe_emitidas_notes').select('storage_path').eq('company_id', company_id).eq('chave', document_key).maybe_single().execute())
    elif document_type == 'nfe_recebida':
        row = maybe_data(client.from_('nfe_notes').select('storage_path').eq('company_id', company_id).eq('chave', document_key).maybe_single().execute())
    elif document_type == 'nfce':
        row = maybe_data(client.from_('notes').select('storage_path').eq('company_id', company_id).eq('chave', document_key).maybe_single().execute())
    elif document_type == 'nfse':
        # NFS-e pode não ter chave; tenta por chave e depois por nsu
        row = maybe_data(client.from_('nfse_notes').select('storage_path').eq('company_id', company_id).eq('chave', document_key).maybe_single().execute())
        if not row and document_key.isdigit():
            row = maybe_data(client.from_('nfse_notes').select('storage_path').eq('company_id', company_id).eq('nsu', int(document_key)).maybe_single().execute())
    else:
        row = None
    return (row or {}).get('storage_path')



# ----------------------------- Exporta??o (relat?rio) -----------------------------

EXPORT_COLUNAS: dict[str, list[dict[str, str]]] = {
    "nfce": [
        {"key": "tipo", "label": "Tipo"},
        {"key": "emissao", "label": "Emiss?o"},
        {"key": "numero", "label": "N?mero"},
        {"key": "serie", "label": "S?rie"},
        {"key": "valor", "label": "Valor"},
        {"key": "chave", "label": "Chave de acesso"},
        {"key": "situacao", "label": "Situa??o"},
        {"key": "emitente_cnpj", "label": "CNPJ/CPF emitente"},
        {"key": "emitente_nome", "label": "Nome emitente"},
        {"key": "destinatario_cnpj", "label": "CNPJ/CPF destinat?rio"},
        {"key": "destinatario_nome", "label": "Nome destinat?rio"},
        {"key": "nome_partes", "label": "Nome do emitente/destinat?rio"},
        {"key": "origem", "label": "Origem"},
        {"key": "etiquetas", "label": "Etiquetas"},
    ],
    "nfe_recebida": [
        {"key": "tipo", "label": "Tipo"},
        {"key": "emissao", "label": "Emiss?o"},
        {"key": "numero", "label": "N?mero"},
        {"key": "serie", "label": "S?rie"},
        {"key": "valor", "label": "Valor"},
        {"key": "chave", "label": "Chave de acesso"},
        {"key": "situacao", "label": "Situa??o"},
        {"key": "emitente_cnpj", "label": "CNPJ/CPF emitente"},
        {"key": "emitente_nome", "label": "Nome emitente"},
        {"key": "destinatario_cnpj", "label": "CNPJ/CPF destinat?rio"},
        {"key": "destinatario_nome", "label": "Nome destinat?rio"},
        {"key": "origem", "label": "Origem"},
        {"key": "cfops", "label": "CFOPs"},
        {"key": "finalidade", "label": "Finalidade"},
        {"key": "eventos", "label": "Eventos"},
        {"key": "nivel", "label": "N?vel"},
        {"key": "etiquetas", "label": "Etiquetas"},
    ],
    "nfe_emitida": [
        {"key": "tipo", "label": "Tipo"},
        {"key": "emissao", "label": "Emiss?o"},
        {"key": "numero", "label": "N?mero"},
        {"key": "serie", "label": "S?rie"},
        {"key": "valor", "label": "Valor"},
        {"key": "chave", "label": "Chave de acesso"},
        {"key": "situacao", "label": "Situa??o"},
        {"key": "emitente_cnpj", "label": "CNPJ/CPF emitente"},
        {"key": "emitente_nome", "label": "Nome emitente"},
        {"key": "destinatario_cnpj", "label": "CNPJ/CPF destinat?rio"},
        {"key": "destinatario_nome", "label": "Nome destinat?rio"},
        {"key": "origem", "label": "Origem"},
        {"key": "cfops", "label": "CFOPs"},
        {"key": "finalidade", "label": "Finalidade"},
        {"key": "eventos", "label": "Eventos"},
        {"key": "nivel", "label": "N?vel"},
        {"key": "etiquetas", "label": "Etiquetas"},
    ],
    "nfse": [
        {"key": "tipo", "label": "Tipo"},
        {"key": "emissao", "label": "Emiss?o"},
        {"key": "numero", "label": "N?mero"},
        {"key": "serie", "label": "S?rie"},
        {"key": "valor", "label": "Valor"},
        {"key": "chave", "label": "Chave/ID"},
        {"key": "situacao", "label": "Situa??o"},
        {"key": "emitente_cnpj", "label": "CNPJ prestador"},
        {"key": "emitente_nome", "label": "Nome prestador"},
        {"key": "destinatario_cnpj", "label": "CNPJ/CPF tomador"},
        {"key": "destinatario_nome", "label": "Nome tomador"},
        {"key": "origem", "label": "Origem"},
        {"key": "etiquetas", "label": "Etiquetas"},
    ],
}
EXPORT_COLUNAS_POR_TIPO = {k: [c["key"] for c in v] for k, v in EXPORT_COLUNAS.items()}
EXPORT_LABEL_POR_TIPO = {k: {c["key"]: c["label"] for c in v} for k, v in EXPORT_COLUNAS.items()}
EXPORT_UI_TO_KEY = {
    "emissao": "emissao",
    "numero": "numero",
    "valor": "valor",
    "chave": "chave",
    "situacao": "situacao",
    "etiquetas": "etiquetas",
    "emitente": "emitente_cnpj",
    "destinatario": "destinatario_cnpj",
    "nome": "nome_partes",
    "tipo": "tipo",
    "chaveCompacta": "chave",
}
FORMULA_PREFIX = ("=", "+", "-", "@")


def _escape_excel(valor):
    if isinstance(valor, str):
        s = valor.strip()
        if s.startswith(FORMULA_PREFIX):
            return "'" + valor
    return valor


def _fmt_data_export(valor) -> str:
    dt = _norm_dt(valor)
    if not dt:
        return ""
    try:
        return datetime.fromisoformat(dt.replace("Z", "+00:00")).strftime("%d/%m/%Y")
    except Exception:
        return str(dt)[:10]


def _fmt_cnpj_export(valor: object) -> str:
    from app.services.cnpj import mascarar
    return mascarar(valor) if str(valor or "").strip() else ""


def _export_valor(item: dict, key: str) -> object:
    tipo = str(item.get("document_type") or "")
    if key == "tipo":
        return _index_tipo_label(tipo)
    if key == "emissao":
        return _fmt_data_export(item.get("emitida_em"))
    if key == "numero":
        num = _norm_text(item.get("numero"))
        serie = _norm_text(item.get("serie"))
        return f"{num} / {serie}" if serie else num
    if key == "serie":
        return _norm_text(item.get("serie"))
    if key == "valor":
        try:
            return round(float(item.get("valor") or 0), 2)
        except Exception:
            return 0.0
    if key == "chave":
        return _norm_text(item.get("document_key"))
    if key == "situacao":
        return _norm_text(item.get("situacao"))
    if key == "emitente_cnpj":
        return _fmt_cnpj_export(item.get("emitente_cnpj"))
    if key == "emitente_nome":
        return _norm_text(item.get("emitente_nome"))
    if key == "destinatario_cnpj":
        return _fmt_cnpj_export(item.get("destinatario_cnpj"))
    if key == "destinatario_nome":
        return _norm_text(item.get("destinatario_nome"))
    if key == "origem":
        return _norm_text(item.get("origem"))
    if key == "cfops":
        return ", ".join([str(v) for v in (item.get("cfops") or []) if str(v).strip()])
    if key == "eventos":
        return ", ".join([str(v) for v in (item.get("eventos_tipos") or []) if str(v).strip()])
    if key == "finalidade":
        return _norm_text(item.get("finalidade"))
    if key == "nivel":
        return _norm_text(item.get("documento_nivel"))
    if key == "etiquetas":
        return ", ".join([str(t.get("name") or "") for t in (item.get("tags") or []) if str(t.get("name") or "").strip()])
    if key == "nome_partes":
        return _norm_text(item.get("emitente_nome")) or _norm_text(item.get("destinatario_nome"))
    return ""


def _resolver_colunas(tipo: str, payload: dict) -> list[dict[str, str]]:
    catalogo = EXPORT_COLUNAS.get(tipo) or []
    por_key = {c["key"]: c for c in catalogo}
    escopo = str(payload.get("escopo_colunas") or ("todas" if not payload.get("colunas") else "selecionadas")).strip().lower()
    if escopo == "todas":
        return list(catalogo)
    cols_raw = payload.get("colunas") or []
    if not isinstance(cols_raw, list) or not cols_raw:
        raise HTTPException(status_code=422, detail="Selecione ao menos uma coluna para exportar.")
    resolvidas: list[dict[str, str]] = []
    vistas: set[str] = set()
    for raw in cols_raw:
        if not isinstance(raw, str):
            raise HTTPException(status_code=422, detail="Coluna inválida.")
        key = raw.strip()
        key = EXPORT_UI_TO_KEY.get(key, key)
        if key not in por_key:
            raise HTTPException(status_code=422, detail=f"Coluna não permitida para exportação: {raw}")
        if key in vistas:
            continue
        vistas.add(key)
        resolvidas.append(por_key[key])
    if not resolvidas:
        raise HTTPException(status_code=422, detail="Selecione ao menos uma coluna para exportar.")
    return resolvidas


def _normalizar_ids_export(valor: object, *, nome: str) -> list[str]:
    if valor is None:
        return []
    if not isinstance(valor, list):
        raise HTTPException(status_code=422, detail=f"Campo {nome} inv?lido.")
    out: list[str] = []
    seen: set[str] = set()
    for item in valor:
        if not isinstance(item, str):
            raise HTTPException(status_code=422, detail=f"Campo {nome} inv?lido.")
        v = item.strip()
        if not v or v in seen:
            continue
        seen.add(v)
        out.append(v)
    return out


def _export_base_context(*, client, company_id: str, user: dict, payload: dict) -> dict:
    tipo = _normalizar_tipo(payload.get("tipo") or (payload.get("types") or [None])[0] or payload.get("document_type"))
    tipos = [tipo]
    tag_mode = _normalizar_tag_mode(payload.get("tag_mode") or "any")
    ids_filtro = _normalizar_lista_tag_ids(payload.get("tag_ids") or payload.get("tag") or [])
    issue_from = payload.get("issue_from") if isinstance(payload.get("issue_from"), str) else None
    issue_to = payload.get("issue_to") if isinstance(payload.get("issue_to"), str) else None
    dt_from = _parse_date(issue_from, fim=False)
    dt_to = _parse_date(issue_to, fim=True)
    status_lista = _normalizar_status_lista(_lista_param(payload.get("status")), tipos)
    status_norm = status_lista[0] if len(status_lista) == 1 else None
    q_norm = str(payload.get("q") or "").strip()
    q_field_norm = str(payload.get("q_field") or "conteudo").strip().lower() or "conteudo"
    date_field_norm = str(payload.get("date_field") or "emitida_em").strip().lower()
    if date_field_norm not in {"emitida_em", "created_at", "autorizada_em", "competencia"}:
        date_field_norm = "emitida_em"
    aba = payload.get("aba") if isinstance(payload.get("aba"), str) else None
    aba_norm: str | None = None
    if aba and aba.strip():
        aba_raw = aba.strip().lower()
        aba_norm = {"recebidas": "recebida", "emitidas": "emitida", "transportes": "transporte", "citadas": "citada"}.get(aba_raw, aba_raw)

    filtros = dict(
        tipos=tipos,
        dt_from=dt_from,
        dt_to=dt_to,
        status_norm=status_norm,
        q_norm=q_norm,
        date_field_norm=date_field_norm,
        serie=payload.get("serie") if isinstance(payload.get("serie"), str) else None,
        origem=payload.get("origem") if isinstance(payload.get("origem"), str) else None,
        valor_min=payload.get("valor_min") if isinstance(payload.get("valor_min"), (int, float)) and not isinstance(payload.get("valor_min"), bool) else None,
        valor_max=payload.get("valor_max") if isinstance(payload.get("valor_max"), (int, float)) and not isinstance(payload.get("valor_max"), bool) else None,
        q_field=q_field_norm,
        aba=aba_norm,
        status_list=status_lista,
        numero=payload.get("numero") if isinstance(payload.get("numero"), str) else None,
        chave=payload.get("chave") if isinstance(payload.get("chave"), str) else None,
        cfop=[str(v).strip() for v in _lista_param(payload.get("cfop")) if str(v).strip()],
        finalidade=payload.get("finalidade") if isinstance(payload.get("finalidade"), str) else None,
        eventos=[str(v).strip() for v in _lista_param(payload.get("evento")) if str(v).strip()],
        nivel=payload.get("nivel") if isinstance(payload.get("nivel"), str) else None,
        tipo_operacao=payload.get("tipo_operacao") if isinstance(payload.get("tipo_operacao"), str) else None,
        natureza=payload.get("natureza") if isinstance(payload.get("natureza"), str) else None,
        modalidade_frete=payload.get("modalidade_frete") if isinstance(payload.get("modalidade_frete"), str) else None,
        transportador=payload.get("transportador") if isinstance(payload.get("transportador"), str) else None,
        citada_como=[str(v).strip() for v in _lista_param(payload.get("citada_como")) if str(v).strip()],
        municipio=payload.get("municipio") if isinstance(payload.get("municipio"), str) else None,
        codigo_servico=[str(v).strip() for v in _lista_param(payload.get("codigo_servico")) if str(v).strip()],
        iss_retido=payload.get("iss_retido") if isinstance(payload.get("iss_retido"), bool) else None,
        aliquota_min=payload.get("aliquota_min") if isinstance(payload.get("aliquota_min"), (int, float)) and not isinstance(payload.get("aliquota_min"), bool) else None,
        aliquota_max=payload.get("aliquota_max") if isinstance(payload.get("aliquota_max"), (int, float)) and not isinstance(payload.get("aliquota_max"), bool) else None,
        consumidor_documento=payload.get("consumidor_documento") if isinstance(payload.get("consumidor_documento"), str) else None,
        forma_pagamento=payload.get("forma_pagamento") if isinstance(payload.get("forma_pagamento"), str) else None,
        emitente=payload.get("emitente") if isinstance(payload.get("emitente"), str) else None,
        destinatario=payload.get("destinatario") if isinstance(payload.get("destinatario"), str) else None,
        prestador=payload.get("prestador") if isinstance(payload.get("prestador"), str) else None,
        tomador=payload.get("tomador") if isinstance(payload.get("tomador"), str) else None,
        intermediario=payload.get("intermediario") if isinstance(payload.get("intermediario"), str) else None,
        manifestacao=payload.get("manifestacao") if isinstance(payload.get("manifestacao"), str) else None,
    )

    tem_filtros = tem_colunas_filtros(client)
    precisa_filtros = any([
        filtros["cfop"], filtros["finalidade"], filtros["eventos"], filtros["nivel"], filtros["tipo_operacao"], filtros["natureza"],
        filtros["modalidade_frete"], filtros["transportador"], filtros["citada_como"], filtros["municipio"], filtros["codigo_servico"],
        filtros["iss_retido"] is not None, filtros["aliquota_min"] is not None, filtros["aliquota_max"] is not None,
        filtros["consumidor_documento"], filtros["forma_pagamento"], filtros["emitente"], filtros["destinatario"], filtros["prestador"],
        filtros["tomador"], filtros["intermediario"], filtros["manifestacao"], date_field_norm in {"autorizada_em", "competencia"},
    ])
    if precisa_filtros and not tem_filtros:
        raise HTTPException(status_code=409, detail="Filtros avan?ados indispon?veis at? aplicar a migration 0031.")

    tag_match: dict[tuple[str, str], set[str]] | None = None
    if ids_filtro:
        tag_rows = (
            client.from_("document_tags")
            .select("document_type, document_key, tag_id")
            .eq("company_id", company_id)
            .in_("tag_id", ids_filtro)
            .execute()
            .data or []
        )
        tag_match = {}
        for row in tag_rows:
            key = (str(row.get("document_type")), str(row.get("document_key")))
            tag_match.setdefault(key, set()).add(str(row.get("tag_id")))
        if tag_mode == "all":
            wanted = set(ids_filtro)
            tag_match = {k: v for k, v in tag_match.items() if wanted.issubset(v)}

    chaves_etiquetadas = _chaves_etiquetadas(client, company_id) if bool(payload.get("untagged")) else set()
    return {
        "tipo": tipo,
        "tipos": tipos,
        "filtros": filtros,
        "date_field_norm": date_field_norm,
        "sort": str(payload.get("sort") or "issue_desc"),
        "tag_match": tag_match,
        "untagged": bool(payload.get("untagged")),
        "chaves_etiquetadas": chaves_etiquetadas,
        "aba_norm": aba_norm,
    }


def _contar_export(client, company_id: str, ctx: dict) -> int:
    # contagem exata pela mesma query (sem pagina??o de dados)
    qy = client.from_("document_index").select("id", count="exact").eq("company_id", company_id)
    qy = _apply_index_filters(qy, **ctx["filtros"])
    resp = qy.limit(1).execute()
    return int(resp.count or 0)


def _iter_export_rows(client, company_id: str, ctx: dict):
    base_select = "id,company_id,document_type,source_id,document_key,numero,serie,emitida_em,imported_at,valor,situacao,emitente_cnpj,emitente_nome,destinatario_cnpj,destinatario_nome,storage_path,xml_disponivel,documento_nivel,origem,cfops,eventos_tipos,finalidade"
    qy = client.from_("document_index").select(base_select).eq("company_id", company_id)
    qy = _apply_index_filters(qy, **ctx["filtros"])
    col = "created_at" if ctx["date_field_norm"] == "created_at" else "emitida_em"
    if ctx["date_field_norm"] in {"autorizada_em", "competencia"}:
        col = ctx["date_field_norm"]
    sort_norm = str(ctx.get("sort") or "issue_desc").strip().lower()
    if sort_norm in ("valor", "valor_desc", "valor_descending", "valor_total"):
        col, desc = "valor", True
    elif sort_norm in ("valor_asc", "valorascending", "valor_total_asc"):
        col, desc = "valor", False
    else:
        desc = sort_norm != "issue_asc"
    qy = qy.order(col, desc=desc).order("id", desc=desc)

    off = 0
    chunk = 500
    tag_match = ctx["tag_match"]
    untagged = ctx["untagged"]
    chaves_etiquetadas = ctx["chaves_etiquetadas"]
    # Para filtro de tags/untagged (conjunto pequeno hoje) mantemos a mesma estrat?gia conservadora.
    if tag_match is not None or untagged:
        while off < 50000:
            resp = qy.range(off, off + chunk - 1).execute()
            part = resp.data or []
            for r in part:
                key = (str(r.get("document_type")), str(r.get("document_key")))
                if tag_match is not None and key not in tag_match:
                    continue
                if untagged and key in chaves_etiquetadas:
                    continue
                yield _map_index_row(r)
            if len(part) < chunk:
                break
            off += chunk
        return

    # Sem filtro por tag: pagina??o direta por range (sem carregar tudo)
    # Para saber quando parar, usamos count j? calculado externamente; aqui apenas iteramos at? acabar.
    while True:
        resp = qy.range(off, off + chunk - 1).execute()
        part = resp.data or []
        if not part:
            break
        for r in part:
            yield _map_index_row(r)
        if len(part) < chunk:
            break
        off += chunk


def _carregar_tags_para_export(client, company_id: str, rows: list[dict]) -> dict[tuple[str, str], list[dict]]:
    if not rows:
        return {}
    tipos = sorted({str(r.get("document_type") or "") for r in rows if r.get("document_type")})
    chaves = sorted({str(r.get("chave") or "") for r in rows if r.get("chave")})
    q = client.from_("document_tags").select("document_type, document_key, tag_id, tags(id,name,color)").eq("company_id", company_id)
    if tipos:
        q = q.in_("document_type", tipos)
    # limita por chaves do lote (pequeno: <=500)
    if chaves:
        q = q.in_("document_key", chaves)
    tag_rows = q.execute().data or []
    tag_map: dict[tuple[str, str], list[dict]] = {}
    for row in tag_rows:
        key = (str(row.get("document_type")), str(row.get("document_key")))
        tag_obj = row.get("tags") or {}
        tag_map.setdefault(key, []).append({"id": str(tag_obj.get("id") or row.get("tag_id")), "name": str(tag_obj.get("name") or ""), "color": tag_obj.get("color")})
    return tag_map


def _nome_arquivo_export(tipo: str, payload: dict) -> str:
    issue_from = str(payload.get("issue_from") or "").strip()[:10]
    issue_to = str(payload.get("issue_to") or "").strip()[:10]
    if issue_from and issue_to:
        periodo = f"{issue_from}_a_{issue_to}"
    elif issue_from:
        periodo = f"a_partir_de_{issue_from}"
    elif issue_to:
        periodo = f"ate_{issue_to}"
    else:
        periodo = "periodo"
    data = datetime.now().strftime("%Y%m%d")
    safe_tipo = re.sub(r"[^a-z0-9_-]+", "-", tipo.lower())
    return f"relatorio_{safe_tipo}_{periodo}_{data}.xlsx"


def _iter_export_rows_manual(client, company_id: str, tipo: str, ids_manual: set[str]):
    """Busca apenas IDs selecionados (j? validados) por lotes. Sem SEFAZ/sync."""
    chaves = [v.split(":", 1)[1] if ":" in v else v for v in ids_manual]
    base_select = "id,company_id,document_type,source_id,document_key,numero,serie,emitida_em,imported_at,valor,situacao,emitente_cnpj,emitente_nome,destinatario_cnpj,destinatario_nome,storage_path,xml_disponivel,documento_nivel,origem,cfops,eventos_tipos,finalidade"
    for i in range(0, len(chaves), 500):
        part = chaves[i:i+500]
        resp = (
            client.from_("document_index")
            .select(base_select)
            .eq("company_id", company_id)
            .eq("document_type", tipo)
            .in_("document_key", part)
            .execute()
        )
        for r in (resp.data or []):
            yield _map_index_row(r)


def _gerar_xlsx_export(*, client, company_id: str, ctx: dict, colunas: list[dict[str, str]], modo: str, ids_manual: set[str], ids_excluidos: set[str], limite: int) -> tuple[tempfile.SpooledTemporaryFile, int]:
    # write-only para reduzir mem?ria; grava em arquivo tempor?rio (spool) para streaming. Sem disco permanente.
    from openpyxl import Workbook as WorkbookWriteOnly
    wb = WorkbookWriteOnly(write_only=True)
    ws = wb.create_sheet("Documentos")
    headers = [c["label"] for c in colunas]
    ws.append(headers)

    total = 0
    total_valor = 0.0
    lote: list[dict] = []

    def flush_lote():
        nonlocal total, total_valor
        if not lote:
            return
        tag_map = _carregar_tags_para_export(client, company_id, lote)
        for item in lote:
            key = (str(item.get("document_type")), str(item.get("chave")))
            ref = f"{key[0]}:{key[1]}"
            if ids_excluidos and ref in ids_excluidos:
                continue
            item["tags"] = tag_map.get(key, [])
            row = []
            for c in colunas:
                v = _export_valor(item, c["key"])
                if c["key"] == "valor":
                    try:
                        num = float(v or 0)
                    except Exception:
                        num = 0.0
                    total_valor += num
                    cell = WriteOnlyCell(ws, value=num)
                    cell.number_format = u'R$ #,##0.00'
                    row.append(cell)
                else:
                    row.append(_escape_excel(v))
            ws.append(row)
            total += 1
            if total > limite:
                raise HTTPException(status_code=422, detail=f"Esta exporta??o tem mais de {limite} notas. O limite ? {limite}. Refine o per?odo ou os filtros.")
        lote.clear()

    source_iter = (
        _iter_export_rows_manual(client, company_id, str(ctx.get("tipo") or ""), ids_manual)
        if modo == "manual"
        else _iter_export_rows(client, company_id, ctx)
    )

    for item in source_iter:
        ref = f"{item.get('document_type')}:{item.get('chave')}"
        if modo == "manual":
            if ref not in ids_manual:
                continue
        else:
            if ref in ids_excluidos:
                continue
        lote.append(item)
        if len(lote) >= 500:
            flush_lote()

    flush_lote()
    if total == 0:
        raise HTTPException(status_code=422, detail="Nenhum documento encontrado para exportar com os filtros/sele??o informados.")

    valor_idx = next((i for i, c in enumerate(colunas) if c["key"] == "valor"), None)
    if valor_idx is not None:
        ws.append([])
        total_row = ["" for _ in colunas]
        total_row[0] = "TOTAL"
        total_row[valor_idx] = round(total_valor, 2)
        ws.append(total_row)

    tmp = tempfile.SpooledTemporaryFile(max_size=5 * 1024 * 1024)
    wb.save(tmp)
    tmp.seek(0)
    return tmp, total


_DASHBOARD_CACHE: dict[tuple, tuple[float, dict]] = {}
_DASHBOARD_CACHE_TTL = 60.0


@router.get("/dashboard-summary")
def dashboard_summary(
    company_id: str = Query(..., min_length=1),
    type: list[str] = Query(default=[]),
    user: dict = Depends(get_current_user),
) -> dict:
    "Resumo do dashboard usando apenas dados locais (document_index). Sem consulta SEFAZ."
    _guard()
    client = get_supabase_admin()
    _acesso_empresa(company_id, user, client)
    tipos = [_normalizar_tipo(t) for t in _lista_param(type)] or ["nfce", "nfe_recebida", "nfe_emitida", "nfse"]

    cache_key = (company_id, tuple(sorted(tipos)))
    agora = time.monotonic()
    cached = _DASHBOARD_CACHE.get(cache_key)
    if cached and (agora - cached[0]) < _DASHBOARD_CACHE_TTL:
        return cached[1]

    def _norm_status(s: str) -> str:
        v = (s or "").lower()
        if "cancel" in v: return "cancelada"
        if "rejeit" in v or "deneg" in v: return "rejeitada"
        if "autor" in v or "conclu" in v or "emitid" in v: return "autorizada"
        if "pend" in v or "rascun" in v or "enviad" in v or "process" in v: return "enviada"
        return v or "enviada"

    total = 0
    valor_total = 0.0
    by_type = {t: 0 for t in tipos}
    by_status: dict[str, int] = {}
    recent: list[dict] = []

    if settings.document_index_enabled:
        # 1) Recentes: uma consulta leve (só 10 linhas).
        recentes_res = (
            client.from_("document_index")
            .select("document_type,document_key,numero,serie,emitida_em,valor,situacao,emitente_nome,destinatario_nome,emitente_cnpj,destinatario_cnpj,created_at")
            .eq("company_id", company_id)
            .in_("document_type", tipos)
            .order("emitida_em", desc=True)
            .limit(10)
            .execute()
        )
        for r in (recentes_res.data or []):
            dt = str(r.get("document_type") or "")
            recent.append({
                "id": f"{dt}:{r.get('document_key')}",
                "companyId": company_id,
                "documentType": dt,
                "tipoLabel": {"nfe_recebida":"NF-e recebida","nfe_emitida":"NF-e emitida","nfce":"NFC-e","nfse":"NFS-e"}.get(dt, dt),
                "chave": r.get("document_key"),
                "numero": r.get("numero"),
                "serie": r.get("serie"),
                "emitidaEm": r.get("emitida_em"),
                "valor": r.get("valor"),
                "situacao": r.get("situacao") or "",
                "emitenteCnpj": r.get("emitente_cnpj"),
                "destinatarioCnpj": r.get("destinatario_cnpj"),
                "emitenteNome": r.get("emitente_nome") or "",
                "destinatarioNome": r.get("destinatario_nome") or "",
            })

        # 2) Contagem por tipo: 1 consulta pequena por tipo (sem payload de linhas).
        for dt in tipos:
            cres = (
                client.from_("document_index")
                .select("document_key", count="exact")
                .eq("company_id", company_id)
                .eq("document_type", dt)
                .limit(1)
                .execute()
            )
            n = int(cres.count or 0)
            by_type[dt] = n
            total += n

        # 3) Totais (valor/status): varredura leve só com colunas necessárias.
        offset = 0
        page = 1000
        while True:
            q = (
                client.from_("document_index")
                .select("document_type,situacao,valor")
                .eq("company_id", company_id)
                .in_("document_type", tipos)
                .range(offset, offset + page - 1)
            )
            res = q.execute()
            rows = res.data or []
            for r in rows:
                try:
                    valor_total += float(r.get("valor") or 0)
                except Exception:
                    pass
                st = _norm_status(str(r.get("situacao") or ""))
                by_status[st] = by_status.get(st, 0) + 1
            if len(rows) < page:
                break
            offset += page
            if offset > 20000:
                break
    else:
        for dt, table, fields, mapper in [
            ("nfe_emitida","nfe_emitidas_notes","id, company_id, chave, numero, serie, emitida_em, valor, situacao, emitente_cnpj, destinatario_cnpj, storage_path", _map_nfe_emitida),
            ("nfe_recebida","nfe_notes","id, company_id, chave, numero, serie, emitida_em, valor, situacao, emitente_cnpj, destinatario_cnpj, storage_path", _map_nfe_recebida),
            ("nfce","notes","id, company_id, chave, numero, serie, emitida_em, valor, situacao, client_name, storage_path", _map_nfce),
            ("nfse","nfse_notes","id, company_id, nsu, chave, numero, serie, emitida_em, valor, situacao, prestador_cnpj, tomador_cnpj, storage_path", _map_nfse),
        ]:
            if dt not in tipos:
                continue
            rows = _fetch_table(client, table, fields, company_id, None, None, None, 'emitida_em')
            by_type[dt] = len(rows)
            for row in rows:
                item = mapper(row)
                total += 1
                try:
                    valor_total += float(item.get('valor') or 0)
                except Exception:
                    pass
                st = _norm_status(str(item.get('situacao') or ''))
                by_status[st] = by_status.get(st, 0) + 1
                recent.append(item)
        recent.sort(key=lambda it: (it.get('emitidaEm') or ''), reverse=True)
        recent = recent[:10]

    resultado = {
        "companyId": company_id,
        "source": "local",
        "total": total,
        "valorTotal": round(valor_total, 2),
        "byType": by_type,
        "byStatus": by_status,
        "recent": recent,
    }
    _DASHBOARD_CACHE[cache_key] = (agora, resultado)
    return resultado


@router.post("/export")
def exportar_documentos(payload: dict, user: dict = Depends(get_current_user)):
    """Exporta relat?rio (XLSX) por filtros/sele??o. Sem gravar arquivo no banco/Storage."""
    if not settings.document_index_enabled:
        raise HTTPException(status_code=404, detail="Consulta por ?ndice desabilitada.")
    _guard()
    client = get_supabase_admin()
    company_id = str(payload.get("company_id", "")).strip()
    if not company_id:
        raise HTTPException(status_code=422, detail="Empresa n?o informada.")
    _acesso_empresa(company_id, user, client)

    ctx = _export_base_context(client=client, company_id=company_id, user=user, payload=payload)
    tipo = ctx["tipo"]
    colunas = _resolver_colunas(tipo, payload)
    limite = int(getattr(settings, "export_max_rows", 1000) or 1000)

    modo = str(payload.get("modo") or "manual").strip().lower()
    if modo not in {"manual", "todas"}:
        raise HTTPException(status_code=422, detail="Modo de seleção inválido.")
    ids_manual_list = _normalizar_ids_export(payload.get("ids"), nome="ids")
    ids_excluidos_list = _normalizar_ids_export(payload.get("ids_excluidos"), nome="ids_excluidos")
    ids_manual = {f"{tipo}:{v}" if ":" not in v else v for v in ids_manual_list}
    ids_excluidos = {f"{tipo}:{v}" if ":" not in v else v for v in ids_excluidos_list}

    if modo == "manual":
        if not ids_manual:
            raise HTTPException(status_code=422, detail="Selecione ao menos uma nota para exportar.")
        if len(ids_manual) > limite:
            raise HTTPException(status_code=422, detail=f"Esta exportação tem {len(ids_manual)} notas. O limite é {limite}. Refine o período ou os filtros.")
        chaves = [v.split(":", 1)[1] if ":" in v else v for v in ids_manual]
        encontrados: set[str] = set()
        for i in range(0, len(chaves), 500):
            part = chaves[i:i+500]
            resp = client.from_("document_index").select("document_type,document_key").eq("company_id", company_id).eq("document_type", tipo).in_("document_key", part).execute()
            for r in (resp.data or []):
                encontrados.add(f"{r.get('document_type')}:{r.get('document_key')}")
        faltando = ids_manual - encontrados
        if faltando:
            raise HTTPException(status_code=403, detail="Alguns documentos selecionados não pertencem a esta empresa.")

    if modo == "todas" and ctx["tag_match"] is None and not ctx["untagged"]:
        total_estimado = _contar_export(client, company_id, ctx)
        total_esperado = max(0, total_estimado - len(ids_excluidos))
        if total_esperado > limite:
            raise HTTPException(status_code=422, detail=f"Esta exportação tem {total_esperado} notas. O limite é {limite}. Refine o período ou os filtros.")

    tmp, _total = _gerar_xlsx_export(client=client, company_id=company_id, ctx=ctx, colunas=colunas, modo=modo, ids_manual=ids_manual if modo == 'manual' else set(), ids_excluidos=ids_excluidos, limite=limite)
    filename = _nome_arquivo_export(tipo, payload)
    try:
        conteudo = tmp.read()
    finally:
        try:
            tmp.close()
        except Exception:
            pass

    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
    return Response(
        content=conteudo,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers=headers,
    )






@router.post("/xml/zip")
def baixar_xml_zip(payload: dict, request: Request, user: dict = Depends(get_current_user)) -> Response:
    _guard()
    client = get_supabase_admin()
    company_id = str(payload.get("company_id", "")).strip()
    if not company_id:
        raise HTTPException(status_code=422, detail="Empresa não informada.")
    _acesso_empresa(company_id, user, client)
    itens = _normalizar_items(payload)
    if len(itens) > 250:
        raise HTTPException(status_code=422, detail="Selecione no máximo 250 documentos por ZIP.")

    buf = io.BytesIO()
    faltando = []
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for item in itens:
            tipo = item["document_type"]
            chave = item["document_key"]
            path = _buscar_storage_path(client, company_id, tipo, chave)
            if not path:
                faltando.append(chave)
                continue
            try:
                conteudo = client.storage.from_(settings.storage_bucket).download(str(path))
            except Exception:
                faltando.append(chave)
                continue
            nome = str(path).rsplit("/", 1)[-1] or f"{tipo}-{chave}.xml"
            zf.writestr(nome, conteudo)
        if faltando:
            zf.writestr("_faltando.txt", "Sem XML armazenado para:\n" + "\n".join(faltando))

    buf.seek(0)
    try:
        record_action(get_supabase_admin(), actor=user, action_code="XML_BAIXADO", action_label=f"Baixou XML em lote ({len(itens) - len(faltando)} arquivo(s))", module="documentos", result="sucesso", origin="manual", company_id=company_id, details={"resumo":{"solicitados":len(itens),"baixados":len(itens)-len(faltando),"faltando":len(faltando)}}, request=request)
    except Exception:
        pass
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="documentos-xml.zip"'},
    )


def _danfe_doc(company_id: str, document_type: str, document_key: str, user: dict) -> dict:
    _acesso_empresa(company_id, user, get_supabase_admin())
    return danfe_service.localizar_documento(company_id, document_type, document_key) or {}


def _erro_danfe(exc: danfe_service.DanfeIndisponivel) -> HTTPException:
    codigo = {
        "nao_encontrado": 404,
        "xml_ausente": 404,
        "resumo": 409,
        "nao_autorizado": 409,
        "xml_invalido": 422,
    }.get(exc.classe, 409)
    return HTTPException(status_code=codigo, detail=str(exc))


def _danfe_indisponivel(
    company_id: str,
    tipo: str,
    chave: str,
    doc: dict,
    exc: danfe_service.DanfeIndisponivel,
) -> dict:
    mensagens = {
        "resumo": (
            "XML completo ainda não disponível",
            "A SEFAZ entregou apenas o resumo desta nota. Assim que o XML completo for obtido, o DANFE será exibido aqui.",
        ),
        "xml_ausente": (
            "XML removido ou não armazenado",
            "O XML desta nota foi removido após o prazo de retenção. Restam apenas os dados básicos.",
        ),
        "xml_invalido": (
            "Não foi possível interpretar o XML desta nota",
            "O arquivo armazenado está inválido ou corrompido. Tente novamente ou baixe o XML para análise.",
        ),
    }
    titulo, mensagem = mensagens.get(exc.classe, ("DANFE indisponível", str(exc)))
    return {
        "companyId": company_id,
        "documentType": tipo,
        "documentKey": chave,
        "nivel": doc.get("documento_nivel") or "resumo",
        "disponivel": False,
        "estado": exc.classe,
        "titulo_estado": titulo,
        "mensagem_estado": mensagem,
        "numero": str(doc.get("numero") or ""),
        "serie": str(doc.get("serie") or ""),
        "emitida_em": doc.get("emitida_em"),
        "chave": chave,
        "emitente": {"nome": str(doc.get("emitente_nome") or ""), "cnpj": str(doc.get("emitente_cnpj") or "")},
        "totais": {"total": str(doc.get("valor") or "")},
        "pode_baixar_xml": exc.classe in {"xml_invalido", "modelo_desconhecido"},
    }


@router.get("/danfe/dados")
def danfe_dados(
    company_id: str = Query(..., min_length=1),
    document_type: str = Query(..., min_length=1),
    document_key: str = Query(..., min_length=1),
    user: dict = Depends(get_current_user),
) -> dict:
    """Dados do documento auxiliar lidos do XML armazenado, sem PDF persistido."""
    _guard()
    tipo = _normalizar_tipo(document_type)
    if tipo not in danfe_service.TIPOS_CO_XML:
        raise HTTPException(status_code=422, detail="Documento auxiliar indisponível para este tipo.")
    chave = _normalizar_chave(document_key)
    doc = _danfe_doc(company_id, tipo, chave, user)
    try:
        conteudo = danfe_service.carregar_xml(doc)
        autorizacao = danfe_service.validar_autorizado(conteudo)
        if tipo == "nfse":
            dados = danfe_service.dados_nfse(conteudo)
        else:
            modelo = danfe_service.modelo_xml(conteudo, chave)
            if modelo == "65":
                dados = danfe_service.dados_cupom(conteudo)
            elif modelo == "55":
                dados = danfe_service.dados_nfe(conteudo, chave)
            else:
                raise danfe_service.DanfeIndisponivel(
                    "Modelo de documento desconhecido. Baixe o XML para análise.",
                    "modelo_desconhecido",
                )
        dados["protocolo"] = dados.get("protocolo") or {
            "numero": autorizacao.get("protocolo") or "",
            "recebido_em": autorizacao.get("recebido_em") or "",
            "cstat": autorizacao.get("cstat") or "",
            "motivo": autorizacao.get("motivo") or "",
        }
        dados["disponivel"] = True
        dados["estado"] = "disponivel"
    except danfe_service.DanfeIndisponivel as exc:
        if exc.classe in {"resumo", "xml_ausente", "xml_invalido", "modelo_desconhecido"}:
            return _danfe_indisponivel(company_id, tipo, chave, doc, exc)
        raise _erro_danfe(exc) from exc
    return {
        "companyId": company_id,
        "documentType": tipo,
        "documentKey": chave,
        "nivel": doc.get("documento_nivel") or "completo",
        **dados,
    }


@router.get("/danfe/pdf")
def danfe_pdf(
    company_id: str = Query(..., min_length=1),
    document_type: str = Query(..., min_length=1),
    document_key: str = Query(..., min_length=1),
    download: bool = Query(default=False),
    request: Request = None,
    user: dict = Depends(get_current_user),
) -> Response:
    """Gera o PDF sob demanda a partir do XML autorizado. Nunca grava o PDF."""
    _guard()
    tipo = _normalizar_tipo(document_type)
    if tipo not in danfe_service.TIPOS_CO_XML:
        raise HTTPException(status_code=422, detail="Documento auxiliar indispon?vel para este tipo.")
    chave = _normalizar_chave(document_key)
    doc = _danfe_doc(company_id, tipo, chave, user)
    nome = "DANFSe" if tipo == "nfse" else "DANFE"
    try:
        conteudo = danfe_service.carregar_xml(doc)
        modelo = "nfse" if tipo == "nfse" else danfe_service.modelo_xml(conteudo, chave)
        if modelo not in {"55", "65", "nfse"}:
            raise danfe_service.DanfeIndisponivel(
                "Modelo de documento desconhecido. Baixe o XML para análise.",
                "modelo_desconhecido",
            )
        pdf = danfe_service.gerar_pdf(conteudo, modelo)
    except danfe_service.DanfeIndisponivel as exc:
        raise _erro_danfe(exc) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"N?o foi poss?vel gerar o {nome}.") from exc
    disposicao = "attachment" if download else "inline"
    try:
        record_action(get_supabase_admin(), actor=user, action_code="DANFE_BAIXADO" if download else "DANFE_VISUALIZADO", action_label=f"{'Baixou' if download else 'Visualizou'} {nome} {chave}", module="documentos", result="sucesso", origin="manual", company_id=company_id, target_type="documento", target_id=chave, target_name=chave, request=request)
    except Exception:
        pass
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'{disposicao}; filename="{nome}-{chave}.pdf"'},
    )


@router.get("/danfe/xml")
def danfe_xml(
    company_id: str = Query(..., min_length=1),
    document_type: str = Query(..., min_length=1),
    document_key: str = Query(..., min_length=1),
    request: Request = None,
    user: dict = Depends(get_current_user),
) -> Response:
    """Entrega o XML original somente após validar empresa e documento."""
    _guard()
    tipo = _normalizar_tipo(document_type)
    if tipo not in danfe_service.TIPOS_CO_XML:
        raise HTTPException(status_code=422, detail="XML indisponível para este tipo.")
    chave = _normalizar_chave(document_key)
    doc = _danfe_doc(company_id, tipo, chave, user)
    try:
        conteudo = danfe_service.carregar_xml(doc)
    except danfe_service.DanfeIndisponivel as exc:
        raise _erro_danfe(exc) from exc
    try:
        record_action(
            get_supabase_admin(),
            actor=user,
            action_code="XML_BAIXADO",
            action_label=f"Baixou XML {chave}",
            module="documentos",
            result="sucesso",
            origin="manual",
            company_id=company_id,
            target_type="documento",
            target_id=chave,
            target_name=chave,
            request=request,
        )
    except Exception:
        pass
    return Response(
        content=conteudo,
        media_type="application/xml",
        headers={"Content-Disposition": f'attachment; filename="{tipo}-{chave}.xml"'},
    )


@router.post("/danfe/zip")
def danfe_zip(payload: dict, user: dict = Depends(get_current_user)) -> Response:
    """ZIP de PDFs gerados sob demanda; limite de 50 por lote."""
    _guard()
    client = get_supabase_admin()
    company_id = str(payload.get("company_id", "")).strip()
    if not company_id:
        raise HTTPException(status_code=422, detail="Empresa não informada.")
    _acesso_empresa(company_id, user, client)
    itens = _normalizar_items(payload)
    if len(itens) > danfe_service.LIMITE_LOTE:
        raise HTTPException(
            status_code=422,
            detail=f"Selecione no máximo {danfe_service.LIMITE_LOTE} documentos por lote de DANFE.",
        )

    buf = io.BytesIO()
    faltando: list[str] = []
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for item in itens:
            tipo = item["document_type"]
            chave = item["document_key"]
            if tipo not in danfe_service.TIPOS_CO_XML:
                faltando.append(f"{tipo}:{chave} (tipo sem DANFE)")
                continue
            doc = danfe_service.localizar_documento(company_id, tipo, chave) or {}
            try:
                conteudo = danfe_service.carregar_xml(doc)
                modelo = "nfse" if tipo == "nfse" else danfe_service.modelo_xml(conteudo, chave)
                if modelo not in {"55", "65", "nfse"}:
                    raise danfe_service.DanfeIndisponivel(
                        "Modelo de documento desconhecido. Baixe o XML para análise.",
                        "modelo_desconhecido",
                    )
                nome = "DANFSe" if tipo == "nfse" else "DANFE"
                pdf = danfe_service.gerar_pdf(conteudo, modelo)
                zf.writestr(f"{nome}-{tipo}-{chave}.pdf", pdf)
            except danfe_service.DanfeIndisponivel as exc:
                faltando.append(f"{tipo}:{chave} ({exc.classe})")
        if faltando:
            zf.writestr("_nao_gerados.txt", "DANFE não gerado para:\n" + "\n".join(faltando))

    buf.seek(0)
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="danfes.zip"'},
    )
