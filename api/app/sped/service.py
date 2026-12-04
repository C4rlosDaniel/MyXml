"""Serviço do SPED Fiscal: normalização, auditoria e geração versionada."""

from __future__ import annotations

import logging
import re
from datetime import date, datetime, time as dtime, timedelta, timezone
from decimal import Decimal
from typing import Any, Iterable

from app.config import settings
from app.services import certificate_vault
from app.services.supabase_client import get_supabase_admin, maybe_data
from app.sped.audit import AuditDocument, audit_documents, resumo
from app.sped.constants import (
    FONTES,
    LAYOUT_ATUAL,
    SITUACOES_DOCUMENTO,
    STATUS_ARQUIVO,
)
from app.sped.generator import CompanyInfo, EfdDocument, generate_efd
from app.sped.parser import (
    ParsedDocument,
    XmlInvalido,
    evento_cancelamento,
    eventos_unicos,
    extract_events_from_text,
    parse_event_xml,
    parse_xml,
)

logger = logging.getLogger("myxml.sped")

_TZ_BR = timezone(timedelta(hours=-3))
_TABELAS_FONTE = {
    "nfce": "notes",
    "nfe_recebida": "nfe_notes",
    "nfe_emitida": "nfe_emitidas_notes",
}


def _client() -> Any:
    return get_supabase_admin()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _digits(value: Any) -> str:
    return re.sub(r"\D", "", str(value or ""))


def _user_ref(user_id: str | None) -> str | None:
    if not user_id or settings.mock_mode:
        return None
    return user_id


def parse_periodo(value: Any) -> tuple[int, int, date, date, str]:
    """Aceita ``2026-11``, ``11/2026`` ou um dicionário com ``ano``/``mes``."""
    if isinstance(value, dict):
        ano = int(value.get("ano") or 0)
        mes = int(value.get("mes") or 0)
    else:
        texto = str(value or "").strip()
        match = re.match(r"^(\d{4})[-/](\d{1,2})$", texto)
        if not match:
            match = re.match(r"^(\d{1,2})[-/](\d{4})$", texto)
            if match:
                mes, ano = int(match.group(1)), int(match.group(2))
            else:
                raise ValueError("Período inválido. Use o formato AAAA-MM.")
        else:
            ano, mes = int(match.group(1)), int(match.group(2))
    if not (2000 <= ano <= 2100) or not (1 <= mes <= 12):
        raise ValueError("Período inválido. Informe um mês entre 01/2000 e 12/2100.")
    inicio = date(ano, mes, 1)
    proximo = date(ano + (mes // 12), (mes % 12) + 1, 1)
    fim = date.fromordinal(proximo.toordinal() - 1)
    return ano, mes, inicio, fim, f"{ano:04d}-{mes:02d}"


def _utc_bounds(inicio: date, fim: date) -> tuple[datetime, datetime]:
    start = datetime.combine(inicio, dtime.min, tzinfo=_TZ_BR).astimezone(timezone.utc)
    end = datetime.combine(fim + timedelta(days=1), dtime.min, tzinfo=_TZ_BR).astimezone(timezone.utc)
    return start, end


def _company(client: Any, company_id: str) -> dict[str, Any]:
    response = (
        client.from_("companies")
        .select("id,cnpj,razao_social,nome_exibicao")
        .eq("id", company_id)
        .maybe_single()
        .execute()
    )
    row = maybe_data(response)
    if not row:
        raise LookupError("Empresa não encontrada.")
    return row


def _profile(client: Any, company_id: str, user_id: str | None = None) -> dict[str, Any]:
    response = (
        client.from_("sped_profiles")
        .select("*")
        .eq("company_id", company_id)
        .maybe_single()
        .execute()
    )
    row = maybe_data(response)
    if row:
        return row
    payload = {
        "company_id": company_id,
        "uf": "",
        "ie": "",
        "im": "",
        "cod_mun": "",
        "perfil": "C",
        "ind_ativ": "1",
        "cod_fin": "0",
        "layout_versao": LAYOUT_ATUAL,
        "regime": "simples",
        "updated_by": _user_ref(user_id),
    }
    response = client.from_("sped_profiles").upsert(payload, on_conflict="company_id").execute()
    row = maybe_data(response)
    if row:
        return row[0]
    response = (
        client.from_("sped_profiles")
        .select("*")
        .eq("company_id", company_id)
        .maybe_single()
        .execute()
    )
    return maybe_data(response) or payload


def _period(
    client: Any,
    company_id: str,
    value: Any,
    user_id: str | None = None,
) -> dict[str, Any]:
    ano, mes, inicio, fim, _ = parse_periodo(value)
    response = (
        client.from_("sped_periods")
        .select("*")
        .eq("company_id", company_id)
        .eq("ano", ano)
        .eq("mes", mes)
        .maybe_single()
        .execute()
    )
    row = maybe_data(response)
    if row:
        return row
    payload = {
        "company_id": company_id,
        "ano": ano,
        "mes": mes,
        "dt_ini": inicio.isoformat(),
        "dt_fin": fim.isoformat(),
        "status": "aberto",
        "layout_versao": LAYOUT_ATUAL,
        "cod_fin": "0",
        "created_by": _user_ref(user_id),
    }
    response = client.from_("sped_periods").upsert(
        payload, on_conflict="company_id,ano,mes"
    ).execute()
    row = maybe_data(response)
    if row:
        return row[0]
    response = (
        client.from_("sped_periods")
        .select("*")
        .eq("company_id", company_id)
        .eq("ano", ano)
        .eq("mes", mes)
        .maybe_single()
        .execute()
    )
    return maybe_data(response) or payload


def _period_by_id(client: Any, period_id: str) -> dict[str, Any]:
    response = (
        client.from_("sped_periods")
        .select("*")
        .eq("id", period_id)
        .maybe_single()
        .execute()
    )
    row = maybe_data(response)
    if not row:
        raise LookupError("Período do SPED não encontrado.")
    return row


def _run(client: Any, table: str, run_id: str) -> dict[str, Any]:
    response = client.from_(table).select("*").eq("id", run_id).maybe_single().execute()
    row = maybe_data(response)
    if not row:
        raise LookupError("Execução não encontrada.")
    return row


def _source_rows(
    client: Any,
    source: str,
    company_id: str,
    inicio: date,
    fim: date,
) -> list[dict[str, Any]]:
    table = _TABELAS_FONTE[source]
    start, end = _utc_bounds(inicio, fim)
    response = (
        client.from_(table)
        .select("*")
        .eq("company_id", company_id)
        .gte("emitida_em", start.isoformat())
        .lt("emitida_em", end.isoformat())
        .order("emitida_em")
        .execute()
    )
    return maybe_data(response) or []


def _count_source(
    client: Any,
    source: str,
    company_id: str,
    inicio: date,
    fim: date,
) -> int:
    table = _TABELAS_FONTE[source]
    start, end = _utc_bounds(inicio, fim)
    response = (
        client.from_(table)
        .select("id", count="exact")
        .eq("company_id", company_id)
        .gte("emitida_em", start.isoformat())
        .lt("emitida_em", end.isoformat())
        .execute()
    )
    return int(getattr(response, "count", 0) or 0)


def _storage_download(client: Any, path: str | None) -> bytes | None:
    if not path:
        return None
    try:
        data = client.storage.from_(settings.storage_bucket).download(path)
        if isinstance(data, bytes):
            return data
        if isinstance(data, bytearray):
            return bytes(data)
    except Exception as exc:  # noqa: BLE001 - Storage é infraestrutura
        logger.warning("SPED: falha ao baixar XML em %s: %s", path, exc)
    return None


def _storage_list(client: Any, folder: str | None) -> list[dict[str, Any]]:
    if not folder:
        return []
    try:
        return client.storage.from_(settings.storage_bucket).list(folder) or []
    except Exception:  # noqa: BLE001 - pasta pode não existir
        return []


def _event_candidates(
    client: Any,
    source: str,
    row: dict[str, Any],
    chave: str,
) -> list[bytes]:
    eventos: list[bytes] = []
    texto = row.get("eventos")
    if isinstance(texto, str) and texto.strip():
        # O runner de NF-e recebida grava o XML do evento como texto.
        eventos.extend(
            event_xml.encode("utf-8")
            for event_xml in re.findall(
                r"<(?:\w+:)?procEventoNFe\b.*?</(?:\w+:)?procEventoNFe>",
                texto,
                flags=re.IGNORECASE | re.DOTALL,
            )
        )
        if not eventos and texto.lstrip().startswith("<"):
            eventos.append(texto.encode("utf-8"))

    path = str(row.get("storage_path") or "")
    folder = path.rsplit("/", 1)[0] if "/" in path else ""
    pastas = [folder]
    if source in {"nfce", "nfe_recebida", "nfe_emitida"}:
        pastas.append(f"{folder}/eventos" if folder else "eventos")

    vistos: set[str] = set()
    for pasta in pastas:
        for item in _storage_list(client, pasta):
            nome = str(item.get("name") or "")
            if not nome or nome in vistos:
                continue
            vistos.add(nome)
            if chave and chave not in nome:
                continue
            if "evento" not in nome.lower() and source == "nfce":
                continue
            if nome.lower().endswith(".xml") is False:
                continue
            dados = _storage_download(client, f"{pasta}/{nome}" if pasta else nome)
            if dados:
                eventos.append(dados)
    return eventos


def _collect_events(
    client: Any,
    source: str,
    row: dict[str, Any],
    chave: str,
) -> list[Any]:
    eventos = extract_events_from_text(row.get("eventos"))
    for xml in _event_candidates(client, source, row, chave):
        evento = parse_event_xml(xml)
        if evento and (not evento.chave or evento.chave == chave):
            eventos.append(evento)
    return eventos_unicos(eventos)


def _payload_for(
    parsed: ParsedDocument,
    situacao: str,
    eventos: list[Any],
) -> dict[str, Any]:
    parsed.eventos = eventos
    payload = parsed.to_dict()
    payload["situacao"] = situacao
    payload["eventos"] = [evento.to_dict() for evento in eventos]
    return payload


def _placeholder_payload(row: dict[str, Any], source: str, erro: str) -> dict[str, Any]:
    return {
        "chave": _digits(row.get("chave")),
        "modelo": str(row.get("modelo") or ""),
        "serie": str(row.get("serie") or ""),
        "numero": str(row.get("numero") or ""),
        "dh_emi": row.get("emitida_em"),
        "situacao": str(row.get("situacao") or "desconhecida"),
        "valor": float(row.get("valor") or 0),
        "itens": [],
        "eventos": [],
        "parse_error": erro,
    }


def _upsert_document(
    client: Any,
    *,
    company_id: str,
    period_id: str,
    source: str,
    source_id: str | None,
    chave: str,
    parsed: ParsedDocument | None,
    situacao: str,
    source_situacao: str,
    storage_path: str | None,
    parse_error: str | None,
    payload: dict[str, Any],
) -> str:
    doc_payload = {
        "company_id": company_id,
        "period_id": period_id,
        "source": source,
        "source_id": source_id,
        "chave": chave,
        "modelo": (parsed.modelo if parsed else None) or str(payload.get("modelo") or ""),
        "serie": (parsed.serie if parsed else None) or str(payload.get("serie") or ""),
        "numero": (parsed.numero if parsed else None) or str(payload.get("numero") or ""),
        "dh_emi": _iso(parsed.dh_emi) if parsed else payload.get("dh_emi"),
        "situacao": situacao if situacao in SITUACOES_DOCUMENTO else "desconhecida",
        "source_situacao": source_situacao or None,
        "valor": float(parsed.valor) if parsed else float(payload.get("valor") or 0),
        "emitente_cnpj": (parsed.emitente_cnpj if parsed else None),
        "emitente_nome": (parsed.emitente_nome if parsed else None),
        "destinatario_cnpj": (parsed.destinatario_cnpj if parsed else None),
        "destinatario_nome": (parsed.destinatario_nome if parsed else None),
        "storage_path": storage_path,
        "xml_hash": (parsed.xml_hash if parsed else None),
        "parse_error": parse_error,
        "payload": payload,
        "updated_at": _now().isoformat(),
    }
    response = (
        client.from_("sped_documents")
        .upsert(doc_payload, on_conflict="company_id,chave")
        .execute()
    )
    rows = maybe_data(response) or []
    if rows:
        return str(rows[0]["id"])
    response = (
        client.from_("sped_documents")
        .select("id")
        .eq("company_id", company_id)
        .eq("chave", chave)
        .maybe_single()
        .execute()
    )
    row = maybe_data(response)
    if not row:
        raise RuntimeError("Não foi possível salvar o documento normalizado.")
    return str(row["id"])


def _replace_items(client: Any, document_id: str, parsed: ParsedDocument | None) -> None:
    client.from_("sped_document_items").delete().eq("document_id", document_id).execute()
    if not parsed:
        return
    rows = []
    for item in parsed.itens:
        rows.append(
            {
                "document_id": document_id,
                "n_item": item.n_item,
                "c_prod": item.c_prod,
                "x_prod": item.x_prod,
                "ncm": item.ncm,
                "cfop": item.cfop,
                "u_com": item.u_com,
                "q_com": float(item.q_com),
                "v_un_com": float(item.v_un_com),
                "v_prod": float(item.v_prod),
                "v_desc": float(item.v_desc),
                "cst": item.cst,
                "csosn": item.csosn,
                "v_bc_icms": float(item.v_bc_icms),
                "p_icms": float(item.p_icms),
                "v_icms": float(item.v_icms),
                "v_bc_st": float(item.v_bc_st),
                "p_icms_st": float(item.p_icms_st),
                "v_icms_st": float(item.v_icms_st),
                "v_ipi": float(item.v_ipi),
                "v_pis": float(item.v_pis),
                "v_cofins": float(item.v_cofins),
                "u_trib": item.u_trib,
                "q_trib": float(item.q_trib),
                "ean": item.c_ean,
                "raw": item.to_dict(),
            }
        )
    if rows:
        client.from_("sped_document_items").insert(rows).execute()


def _replace_events(client: Any, document_id: str, chave: str, eventos: list[Any]) -> None:
    client.from_("sped_events").delete().eq("document_id", document_id).execute()
    if not eventos:
        return
    rows = []
    for evento in eventos:
        rows.append(
            {
                "document_id": document_id,
                "chave": evento.chave or chave,
                "tp_evento": evento.tp_evento,
                "n_seq": evento.n_seq,
                "dh_evento": _iso(evento.dh_evento),
                "c_stat": evento.c_stat,
                "x_motivo": evento.x_motivo,
                "justificativa": evento.justificativa,
                "n_prot": evento.n_prot,
                "raw": evento.to_dict(),
            }
        )
    if rows:
        client.from_("sped_events").insert(rows).execute()


def _normalize_one(
    client: Any,
    *,
    company_id: str,
    period_id: str,
    source: str,
    row: dict[str, Any],
) -> tuple[bool, str]:
    chave = _digits(row.get("chave"))
    path = row.get("storage_path")
    source_situacao = str(row.get("situacao") or "desconhecida")
    if not chave:
        return False, "Registro sem chave de acesso."

    xml = _storage_download(client, str(path) if path else None)
    if not xml:
        erro = "XML original não encontrado no Storage."
        payload = _placeholder_payload(row, source, erro)
        _upsert_document(
            client,
            company_id=company_id,
            period_id=period_id,
            source=source,
            source_id=str(row.get("id") or "") or None,
            chave=chave,
            parsed=None,
            situacao=source_situacao if source_situacao in SITUACOES_DOCUMENTO else "desconhecida",
            source_situacao=source_situacao,
            storage_path=str(path) if path else None,
            parse_error=erro,
            payload=payload,
        )
        return False, f"{chave}: {erro}"

    try:
        parsed = parse_xml(xml)
    except XmlInvalido as exc:
        erro = str(exc)
        payload = _placeholder_payload(row, source, erro)
        _upsert_document(
            client,
            company_id=company_id,
            period_id=period_id,
            source=source,
            source_id=str(row.get("id") or "") or None,
            chave=chave,
            parsed=None,
            situacao=source_situacao if source_situacao in SITUACOES_DOCUMENTO else "desconhecida",
            source_situacao=source_situacao,
            storage_path=str(path) if path else None,
            parse_error=erro,
            payload=payload,
        )
        return False, f"{chave}: {erro}"

    if not parsed.chave:
        parsed.chave = chave
    eventos = _collect_events(client, source, row, parsed.chave or chave)
    cancelamento = evento_cancelamento(eventos)
    if cancelamento or source_situacao == "cancelada":
        # O evento é a fonte mais forte. Se a base local já está cancelada mas o
        # evento não foi capturado, prevalece o cancelamento para não escriturar
        # a nota como regular; a auditoria alerta sobre a ausência do evento.
        situacao = "cancelada"
    elif parsed.situacao != "desconhecida":
        situacao = parsed.situacao
    elif source_situacao in SITUACOES_DOCUMENTO:
        situacao = source_situacao
    else:
        situacao = "desconhecida"

    payload = _payload_for(parsed, situacao, eventos)
    document_id = _upsert_document(
        client,
        company_id=company_id,
        period_id=period_id,
        source=source,
        source_id=str(row.get("id") or "") or None,
        chave=parsed.chave or chave,
        parsed=parsed,
        situacao=situacao,
        source_situacao=source_situacao,
        storage_path=str(path) if path else None,
        parse_error=None,
        payload=payload,
    )
    _replace_items(client, document_id, parsed)
    _replace_events(client, document_id, parsed.chave or chave, eventos)
    return True, f"{parsed.chave or chave}: normalizado ({situacao})"


def _update_period_status(client: Any, period_id: str, status: str, permitidos: set[str]) -> None:
    response = (
        client.from_("sped_periods")
        .select("status")
        .eq("id", period_id)
        .maybe_single()
        .execute()
    )
    row = maybe_data(response)
    if not row or row.get("status") not in permitidos:
        return
    client.from_("sped_periods").update(
        {"status": status, "updated_at": _now().isoformat()}
    ).eq("id", period_id).execute()


def normalize_run(run_id: str) -> dict[str, Any]:
    client = _client()
    run = _run(client, "sped_normalization_runs", run_id)
    company_id = str(run["company_id"])
    period_id = str(run["period_id"])
    period = _period_by_id(client, period_id)
    inicio = date.fromisoformat(str(period["dt_ini"])[:10])
    fim = date.fromisoformat(str(period["dt_fin"])[:10])

    total = normalized = ignored = errors = 0
    logs: list[str] = []
    for source in ("nfce", "nfe_recebida", "nfe_emitida"):
        try:
            rows = _source_rows(client, source, company_id, inicio, fim)
        except Exception as exc:  # noqa: BLE001
            errors += 1
            logs.append(f"{source}: falha ao consultar origem: {exc}")
            continue
        for row in rows:
            total += 1
            try:
                ok, mensagem = _normalize_one(
                    client,
                    company_id=company_id,
                    period_id=period_id,
                    source=source,
                    row=row,
                )
                logs.append(f"{source}: {mensagem}")
                if ok:
                    normalized += 1
                else:
                    errors += 1
            except Exception as exc:  # noqa: BLE001 - uma nota não derruba o lote
                errors += 1
                logs.append(f"{source}: erro em {row.get('chave')}: {exc}")
                logger.exception("SPED: erro ao normalizar %s", row.get("chave"))

    status = "concluido" if errors == 0 else "com_erros"
    client.from_("sped_normalization_runs").update(
        {
            "status": status,
            "total": total,
            "normalized": normalized,
            "ignored": ignored,
            "errors": errors,
            "log": "\n".join(logs[-200:]),
            "finished_at": _now().isoformat(),
        }
    ).eq("id", run_id).execute()
    _update_period_status(client, period_id, "normalizado", {"aberto", "normalizado"})
    return {
        "id": run_id,
        "status": status,
        "total": total,
        "normalized": normalized,
        "ignored": ignored,
        "errors": errors,
        "log": logs[-200:],
    }


def _load_audit_documents(
    client: Any,
    company_id: str,
    period_id: str,
) -> list[AuditDocument]:
    response = (
        client.from_("sped_documents")
        .select("id,source,chave,situacao,source_situacao,storage_path,parse_error,payload")
        .eq("company_id", company_id)
        .eq("period_id", period_id)
        .order("dh_emi")
        .execute()
    )
    rows = maybe_data(response) or []
    documentos: list[AuditDocument] = []
    for row in rows:
        payload = row.get("payload") or {}
        parsed = ParsedDocument.from_dict(payload if isinstance(payload, dict) else {})
        if not parsed.chave:
            parsed.chave = str(row.get("chave") or "")
        if not parsed.situacao or parsed.situacao == "desconhecida":
            parsed.situacao = str(row.get("situacao") or "desconhecida")
        documentos.append(
            AuditDocument(
                source=str(row.get("source") or ""),
                document_id=str(row["id"]),
                parsed=parsed,
                source_situacao=str(row.get("source_situacao") or ""),
                situacao=str(row.get("situacao") or ""),
                has_xml=bool(row.get("storage_path")) and not bool(row.get("parse_error")),
                parse_error=str(row.get("parse_error") or ""),
                storage_path=str(row.get("storage_path") or ""),
            )
        )
    return documentos


def _item_id_map(client: Any, document_ids: list[str]) -> dict[tuple[str, int], str]:
    if not document_ids:
        return {}
    response = (
        client.from_("sped_document_items")
        .select("id,document_id,n_item")
        .in_("document_id", document_ids)
        .execute()
    )
    rows = maybe_data(response) or []
    return {(str(row["document_id"]), int(row["n_item"])): str(row["id"]) for row in rows}


def _create_audit_run(
    client: Any,
    company_id: str,
    period_id: str,
    user_id: str | None,
) -> dict[str, Any]:
    payload = {
        "company_id": company_id,
        "period_id": period_id,
        "status": "executando",
        "created_by": _user_ref(user_id),
    }
    response = client.from_("sped_audit_runs").insert(payload).execute()
    rows = maybe_data(response) or []
    if not rows:
        raise RuntimeError("Não foi possível criar a execução de auditoria.")
    return rows[0]


def _execute_audit(client: Any, run: dict[str, Any]) -> dict[str, Any]:
    run_id = str(run["id"])
    company_id = str(run["company_id"])
    period_id = str(run["period_id"])
    period = _period_by_id(client, period_id)
    profile = _profile(client, company_id)
    documentos = _load_audit_documents(client, company_id, period_id)
    achados = audit_documents(documentos, period, profile, inventory_available=False)
    contagem = resumo(achados)
    item_map = _item_id_map(client, [doc.document_id for doc in documentos])
    rows = []
    for achado in achados:
        rows.append(
            {
                "run_id": run_id,
                "company_id": company_id,
                "period_id": period_id,
                "document_id": achado.document_id,
                "item_id": item_map.get((achado.document_id or "", achado.item_n or 0)),
                "code": achado.code,
                "severity": achado.severity,
                "title": achado.title,
                "description": achado.description,
                "field": achado.field,
                "suggestion": achado.suggestion,
                "status": "aberto",
            }
        )
    if rows:
        client.from_("sped_findings").insert(rows).execute()
    status = "com_bloqueios" if contagem["bloqueantes"] else "concluido"
    client.from_("sped_audit_runs").update(
        {
            "status": status,
            "blocking": contagem["bloqueantes"],
            "warnings": contagem["alertas"],
            "informational": contagem["informativos"],
            "total": contagem["total"],
            "finished_at": _now().isoformat(),
        }
    ).eq("id", run_id).execute()
    _update_period_status(client, period_id, "auditado", {"aberto", "normalizado", "auditado"})
    return {
        "id": run_id,
        "status": status,
        **contagem,
        "findings": [achado.to_dict() for achado in achados],
    }


def audit_run(run_id: str) -> dict[str, Any]:
    client = _client()
    run = _run(client, "sped_audit_runs", run_id)
    try:
        return _execute_audit(client, run)
    except Exception as exc:  # noqa: BLE001
        logger.exception("SPED: falha na auditoria %s", run_id)
        client.from_("sped_audit_runs").update(
            {"status": "falhou", "log": str(exc), "finished_at": _now().isoformat()}
        ).eq("id", run_id).execute()
        return {"id": run_id, "status": "falhou", "erro": str(exc)}


def _latest_run_row(
    client: Any,
    table: str,
    company_id: str,
    period_id: str,
) -> dict[str, Any] | None:
    response = (
        client.from_(table)
        .select("*")
        .eq("company_id", company_id)
        .eq("period_id", period_id)
        .order("started_at", desc=True)
        .limit(1)
        .execute()
    )
    rows = maybe_data(response) or []
    return rows[0] if rows else None


def _open_findings_count(client: Any, run_id: str, severity: str) -> int:
    response = (
        client.from_("sped_findings")
        .select("id", count="exact")
        .eq("run_id", run_id)
        .eq("severity", severity)
        .eq("status", "aberto")
        .execute()
    )
    return int(getattr(response, "count", 0) or 0)


def _ensure_audit_for_generation(
    client: Any,
    company_id: str,
    period_id: str,
    user_id: str | None,
) -> dict[str, Any]:
    """Reaproveita a última auditoria se ela for posterior à normalização.

    Assim as confirmações de alertas feitas pelo contador não são perdidas a
    cada tentativa de geração. Se os XMLs foram normalizados novamente, uma
    nova auditoria é executada.
    """
    latest_audit = _latest_run_row(client, "sped_audit_runs", company_id, period_id)
    latest_norm = _latest_run_row(
        client, "sped_normalization_runs", company_id, period_id
    )
    if latest_audit and latest_audit.get("status") not in {"executando", "falhou"}:
        if not latest_norm:
            return latest_audit
        norm_marker = str(
            latest_norm.get("finished_at") or latest_norm.get("started_at") or ""
        )
        audit_marker = str(latest_audit.get("started_at") or "")
        if audit_marker >= norm_marker:
            return latest_audit
    run = _create_audit_run(client, company_id, period_id, user_id)
    _execute_audit(client, run)
    return _run(client, "sped_audit_runs", str(run["id"]))


def _company_info(
    company: dict[str, Any],
    profile: dict[str, Any],
    documentos: list[EfdDocument],
) -> CompanyInfo:
    cnpj = _digits(company.get("cnpj"))
    proprio = next(
        (
            doc.parsed
            for doc in documentos
            if doc.parsed.emitente_cnpj and doc.parsed.emitente_cnpj == cnpj
        ),
        None,
    )
    endereco = proprio.emitente_endereco if proprio else {}
    return CompanyInfo(
        cnpj=cnpj,
        nome=str(company.get("razao_social") or company.get("nome_exibicao") or ""),
        fantasia=str(profile.get("fantasia") or (proprio.emitente_fantasia if proprio else "") or ""),
        uf=str(profile.get("uf") or (proprio.emitente_uf if proprio else "") or "").upper(),
        ie=str(profile.get("ie") or (proprio.emitente_ie if proprio else "") or ""),
        im=str(profile.get("im") or ""),
        cod_mun=_digits(profile.get("cod_mun") or (proprio.emitente_c_mun if proprio else "") or ""),
        cep=_digits(profile.get("cep") or endereco.get("cep", "")),
        endereco=str(profile.get("endereco") or endereco.get("logradouro", "") or ""),
        numero=str(profile.get("numero") or endereco.get("numero", "") or ""),
        complemento=str(profile.get("complemento") or endereco.get("complemento", "") or ""),
        bairro=str(profile.get("bairro") or endereco.get("bairro", "") or ""),
        fone=_digits(profile.get("telefone") or endereco.get("telefone", "")),
        email=str(profile.get("email") or endereco.get("email", "") or ""),
        perfil=str(profile.get("perfil") or "C").upper(),
        ind_ativ=str(profile.get("ind_ativ") or "1"),
        cod_fin=str(profile.get("cod_fin") or "0"),
        layout=str(profile.get("layout_versao") or LAYOUT_ATUAL),
        regime=str(profile.get("regime") or "simples"),
    )


def _load_efd_documents(
    client: Any,
    company_id: str,
    period_id: str,
) -> list[EfdDocument]:
    response = (
        client.from_("sped_documents")
        .select("id,source,situacao,source_situacao,payload")
        .eq("company_id", company_id)
        .eq("period_id", period_id)
        .order("dh_emi")
        .execute()
    )
    rows = maybe_data(response) or []
    documentos: list[EfdDocument] = []
    for row in rows:
        payload = row.get("payload") or {}
        parsed = ParsedDocument.from_dict(payload if isinstance(payload, dict) else {})
        documentos.append(
            EfdDocument(
                source=str(row.get("source") or ""),
                parsed=parsed,
                situacao=str(row.get("situacao") or "autorizada"),
                source_situacao=str(row.get("source_situacao") or ""),
            )
        )
    return documentos


def _next_version(client: Any, period_id: str) -> int:
    response = (
        client.from_("sped_files")
        .select("version")
        .eq("period_id", period_id)
        .order("version", desc=True)
        .limit(1)
        .execute()
    )
    rows = maybe_data(response) or []
    return (int(rows[0]["version"]) + 1) if rows else 1


def generate_run(run_id: str) -> dict[str, Any]:
    client = _client()
    run = _run(client, "sped_generation_runs", run_id)
    company_id = str(run["company_id"])
    period_id = str(run["period_id"])
    try:
        company = _company(client, company_id)
        period = _period_by_id(client, period_id)
        profile = _profile(client, company_id)

        audit = _ensure_audit_for_generation(
            client, company_id, period_id, run.get("created_by")
        )
        audit_id = str(audit["id"])
        bloqueantes = _open_findings_count(client, audit_id, "bloqueante")
        alertas_abertos = _open_findings_count(client, audit_id, "alerta")
        if bloqueantes or alertas_abertos:
            partes = []
            if bloqueantes:
                partes.append(f"{bloqueantes} bloqueante(s)")
            if alertas_abertos:
                partes.append(f"{alertas_abertos} alerta(s) aguardando confirmação")
            mensagem = (
                "Geração bloqueada: existem " + " e ".join(partes) + ". "
                "Corrija os bloqueios e confirme os alertas na aba Auditoria."
            )
            client.from_("sped_generation_runs").update(
                {
                    "status": "falhou",
                    "log": mensagem,
                    "finished_at": _now().isoformat(),
                }
            ).eq("id", run_id).execute()
            return {
                "id": run_id,
                "status": "falhou",
                "erro": mensagem,
                "audit": {
                    "id": audit_id,
                    "status": audit.get("status"),
                    "blocking": bloqueantes,
                    "open_alerts": alertas_abertos,
                },
            }

        documentos = _load_efd_documents(client, company_id, period_id)
        company_info = _company_info(company, profile, documentos)
        version = _next_version(client, period_id)
        generated = generate_efd(
            company_info,
            period,
            documentos,
            layout=str(profile.get("layout_versao") or LAYOUT_ATUAL),
            version=version,
        )
        file_payload = {
            "company_id": company_id,
            "period_id": period_id,
            "generation_run_id": run_id,
            "version": version,
            "filename": generated.filename,
            "conteudo": generated.content,
            "hash": generated.sha256,
            "status": "gerado",
            "created_by": _user_ref(run.get("created_by")),
        }
        response = client.from_("sped_files").insert(file_payload).execute()
        rows = maybe_data(response) or []
        file_row = rows[0] if rows else None
        file_id = str(file_row["id"]) if file_row else None

        storage_path = None
        if file_row:
            try:
                storage_path = (
                    f"{company_id}/sped/{period['ano']:04d}-{period['mes']:02d}/{generated.filename}"
                )
                client.storage.from_(settings.storage_bucket).upload(
                    storage_path,
                    generated.to_bytes(),
                    {"upsert": "true", "content-type": "text/plain; charset=iso-8859-1"},
                )
                client.from_("sped_files").update(
                    {"storage_path": storage_path, "updated_at": _now().isoformat()}
                ).eq("id", file_id).execute()
            except Exception as exc:  # noqa: BLE001 - o conteúdo já está no banco
                storage_path = None
                logger.warning("SPED: falha ao subir arquivo para o Storage: %s", exc)

        client.from_("sped_generation_runs").update(
            {
                "status": "concluido",
                "layout_versao": company_info.layout,
                "perfil": company_info.perfil,
                "file_id": file_id,
                "total_linhas": generated.lines,
                "totals": generated.totals,
                "warnings": generated.warnings,
                "finished_at": _now().isoformat(),
            }
        ).eq("id", run_id).execute()
        _update_period_status(
            client, period_id, "gerado", {"aberto", "normalizado", "auditado", "gerado"}
        )
        return {
            "id": run_id,
            "status": "concluido",
            "file_id": file_id,
            "filename": generated.filename,
            "version": version,
            "lines": generated.lines,
            "totals": generated.totals,
            "warnings": generated.warnings,
            "storage_path": storage_path,
            "audit": {"id": audit_id, "status": "concluido"},
        }
    except Exception as exc:  # noqa: BLE001
        logger.exception("SPED: falha na geração %s", run_id)
        client.from_("sped_generation_runs").update(
            {"status": "falhou", "log": str(exc), "finished_at": _now().isoformat()}
        ).eq("id", run_id).execute()
        return {"id": run_id, "status": "falhou", "erro": str(exc)}


def get_status(company_id: str, period_value: Any) -> dict[str, Any]:
    if not settings.sped_enabled:
        return {
            "habilitado": False,
            "mensagem": "Módulo SPED desabilitado. Defina SPED_ENABLED=true na API.",
        }
    client = _client()
    company = _company(client, company_id)
    profile = _profile(client, company_id)
    period = _period(client, company_id, period_value)
    inicio = date.fromisoformat(str(period["dt_ini"])[:10])
    fim = date.fromisoformat(str(period["dt_fin"])[:10])

    fontes = {}
    for source in _TABELAS_FONTE:
        try:
            fontes[source] = _count_source(client, source, company_id, inicio, fim)
        except Exception:  # noqa: BLE001
            fontes[source] = 0

    docs_response = (
        client.from_("sped_documents")
        .select("source,situacao")
        .eq("company_id", company_id)
        .eq("period_id", period["id"])
        .execute()
    )
    docs = maybe_data(docs_response) or []
    normalizados = {}
    for row in docs:
        source = str(row.get("source") or "")
        normalizados[source] = normalizados.get(source, 0) + 1

    def latest(table: str) -> dict[str, Any] | None:
        response = (
            client.from_(table)
            .select("*")
            .eq("company_id", company_id)
            .eq("period_id", period["id"])
            .order("started_at", desc=True)
            .limit(1)
            .execute()
        )
        rows = maybe_data(response) or []
        return rows[0] if rows else None

    latest_audit = latest("sped_audit_runs")
    if latest_audit:
        latest_audit = {
            **latest_audit,
            "open_alerts": _open_findings_count(
                client, str(latest_audit["id"]), "alerta"
            ),
        }
    latest_generation = latest("sped_generation_runs")
    latest_normalization = latest("sped_normalization_runs")
    files_response = (
        client.from_("sped_files")
        .select("id,version,filename,status,hash,storage_path,recibo,mensagem,transmitted_at,created_at,updated_at")
        .eq("company_id", company_id)
        .eq("period_id", period["id"])
        .order("version", desc=True)
        .limit(1)
        .execute()
    )
    files = maybe_data(files_response) or []

    certificado = None
    try:
        certificado = certificate_vault.info(company_id)
    except Exception:  # noqa: BLE001 - certificado é opcional para gerar o arquivo
        certificado = None

    avisos: list[str] = []
    if not profile.get("uf") or not profile.get("ie") or not profile.get("cod_mun"):
        avisos.append("Complete UF, Inscrição Estadual e código IBGE do município em Configurações.")
    if not docs:
        avisos.append("Nenhum XML normalizado neste período. Use a aba Captura.")
    if fontes.get("nfe_recebida", 0) == 0:
        avisos.append("Não há NF-e de compras (modelo 55) capturada neste período.")
    if certificado and certificado.get("valido_ate"):
        try:
            validade = datetime.fromisoformat(str(certificado["valido_ate"])[:10]).date()
            if (validade - date.today()).days <= 30:
                avisos.append(f"Certificado A1 vence em {validade:%d/%m/%Y}. Renove antes da transmissão.")
        except ValueError:
            pass
    if latest_audit and latest_audit.get("blocking"):
        avisos.append(f"Há {latest_audit['blocking']} achado(s) bloqueante(s) na última auditoria.")
    if latest_audit and latest_audit.get("open_alerts"):
        avisos.append(
            f"Há {latest_audit['open_alerts']} alerta(s) aguardando confirmação na auditoria."
        )

    return {
        "habilitado": True,
        "empresa": {
            "id": company["id"],
            "cnpj": company.get("cnpj"),
            "razao_social": company.get("razao_social"),
            "nome_exibicao": company.get("nome_exibicao"),
        },
        "periodo": period,
        "perfil": profile,
        "certificado": certificado,
        "fontes": fontes,
        "fontes_label": FONTES,
        "normalizados": normalizados,
        "total_normalizados": len(docs),
        "ultima_normalizacao": latest_normalization,
        "ultima_auditoria": latest_audit,
        "ultima_geracao": latest_generation,
        "ultimo_arquivo": files[0] if files else None,
        "avisos": avisos,
        "layout_atual": LAYOUT_ATUAL,
    }


def get_profile(company_id: str, user_id: str | None = None) -> dict[str, Any]:
    client = _client()
    _company(client, company_id)
    return _profile(client, company_id, user_id)


def save_profile(company_id: str, data: dict[str, Any], user_id: str | None = None) -> dict[str, Any]:
    client = _client()
    _company(client, company_id)
    perfil = str(data.get("perfil") or "C").upper()
    if perfil not in {"A", "B", "C"}:
        raise ValueError("Perfil deve ser A, B ou C.")
    ind_ativ = str(data.get("ind_ativ") or "1")
    if ind_ativ not in {"0", "1"}:
        raise ValueError("IND_ATIV deve ser 0 ou 1.")
    cod_fin = str(data.get("cod_fin") or "0")
    if cod_fin not in {"0", "1"}:
        raise ValueError("COD_FIN deve ser 0 ou 1.")
    layout = str(data.get("layout_versao") or LAYOUT_ATUAL)
    if layout not in {"020"}:
        raise ValueError("Leiaute suportado nesta versão: 020.")
    regime = str(data.get("regime") or "simples")
    if regime not in {"simples", "normal"}:
        raise ValueError("Regime deve ser simples ou normal.")
    uf = str(data.get("uf") or "").upper().strip()
    if uf and len(uf) != 2:
        raise ValueError("UF deve ter 2 letras.")
    cod_mun = _digits(data.get("cod_mun"))
    if cod_mun and len(cod_mun) != 7:
        raise ValueError("Código IBGE do município deve ter 7 dígitos.")
    cep = _digits(data.get("cep"))
    if cep and len(cep) != 8:
        raise ValueError("CEP deve ter 8 dígitos.")

    payload = {
        "company_id": company_id,
        "uf": uf,
        "ie": str(data.get("ie") or "").strip(),
        "im": str(data.get("im") or "").strip(),
        "cod_mun": cod_mun,
        "perfil": perfil,
        "ind_ativ": ind_ativ,
        "cod_fin": cod_fin,
        "layout_versao": layout,
        "regime": regime,
        "fantasia": str(data.get("fantasia") or "").strip(),
        "cep": cep,
        "endereco": str(data.get("endereco") or "").strip(),
        "numero": str(data.get("numero") or "").strip(),
        "complemento": str(data.get("complemento") or "").strip(),
        "bairro": str(data.get("bairro") or "").strip(),
        "telefone": _digits(data.get("telefone")),
        "email": str(data.get("email") or "").strip(),
        "responsavel_nome": str(data.get("responsavel_nome") or "").strip(),
        "responsavel_cpf": _digits(data.get("responsavel_cpf")),
        "responsavel_crc": str(data.get("responsavel_crc") or "").strip(),
        "captura_automatica": bool(data.get("captura_automatica")),
        "updated_by": _user_ref(user_id),
        "updated_at": _now().isoformat(),
    }
    response = client.from_("sped_profiles").upsert(
        payload, on_conflict="company_id"
    ).execute()
    rows = maybe_data(response) or []
    if rows:
        return rows[0]
    return _profile(client, company_id, user_id)


def list_documents(company_id: str, period_value: Any) -> list[dict[str, Any]]:
    client = _client()
    period = _period(client, company_id, period_value)
    response = (
        client.from_("sped_documents")
        .select(
            "id,source,source_id,chave,modelo,serie,numero,dh_emi,situacao,"
            "source_situacao,valor,emitente_cnpj,emitente_nome,destinatario_cnpj,"
            "destinatario_nome,storage_path,parse_error,created_at,updated_at"
        )
        .eq("company_id", company_id)
        .eq("period_id", period["id"])
        .order("dh_emi")
        .execute()
    )
    return maybe_data(response) or []


def get_document(company_id: str, document_id: str) -> dict[str, Any]:
    client = _client()
    response = (
        client.from_("sped_documents")
        .select("*")
        .eq("company_id", company_id)
        .eq("id", document_id)
        .maybe_single()
        .execute()
    )
    row = maybe_data(response)
    if not row:
        raise LookupError("Documento não encontrado.")
    items = (
        client.from_("sped_document_items")
        .select("*")
        .eq("document_id", document_id)
        .order("n_item")
        .execute()
    )
    events = (
        client.from_("sped_events")
        .select("*")
        .eq("document_id", document_id)
        .order("n_seq")
        .execute()
    )
    row["items"] = maybe_data(items) or []
    row["events"] = maybe_data(events) or []
    return row


def create_normalization_run(
    company_id: str, period_value: Any, user_id: str | None = None
) -> dict[str, Any]:
    client = _client()
    period = _period(client, company_id, period_value, user_id)
    payload = {
        "company_id": company_id,
        "period_id": period["id"],
        "status": "executando",
        "created_by": _user_ref(user_id),
    }
    response = client.from_("sped_normalization_runs").insert(payload).execute()
    rows = maybe_data(response) or []
    if not rows:
        raise RuntimeError("Não foi possível criar a execução de normalização.")
    return rows[0]


def create_audit_run(
    company_id: str, period_value: Any, user_id: str | None = None
) -> dict[str, Any]:
    client = _client()
    period = _period(client, company_id, period_value, user_id)
    return _create_audit_run(client, company_id, str(period["id"]), user_id)


def create_generation_run(
    company_id: str, period_value: Any, user_id: str | None = None
) -> dict[str, Any]:
    client = _client()
    period = _period(client, company_id, period_value, user_id)
    profile = _profile(client, company_id, user_id)
    payload = {
        "company_id": company_id,
        "period_id": period["id"],
        "status": "executando",
        "layout_versao": profile.get("layout_versao") or LAYOUT_ATUAL,
        "perfil": profile.get("perfil") or "C",
        "created_by": _user_ref(user_id),
    }
    response = client.from_("sped_generation_runs").insert(payload).execute()
    rows = maybe_data(response) or []
    if not rows:
        raise RuntimeError("Não foi possível criar a execução de geração.")
    return rows[0]


def get_run(company_id: str, table: str, run_id: str) -> dict[str, Any]:
    if table not in {
        "sped_normalization_runs",
        "sped_audit_runs",
        "sped_generation_runs",
    }:
        raise ValueError("Tipo de execução inválido.")
    client = _client()
    response = (
        client.from_(table)
        .select("*")
        .eq("company_id", company_id)
        .eq("id", run_id)
        .maybe_single()
        .execute()
    )
    row = maybe_data(response)
    if not row:
        raise LookupError("Execução não encontrada.")
    return row


def get_audit(company_id: str, period_value: Any) -> dict[str, Any]:
    client = _client()
    period = _period(client, company_id, period_value)
    response = (
        client.from_("sped_audit_runs")
        .select("*")
        .eq("company_id", company_id)
        .eq("period_id", period["id"])
        .order("started_at", desc=True)
        .limit(1)
        .execute()
    )
    rows = maybe_data(response) or []
    if not rows:
        return {"run": None, "findings": []}
    run = rows[0]
    findings = (
        client.from_("sped_findings")
        .select("*")
        .eq("run_id", run["id"])
        .order("code")
        .execute()
    )
    rows = maybe_data(findings) or []
    ordem = {"bloqueante": 0, "alerta": 1, "informativo": 2}
    rows.sort(key=lambda item: (ordem.get(str(item.get("severity")), 9), str(item.get("code") or "")))
    return {"run": run, "findings": rows}


def resolve_finding(
    company_id: str,
    finding_id: str,
    status: str,
    user_id: str | None = None,
) -> dict[str, Any]:
    if status not in {"confirmado", "ignorado"}:
        raise ValueError("Status deve ser confirmado ou ignorado.")
    client = _client()
    response = (
        client.from_("sped_findings")
        .select("*")
        .eq("company_id", company_id)
        .eq("id", finding_id)
        .maybe_single()
        .execute()
    )
    row = maybe_data(response)
    if not row:
        raise LookupError("Achado não encontrado.")
    if row.get("severity") == "bloqueante":
        raise ValueError(
            "Achado bloqueante não pode ser confirmado/ignorado. Corrija a origem e audite novamente."
        )
    client.from_("sped_findings").update(
        {
            "status": status,
            "resolved_by": _user_ref(user_id),
            "resolved_at": _now().isoformat(),
        }
    ).eq("id", finding_id).execute()
    return {**row, "status": status}


def list_files(company_id: str, period_value: Any) -> list[dict[str, Any]]:
    client = _client()
    period = _period(client, company_id, period_value)
    response = (
        client.from_("sped_files")
        .select(
            "id,version,filename,status,hash,storage_path,recibo,mensagem,"
            "transmitted_at,created_at,updated_at"
        )
        .eq("company_id", company_id)
        .eq("period_id", period["id"])
        .order("version", desc=True)
        .execute()
    )
    return maybe_data(response) or []


def get_file_content(company_id: str, file_id: str) -> dict[str, Any]:
    client = _client()
    response = (
        client.from_("sped_files")
        .select("id,filename,conteudo,hash,status,storage_path")
        .eq("company_id", company_id)
        .eq("id", file_id)
        .maybe_single()
        .execute()
    )
    row = maybe_data(response)
    if not row:
        raise LookupError("Arquivo não encontrado.")
    if not row.get("conteudo") and row.get("storage_path"):
        dados = _storage_download(client, str(row["storage_path"]))
        if dados:
            row["conteudo"] = dados.decode("iso-8859-1", errors="replace")
    return row


def update_file_status(
    company_id: str,
    file_id: str,
    status: str,
    recibo: str | None = None,
    mensagem: str | None = None,
    user_id: str | None = None,
) -> dict[str, Any]:
    if status not in STATUS_ARQUIVO:
        raise ValueError("Status de arquivo inválido.")
    client = _client()
    response = (
        client.from_("sped_files")
        .select("id,period_id,version")
        .eq("company_id", company_id)
        .eq("id", file_id)
        .maybe_single()
        .execute()
    )
    row = maybe_data(response)
    if not row:
        raise LookupError("Arquivo não encontrado.")
    if status == "transmitido":
        latest_audit = _latest_run_row(
            client, "sped_audit_runs", company_id, str(row["period_id"])
        )
        if latest_audit and (
            int(latest_audit.get("blocking") or 0) > 0
            or _open_findings_count(client, str(latest_audit["id"]), "bloqueante") > 0
        ):
            raise ValueError(
                "Não é possível registrar transmissão com achados bloqueantes em aberto. "
                "Corrija a origem e audite novamente."
            )
    transmitted_at = _now().isoformat() if status == "transmitido" else None
    client.from_("sped_files").update(
        {
            "status": status,
            "recibo": recibo,
            "mensagem": mensagem,
            "transmitted_at": transmitted_at,
            "updated_at": _now().isoformat(),
        }
    ).eq("id", file_id).execute()
    if status in {"validado", "transmitido", "rejeitado"}:
        client.from_("sped_transmissions").insert(
            {
                "file_id": file_id,
                "company_id": company_id,
                "status": status,
                "recibo": recibo,
                "mensagem": mensagem,
                "user_id": _user_ref(user_id),
            }
        ).execute()
    period_status = {
        "validado": "validado",
        "transmitido": "transmitido",
        "rejeitado": "gerado",
    }.get(status)
    if period_status:
        _update_period_status(
            client,
            str(row["period_id"]),
            period_status,
            {"gerado", "validado", "transmitido", "auditado"},
        )
    return {
        "id": file_id,
        "status": status,
        "recibo": recibo,
        "mensagem": mensagem,
        "transmitted_at": transmitted_at,
    }
