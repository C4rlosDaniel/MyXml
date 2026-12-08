"""Operações sobre documentos fiscais (etiquetas/filtros) sem chamadas externas."""

from __future__ import annotations

import re

from datetime import datetime, timezone
from openpyxl import Workbook
from typing import Any
import io, zipfile

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse, Response

from app.config import settings
from app.security import get_current_user
from app.services import danfe_service, tag_service
from app.services.access import allowed_company_ids
from app.services.document_index_schema import tem_colunas_papeis
from app.services.document_refs import (
    TIPOS_VALIDOS,
    normalizar_chave as _normalizar_chave,
    normalizar_tipo as _normalizar_tipo,
)
from app.services.supabase_client import get_supabase_admin, maybe_data

router = APIRouter(prefix="/documents", tags=["documents"])

CHAVE_RE = re.compile(r"\d{44}")


def _guard() -> None:
    if settings.mock_mode:
        raise HTTPException(status_code=501, detail="Configure o Supabase para usar este endpoint.")


def _acesso_empresa(company_id: str, user: dict, client) -> None:
    ids = allowed_company_ids(user, client)
    if ids is not None and company_id not in ids:
        raise HTTPException(status_code=403, detail="Sem acesso a esta empresa.")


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

    add = list(dict.fromkeys(_ids("tagIdsToAdd") or _ids("tag_ids_to_add")))
    remove = list(dict.fromkeys(_ids("tagIdsToRemove") or _ids("tag_ids_to_remove")))
    if not add and not remove:
        raise HTTPException(status_code=422, detail="Informe ao menos uma etiqueta para aplicar ou remover.")

    tag_service.validar_tags(client, company_id, add, exigir_ativas=True)
    tag_service.validar_tags(client, company_id, remove, exigir_ativas=False)

    refs = tag_service.normalizar_refs(payload.get("documentIds") or payload.get("items") or [])
    exclude_refs = tag_service.normalizar_refs(payload.get("excludeIds") or [])
    filtro = payload.get("filter") if isinstance(payload.get("filter"), dict) else None
    total = int(payload.get("total") or len(refs))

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


def _fetch_table(client, table: str, select: str, company_id: str, issue_from: datetime | None, issue_to: datetime | None, status: str | None, date_field: str = 'emitida_em') -> list[dict]:
    q = client.from_(table).select(select).eq("company_id", company_id)
    if status:
        q = q.eq("situacao", status)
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
    status: str | None = Query(default=None),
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
    status = status if isinstance(status, str) else None
    q = q if isinstance(q, str) else None
    serie = serie if isinstance(serie, str) else None
    origem = origem if isinstance(origem, str) else None
    sort = sort if isinstance(sort, str) else 'issue_desc'
    page = page if isinstance(page, int) else 1
    page_size = page_size if isinstance(page_size, int) else 15

    tipos = [_normalizar_tipo(t) for t in (type or [])] or ["nfce", "nfe_recebida", "nfe_emitida", "nfse"]
    tag_mode = _normalizar_tag_mode(tag_mode)
    ids_filtro = _normalizar_lista_tag_ids(tag, tag_ids)
    dt_from = _parse_date(issue_from, fim=False)
    dt_to = _parse_date(issue_to, fim=True)
    status_norm = str(status).strip().lower() if status else None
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
        "emitente_nome": _norm_text(row.get("emitente_nome")),
        "destinatario_nome": _norm_text(row.get("destinatario_nome")),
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


def _apply_index_filters(query, *, tipos: list[str], dt_from, dt_to, status_norm: str | None, q_norm: str, date_field_norm: str, serie: str | None = None, origem: str | None = None, valor_min: float | None = None, valor_max: float | None = None, q_field: str = "conteudo", aba: str | None = None):
    query = query.in_("document_type", tipos)
    if status_norm:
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
    col = "created_at" if date_field_norm == "created_at" else "emitida_em"
    if dt_from:
        query = query.gte(col, dt_from.isoformat())
    if dt_to:
        query = query.lte(col, dt_to.isoformat())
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
    if not row:
        return {"company_id": company_id, "document_type": tipo, "last_full_sync_at": None, "last_full_sync_status": "nunca"}
    return row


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
    status: str | None = Query(default=None),
    q: str | None = Query(default=None),
    q_field: str = Query(default="conteudo"),
    date_field: str = Query(default="emitida_em"),
    serie: str | None = Query(default=None),
    origem: str | None = Query(default=None),
    valor_min: float | None = Query(default=None),
    valor_max: float | None = Query(default=None),
    aba: str | None = Query(default=None),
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
    status = status if isinstance(status, str) else None
    q = q if isinstance(q, str) else None
    serie = serie if isinstance(serie, str) else None
    origem = origem if isinstance(origem, str) else None
    sort = sort if isinstance(sort, str) else 'issue_desc'
    page = page if isinstance(page, int) else 1
    page_size = page_size if isinstance(page_size, int) else 15

    tipos = [_normalizar_tipo(t) for t in (type or [])] or ["nfce", "nfe_recebida", "nfe_emitida", "nfse"]
    tag_mode = _normalizar_tag_mode(tag_mode)
    ids_filtro = _normalizar_lista_tag_ids(tag, tag_ids)
    dt_from = _parse_date(issue_from, fim=False)
    dt_to = _parse_date(issue_to, fim=True)
    status_norm = str(status).strip().lower() if status else None
    q_norm = str(q or "").strip()
    q_field = q_field if isinstance(q_field, str) else 'conteudo'
    q_field_norm = q_field.strip().lower() or 'conteudo'
    date_field_norm = "created_at" if str(date_field).strip().lower() == "created_at" else "emitida_em"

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
    if tem_papeis:
        base_select += ",aba,papeis"
    if aba_norm and not tem_papeis:
        # Migration 0030 ainda nao aplicada: degrada para "sem filtro de aba" em
        # vez de quebrar a consulta por coluna inexistente.
        aba_norm = None
    qy = client.from_("document_index").select(base_select, count="exact").eq("company_id", company_id)
    qy = _apply_index_filters(qy, tipos=tipos, dt_from=dt_from, dt_to=dt_to, status_norm=status_norm, q_norm=q_norm, date_field_norm=date_field_norm, serie=serie, origem=origem, valor_min=valor_min, valor_max=valor_max, q_field=q_field_norm, aba=aba_norm)

    col = "created_at" if date_field_norm == "created_at" else "emitida_em"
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
                    tipos=tipos, dt_from=dt_from, dt_to=dt_to, status_norm=status_norm, q_norm=q_norm, date_field_norm=date_field_norm, serie=serie, origem=origem, valor_min=valor_min, valor_max=valor_max, q_field=q_field_norm, aba=aba_norm,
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


def _rows_for_export(client, company_id: str, itens: list[dict[str, str]]) -> list[dict]:
    rows = []
    for item in itens:
        tipo = item["document_type"]
        chave = item["document_key"]
        if tipo == 'nfe_emitida':
            row = maybe_data(client.from_('nfe_emitidas_notes').select('chave,numero,serie,emitida_em,valor,situacao,emitente_cnpj,destinatario_cnpj').eq('company_id', company_id).eq('chave', chave).maybe_single().execute()) or {}
            label='NF-e emitida'
        elif tipo == 'nfe_recebida':
            row = maybe_data(client.from_('nfe_notes').select('chave,numero,serie,emitida_em,valor,situacao,emitente_cnpj,destinatario_cnpj').eq('company_id', company_id).eq('chave', chave).maybe_single().execute()) or {}
            label='NF-e recebida'
        elif tipo == 'nfce':
            row = maybe_data(client.from_('notes').select('chave,numero,serie,emitida_em,valor,situacao,client_name').eq('company_id', company_id).eq('chave', chave).maybe_single().execute()) or {}
            label='NFC-e'
        elif tipo == 'nfse':
            row = maybe_data(client.from_('nfse_notes').select('chave,nsu,numero,serie,emitida_em,valor,situacao,prestador_cnpj,tomador_cnpj').eq('company_id', company_id).eq('chave', chave).maybe_single().execute())
            if not row and chave.isdigit():
                row = maybe_data(client.from_('nfse_notes').select('chave,nsu,numero,serie,emitida_em,valor,situacao,prestador_cnpj,tomador_cnpj').eq('company_id', company_id).eq('nsu', int(chave)).maybe_single().execute())
            row = row or {}
            label='NFS-e'
        else:
            row, label = {}, tipo
        rows.append({
            'Tipo': label,
            'Chave/ID': row.get('chave') or row.get('nsu') or chave,
            'Numero': row.get('numero') or '',
            'Serie': row.get('serie') or '',
            'Emissao': row.get('emitida_em') or '',
            'Valor': float(row.get('valor') or 0),
            'Situacao': row.get('situacao') or '',
            'Emitente CNPJ': row.get('emitente_cnpj') or row.get('prestador_cnpj') or '',
            'Destinatario CNPJ/Nome': row.get('destinatario_cnpj') or row.get('tomador_cnpj') or row.get('client_name') or '',
        })
    return rows


@router.post("/export/xlsx")
def exportar_xlsx(payload: dict, user: dict = Depends(get_current_user)) -> Response:
    _guard()
    client = get_supabase_admin()
    company_id = str(payload.get("company_id", "")).strip()
    if not company_id:
        raise HTTPException(status_code=422, detail="Empresa nǜo informada.")
    _acesso_empresa(company_id, user, client)
    itens = _normalizar_items(payload)
    if len(itens) > 500:
        raise HTTPException(status_code=422, detail="Selecione no mǭximo 500 documentos por exporta��ǜo.")

    rows = _rows_for_export(client, company_id, itens)
    wb = Workbook()
    ws = wb.active
    ws.title = "Documentos"
    headers = ['Tipo','Chave/ID','Numero','Serie','Emissao','Valor','Situacao','Emitente CNPJ','Destinatario CNPJ/Nome']
    ws.append(headers)
    for r in rows:
        ws.append([r.get(h, '') for h in headers])
    # total
    ws.append([])
    ws.append(['', '', '', '', 'TOTAL', sum(float(r.get('Valor') or 0) for r in rows), '', '', ''])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return Response(
        content=buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="documentos.xlsx"'},
    )


@router.post("/xml/zip")
def baixar_xml_zip(payload: dict, user: dict = Depends(get_current_user)) -> Response:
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


@router.get("/danfe/dados")
def danfe_dados(
    company_id: str = Query(..., min_length=1),
    document_type: str = Query(..., min_length=1),
    document_key: str = Query(..., min_length=1),
    user: dict = Depends(get_current_user),
) -> dict:
    """Dados do cupom/DANFE lidos do XML armazenado, sem PDF persistido."""
    _guard()
    tipo = _normalizar_tipo(document_type)
    if tipo not in danfe_service.TIPOS_CO_XML:
        raise HTTPException(status_code=422, detail="DANFE indisponível para este tipo.")
    chave = _normalizar_chave(document_key)
    doc = _danfe_doc(company_id, tipo, chave, user)
    try:
        conteudo = danfe_service.carregar_xml(doc)
        danfe_service.validar_autorizado(conteudo)
        dados = danfe_service.dados_cupom(conteudo) if tipo == "nfce" else {
            "modelo": "55",
            "chave": chave,
            "numero": str(doc.get("numero") or ""),
            "serie": str(doc.get("serie") or ""),
            "emitida_em": doc.get("emitida_em"),
        }
    except danfe_service.DanfeIndisponivel as exc:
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
    user: dict = Depends(get_current_user),
) -> Response:
    """Gera o PDF sob demanda a partir do XML autorizado. Nunca grava o PDF."""
    _guard()
    tipo = _normalizar_tipo(document_type)
    if tipo not in danfe_service.TIPOS_CO_XML:
        raise HTTPException(status_code=422, detail="DANFE indisponível para este tipo.")
    chave = _normalizar_chave(document_key)
    doc = _danfe_doc(company_id, tipo, chave, user)
    try:
        conteudo = danfe_service.carregar_xml(doc)
        pdf = danfe_service.gerar_pdf(conteudo, "65" if tipo == "nfce" else "55")
    except danfe_service.DanfeIndisponivel as exc:
        raise _erro_danfe(exc) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail="Não foi possível gerar o DANFE.") from exc
    disposicao = "attachment" if download else "inline"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'{disposicao}; filename="DANFE-{chave}.pdf"'},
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
                pdf = danfe_service.gerar_pdf(conteudo, "65" if tipo == "nfce" else "55")
                zf.writestr(f"DANFE-{tipo}-{chave}.pdf", pdf)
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
