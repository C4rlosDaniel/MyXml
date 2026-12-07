"""Serviço de etiquetas: validação, mutação atômica e resolução de lotes.

Toda escrita passa pela RPC `apply_document_tags` (uma transação só, no banco).
O fallback direto existe apenas para clientes sem `rpc` (testes/mocks locais).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException

from app.services.document_refs import (
    TIPOS_VALIDOS,
    normalizar_chave,
    normalizar_tipo,
)

TAMANHO_LOTE = 100
LIMITE_SYNC = 100


def normalizar_refs(valor: object, *, chave: str = "documentIds") -> list[dict[str, str]]:
    """Aceita [{document_type, document_key}] ou [{type, key}] (aliases do front)."""
    if not isinstance(valor, list):
        return []
    refs: list[dict[str, str]] = []
    vistos: set[tuple[str, str]] = set()
    for item in valor:
        if not isinstance(item, dict):
            continue
        tipo = normalizar_tipo(item.get("document_type") or item.get("type"))
        documento = item.get("document_key") or item.get("key") or item.get("chave")
        chave_norm = normalizar_chave(documento)
        par = (tipo, chave_norm)
        if par in vistos:
            continue
        vistos.add(par)
        refs.append({"document_type": tipo, "document_key": chave_norm})
    return refs


def validar_tags(
    client: Any,
    company_id: str,
    tag_ids: list[str],
    *,
    exigir_ativas: bool,
) -> dict[str, str]:
    """Garante que todas as etiquetas pertencem à empresa (e estão ativas ao aplicar)."""
    if not tag_ids:
        return {}
    resp = (
        client.from_("tags")
        .select("id, name, status")
        .eq("company_id", company_id)
        .in_("id", tag_ids)
        .execute()
    )
    encontradas: dict[str, str] = {}
    for row in resp.data or []:
        if exigir_ativas and str(row.get("status") or "ativa") != "ativa":
            continue
        encontradas[str(row["id"])] = str(row.get("name") or "")
    faltando = [tag_id for tag_id in tag_ids if tag_id not in encontradas]
    if faltando:
        detalhe = (
            "Uma ou mais etiquetas não foram encontradas, estão inativas ou pertencem a outra empresa."
            if exigir_ativas
            else "Uma ou mais etiquetas não foram encontradas nesta empresa."
        )
        raise HTTPException(status_code=404, detail=detalhe)
    return encontradas


def mutar_tags(
    client: Any,
    company_id: str,
    refs: list[dict[str, str]],
    tag_ids_to_add: list[str],
    tag_ids_to_remove: list[str],
    user_id: str | None,
) -> dict[str, int]:
    """Aplica/remove em uma única transação (RPC). Idempotente por construção."""
    if not refs:
        return {"added": 0, "removed": 0, "affected": 0}
    add = list(dict.fromkeys(tag_ids_to_add))
    remove = [tag_id for tag_id in dict.fromkeys(tag_ids_to_remove) if tag_id not in add]

    if hasattr(client, "rpc"):
        resp = client.rpc(
            "apply_document_tags",
            {
                "p_company_id": company_id,
                "p_items": refs,
                "p_add": add,
                "p_remove": remove,
                "p_actor": user_id,
            },
        ).execute()
        data = getattr(resp, "data", None)
        if isinstance(data, dict):
            return {
                "added": int(data.get("added") or 0),
                "removed": int(data.get("removed") or 0),
                "affected": int(data.get("affected") or 0),
            }
        return {"added": 0, "removed": 0, "affected": 0}
    return _mutar_direto(client, company_id, refs, add, remove, user_id)


def _mutar_direto(
    client: Any,
    company_id: str,
    refs: list[dict[str, str]],
    add: list[str],
    remove: list[str],
    user_id: str | None,
) -> dict[str, int]:
    """Caminho usado somente por clientes sem RPC (mocks)."""
    nomes = validar_tags(client, company_id, add + remove, exigir_ativas=False)
    adicionados = 0
    removidos = 0
    for ref in refs:
        for tag_id in add:
            existe = (
                client.from_("document_tags")
                .select("tag_id")
                .eq("company_id", company_id)
                .eq("document_type", ref["document_type"])
                .eq("document_key", ref["document_key"])
                .eq("tag_id", tag_id)
                .execute()
                .data
                or []
            )
            if not existe:
                client.from_("document_tags").insert({
                    "company_id": company_id,
                    "document_type": ref["document_type"],
                    "document_key": ref["document_key"],
                    "tag_id": tag_id,
                    "applied_by": user_id,
                }).execute()
                adicionados += 1
                client.from_("document_tag_events").insert(_evento(company_id, ref, tag_id, nomes, "aplicada", user_id)).execute()
        if remove:
            apagados = (
                client.from_("document_tags")
                .delete()
                .eq("company_id", company_id)
                .eq("document_type", ref["document_type"])
                .eq("document_key", ref["document_key"])
                .in_("tag_id", remove)
                .execute()
                .data
                or []
            )
            for row in apagados:
                removidos += 1
                client.from_("document_tag_events").insert(
                    _evento(company_id, ref, str(row.get("tag_id")), nomes, "removida", user_id)
                ).execute()
    return {"added": adicionados, "removed": removidos, "affected": adicionados + removidos}


def _evento(
    company_id: str,
    ref: dict[str, str],
    tag_id: str,
    nomes: dict[str, str],
    action: str,
    user_id: str | None,
) -> dict[str, Any]:
    return {
        "company_id": company_id,
        "document_type": ref["document_type"],
        "document_key": ref["document_key"],
        "tag_id": tag_id,
        "tag_name": nomes.get(tag_id, ""),
        "action": action,
        "actor_user_id": user_id,
    }


def resolver_filtro(
    client: Any,
    company_id: str,
    filtro: dict[str, Any],
    exclude_refs: list[dict[str, str]],
) -> list[dict[str, str]]:
    """Resolve um filtro salvo no job para refs de documentos (document_index)."""
    filtro = filtro if isinstance(filtro, dict) else {}
    tipos = [normalizar_tipo(t) for t in (filtro.get("types") or []) if str(t).strip()]
    if not tipos:
        tipos = list(TIPOS_VALIDOS)

    qy = client.from_("document_index").select("document_type, document_key").eq("company_id", company_id)
    qy = qy.in_("document_type", tipos)
    if filtro.get("issueFrom") or filtro.get("issue_from"):
        qy = qy.gte("emitida_em", str(filtro.get("issueFrom") or filtro.get("issue_from")))
    if filtro.get("issueTo") or filtro.get("issue_to"):
        qy = qy.lte("emitida_em", str(filtro.get("issueTo") or filtro.get("issue_to")))
    if filtro.get("status"):
        qy = qy.eq("situacao", str(filtro["status"]).lower())
    if filtro.get("q"):
        qy = qy.ilike("search_text", f"%{str(filtro['q']).strip()}%")
    if filtro.get("serie"):
        qy = qy.eq("serie", str(filtro["serie"]))
    if filtro.get("origem"):
        qy = qy.eq("origem", str(filtro["origem"]))

    refs: list[dict[str, str]] = []
    for row in (qy.execute().data or []):
        tipo = str(row.get("document_type") or "")
        chave = str(row.get("document_key") or "")
        if tipo in TIPOS_VALIDOS and chave:
            refs.append({"document_type": tipo, "document_key": chave})

    tag_ids = [str(t).strip() for t in (filtro.get("tagIds") or filtro.get("tag_ids") or []) if str(t).strip()]
    modo = str(filtro.get("tagMode") or filtro.get("tag_mode") or "or").lower()
    modo = "all" if modo in {"and", "all", "todos"} else "any"
    if tag_ids or filtro.get("untagged"):
        tag_rows = (
            client.from_("document_tags")
            .select("document_type, document_key, tag_id")
            .eq("company_id", company_id)
            .execute()
            .data
            or []
        )
        por_doc: dict[tuple[str, str], set[str]] = {}
        for row in tag_rows:
            par = (str(row.get("document_type")), str(row.get("document_key")))
            por_doc.setdefault(par, set()).add(str(row.get("tag_id")))
        desejados = set(tag_ids)
        filtrados: list[dict[str, str]] = []
        for ref in refs:
            par = (ref["document_type"], ref["document_key"])
            tags_doc = por_doc.get(par, set())
            if filtro.get("untagged") and tags_doc:
                continue
            if desejados and (desejados.issubset(tags_doc) if modo == "all" else not desejados.intersection(tags_doc)):
                continue
            if desejados:
                filtrados.append(ref)
            elif filtro.get("untagged"):
                filtrados.append(ref)
        refs = filtrados

    excluidos = {(r["document_type"], r["document_key"]) for r in exclude_refs}
    return [r for r in refs if (r["document_type"], r["document_key"]) not in excluidos]


def criar_job(
    client: Any,
    company_id: str,
    user_id: str | None,
    *,
    add: list[str],
    remove: list[str],
    refs: list[dict[str, str]],
    filtro: dict[str, Any] | None,
    exclude_refs: list[dict[str, str]],
    total: int,
) -> dict[str, Any]:
    agora = datetime.now(timezone.utc).isoformat()
    payload = {
        "company_id": company_id,
        "requested_by": user_id,
        "status": "queued",
        "tag_ids_to_add": add,
        "tag_ids_to_remove": remove,
        "document_ids": refs or None,
        "filter": filtro or None,
        "exclude_ids": exclude_refs,
        "total": total,
        "created_at": agora,
    }
    resp = client.from_("tag_jobs").insert(payload).execute()
    linha = (resp.data or [payload])[0]
    return linha
