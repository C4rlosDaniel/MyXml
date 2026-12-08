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


def estado_selecao(
    client: Any,
    company_id: str,
    refs: list[dict[str, str]],
) -> dict[str, Any]:
    """Contagem por etiqueta na seleção atual (fonte da verdade do tri-state)."""
    pares = {(r["document_type"], r["document_key"]) for r in refs}
    tags_rows = (
        client.from_("tags")
        .select("id, name, color, status")
        .eq("company_id", company_id)
        .execute()
        .data
        or []
    )
    links = (
        client.from_("document_tags")
        .select("document_type, document_key, tag_id")
        .eq("company_id", company_id)
        .execute()
        .data
        or []
    )
    contagem: dict[str, int] = {}
    for row in links:
        par = (str(row.get("document_type")), str(row.get("document_key")))
        if par in pares:
            tag_id = str(row.get("tag_id") or "")
            if tag_id:
                contagem[tag_id] = contagem.get(tag_id, 0) + 1
    return {
        "total": len(refs),
        "tags": [
            {
                "tagId": str(row.get("id")),
                "name": str(row.get("name") or ""),
                "color": row.get("color"),
                "count": contagem.get(str(row.get("id")), 0),
            }
            for row in tags_rows
        ],
    }


def _links_por_documento(
    client: Any, company_id: str
) -> dict[tuple[str, str], set[str]]:
    links = (
        client.from_("document_tags")
        .select("document_type, document_key, tag_id")
        .eq("company_id", company_id)
        .execute()
        .data
        or []
    )
    por_doc: dict[tuple[str, str], set[str]] = {}
    for row in links:
        par = (str(row.get("document_type")), str(row.get("document_key")))
        por_doc.setdefault(par, set()).add(str(row.get("tag_id")))
    return por_doc


def preparar_changes(
    client: Any,
    company_id: str,
    refs: list[dict[str, str]],
    changes: list[dict[str, Any]],
) -> dict[str, Any]:
    """Calcula o diff exato por etiqueta e devolve operações + undo.

    `changes` aceita {tagId, action, documentIds?}. Sem documentIds, usa a
    seleção global; com documentIds (usado pelo Desfazer), respeita os refs
    exatos alterados.
    """
    if not isinstance(changes, list) or not changes:
        raise HTTPException(status_code=422, detail="Informe ao menos uma alteração de etiqueta.")
    if len(refs) > LIMITE_SYNC:
        raise HTTPException(
            status_code=422,
            detail=f"Selecione no máximo {LIMITE_SYNC} documentos por operação.",
        )
    normalizadas: list[dict[str, Any]] = []
    vistos: set[tuple[str, str]] = set()
    for item in changes:
        if not isinstance(item, dict):
            continue
        tag_id = str(item.get("tagId") or item.get("tag_id") or "").strip()
        action = str(item.get("action") or "").strip().lower()
        if not tag_id or action not in {"add", "remove"}:
            raise HTTPException(status_code=422, detail="Alteração de etiqueta inválida.")
        par = (tag_id, action)
        if par in vistos:
            continue
        vistos.add(par)
        refs_item = normalizar_refs(item.get("documentIds") or item.get("document_ids") or [])
        normalizadas.append(
            {"tag_id": tag_id, "action": action, "refs": refs_item or refs}
        )
    if not normalizadas:
        raise HTTPException(status_code=422, detail="Informe ao menos uma alteração de etiqueta.")

    add_ids = [c["tag_id"] for c in normalizadas if c["action"] == "add"]
    remove_ids = [c["tag_id"] for c in normalizadas if c["action"] == "remove"]
    nomes = {
        **validar_tags(client, company_id, add_ids, exigir_ativas=True),
        **validar_tags(client, company_id, remove_ids, exigir_ativas=False),
    }
    links = _links_por_documento(client, company_id)

    ops: list[dict[str, Any]] = []
    summary: list[dict[str, Any]] = []
    undo: list[dict[str, Any]] = []
    for change in normalizadas:
        tag_id = change["tag_id"]
        action = change["action"]
        mudar: list[dict[str, str]] = []
        for ref in change["refs"]:
            par = (ref["document_type"], ref["document_key"])
            tem = tag_id in links.get(par, set())
            if action == "add" and not tem:
                mudar.append(ref)
            elif action == "remove" and tem:
                mudar.append(ref)
        if not mudar:
            continue
        ops.append({"tag_id": tag_id, "action": action, "items": mudar})
        summary.append(
            {
                "tagId": tag_id,
                "name": nomes.get(tag_id, ""),
                "action": action,
                "changed": len(mudar),
            }
        )
        undo.append(
            {
                "tagId": tag_id,
                "action": "remove" if action == "add" else "add",
                "documentIds": mudar,
            }
        )

    partes: list[str] = []
    for item in summary:
        nome = item["name"] or "Etiqueta"
        verbo = "adicionada" if item["action"] == "add" else "removida"
        preposicao = "a" if item["action"] == "add" else "de"
        sufixo = "nota" if item["changed"] == 1 else "notas"
        partes.append(f"{nome} {verbo} {preposicao} {item['changed']} {sufixo}")
    return {
        "ops": ops,
        "summary": summary,
        "undo": undo,
        "message": "; ".join(partes) if partes else "Nenhuma alteração efetiva.",
    }


def mutar_changes(
    client: Any,
    company_id: str,
    ops: list[dict[str, Any]],
    user_id: str | None,
) -> dict[str, int]:
    """Aplica operações exatas por etiqueta em uma transação (RPC 0031)."""
    if not ops:
        return {"added": 0, "removed": 0, "affected": 0}
    if hasattr(client, "rpc"):
        resp = client.rpc(
            "apply_document_tag_changes",
            {
                "p_company_id": company_id,
                "p_changes": ops,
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
    total = {"added": 0, "removed": 0, "affected": 0}
    for op in ops:
        refs = normalizar_refs(op.get("items") or [])
        parcial = _mutar_direto(
            client,
            company_id,
            refs,
            [op["tag_id"]] if op["action"] == "add" else [],
            [op["tag_id"]] if op["action"] == "remove" else [],
            user_id,
        )
        for chave in total:
            total[chave] += parcial[chave]
    return total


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
