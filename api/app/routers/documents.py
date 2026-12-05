"""Operações sobre documentos fiscais (etiquetas/filtros) sem chamadas externas."""

from __future__ import annotations

import re

from datetime import datetime, timezone
from typing import Any
import io, zipfile

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from app.config import settings
from app.security import get_current_user
from app.services.access import allowed_company_ids
from app.services.supabase_client import get_supabase_admin, maybe_data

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
    tag_mode: str = Query(default="any"),
    issue_from: str | None = Query(default=None),
    issue_to: str | None = Query(default=None),
    status: str | None = Query(default=None),
    q: str | None = Query(default=None),
    date_field: str = Query(default="emitida_em"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=15, ge=1, le=50),
    sort: str = Query(default="issue_desc"),
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    client = get_supabase_admin()
    _acesso_empresa(company_id, user, client)

    tipos = [_normalizar_tipo(t) for t in (type or [])] or ["nfce", "nfe_recebida", "nfe_emitida", "nfse"]
    tag_mode = (tag_mode or "any").lower()
    if tag_mode not in {"any", "all"}:
        raise HTTPException(status_code=422, detail="Modo de etiqueta inválido.")
    tag_ids = [str(t).strip() for t in (tag or []) if str(t).strip()]
    dt_from = _parse_date(issue_from, fim=False)
    dt_to = _parse_date(issue_to, fim=True)
    status_norm = str(status).strip().lower() if status else None
    q_norm = str(q or "").strip()
    date_field_norm = 'created_at' if str(date_field).strip().lower() == 'created_at' else 'emitida_em'

    tag_match: dict[tuple[str, str], set[str]] | None = None
    if tag_ids:
        tag_rows = (
            client.from_("document_tags")
            .select("document_type, document_key, tag_id")
            .eq("company_id", company_id)
            .in_("tag_id", tag_ids)
            .execute()
            .data or []
        )
        tag_match = {}
        for row in tag_rows:
            key = (str(row.get("document_type")), str(row.get("document_key")))
            tag_match.setdefault(key, set()).add(str(row.get("tag_id")))
        if tag_mode == "all":
            wanted = set(tag_ids)
            tag_match = {k: v for k, v in tag_match.items() if wanted.issubset(v)}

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

    if tag_match is not None:
        items = [it for it in items if (it["document_type"], it["chave"]) in tag_match]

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
