from __future__ import annotations

import csv
import io
import os
import re
import unicodedata
import zipfile
from datetime import datetime, timedelta
from typing import Iterator
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from app.config import settings
from app.services import danfe_service
from app.services.document_index_schema import tem_colunas_papeis

TZ = ZoneInfo("America/Sao_Paulo")
RETENCAO_DIAS = int(os.getenv("FECHAMENTO_RETENCAO_DIAS", "100"))
MAX_EMPRESAS = int(os.getenv("FECHAMENTO_MAX_EMPRESAS", "5"))
MAX_DOCS = int(os.getenv("FECHAMENTO_MAX_DOCS", "2000"))
MAX_DOCS_COM_PDF = int(os.getenv("FECHAMENTO_MAX_DOCS_COM_PDF", "200"))
MAX_LINHAS_RELATORIO = int(os.getenv("FECHAMENTO_MAX_LINHAS_RELATORIO", "20000"))
PAGE_SIZE = 300

TIPOS_CATEGORIAS: dict[str, set[str]] = {
    "nfe": {"recebidas", "emitidas", "transportadas"},
    "nfse": {"recebidas", "emitidas"},
    "nfce": {"recebidas", "emitidas", "transportadas"},
}
TIPO_LABEL = {"nfe": "NFe", "nfse": "NFSe", "nfce": "NFCe"}
CAT_LABEL = {"recebidas": "Recebidas", "emitidas": "Emitidas", "transportadas": "Transportadas"}


def guard_mock() -> None:
    if settings.mock_mode:
        raise HTTPException(status_code=501, detail="Configure o Supabase para usar este endpoint.")


def norm_cnpj(valor: object) -> str:
    return re.sub(r"\D", "", str(valor or ""))


def safe_name(valor: object, fallback: str = "item") -> str:
    txt = unicodedata.normalize("NFKD", str(valor or "")).encode("ascii", "ignore").decode("ascii")
    txt = re.sub(r'[\\/:*?"<>|]+', " ", txt)
    txt = re.sub(r"\s+", " ", txt).strip().strip(".")
    return (txt or fallback)[:120]


def csv_cell(valor: object) -> str:
    texto = "" if valor is None else str(valor)
    if texto.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + texto
    return texto


def periodo_mes(ano: int, mes: int) -> tuple[datetime, datetime, datetime, bool]:
    if mes < 1 or mes > 12:
        raise HTTPException(status_code=422, detail="Mês inválido.")
    agora = datetime.now(TZ)
    if ano < 2000 or ano > agora.year + 1:
        raise HTTPException(status_code=422, detail="Ano inválido.")
    inicio = datetime(ano, mes, 1, tzinfo=TZ)
    fim = datetime(ano + (1 if mes == 12 else 0), 1 if mes == 12 else mes + 1, 1, tzinfo=TZ)
    mes_atual = datetime(agora.year, agora.month, 1, tzinfo=TZ)
    if inicio > mes_atual:
        raise HTTPException(status_code=422, detail="Não é possível gerar fechamento de mês futuro.")
    corte = agora - timedelta(days=RETENCAO_DIAS)
    fora_retencao = fim <= corte
    return inicio, fim, corte, fora_retencao


def validar_payload(payload: dict) -> dict:
    ano = int(payload.get("ano") or 0)
    mes = int(payload.get("mes") or 0)
    inicio, fim, corte, fora_retencao = periodo_mes(ano, mes)
    empresas = payload.get("empresas") or []
    if not isinstance(empresas, list) or not empresas:
        raise HTTPException(status_code=422, detail="Selecione ao menos uma empresa.")
    empresas = list(dict.fromkeys([str(e).strip() for e in empresas if str(e).strip()]))
    if len(empresas) > MAX_EMPRESAS:
        raise HTTPException(status_code=422, detail=f"Selecione no máximo {MAX_EMPRESAS} empresas por fechamento.")

    tipos_in = payload.get("tipos") or []
    if not isinstance(tipos_in, list) or not tipos_in:
        raise HTTPException(status_code=422, detail="Selecione ao menos um tipo de documento.")
    tipos: list[dict[str, str]] = []
    vistos: set[tuple[str, str]] = set()
    for item in tipos_in:
        if not isinstance(item, dict):
            continue
        tipo = str(item.get("tipo") or "").strip().lower()
        categoria = str(item.get("categoria") or "").strip().lower()
        if tipo not in TIPOS_CATEGORIAS or categoria not in TIPOS_CATEGORIAS[tipo]:
            raise HTTPException(status_code=422, detail="Tipo ou categoria de documento inválido.")
        k = (tipo, categoria)
        if k in vistos:
            continue
        vistos.add(k)
        tipos.append({"tipo": tipo, "categoria": categoria})
    if not tipos:
        raise HTTPException(status_code=422, detail="Selecione ao menos um tipo de documento.")
    return {
        "ano": ano, "mes": mes, "inicio": inicio, "fim": fim, "corte": corte,
        "fora_retencao": fora_retencao, "empresas": empresas, "tipos": tipos,
        "incluir_pdf": bool(payload.get("incluir_pdf")),
    }


def empresa_apta(client, company_id: str, user_id: str) -> tuple[bool, str | None]:
    # Critério: certificado A1 vinculado à empresa + >=1 agendamento de Busca automática ATIVO
    # (enabled=true) do próprio usuário para a empresa.
    # NÃO usa pause_reason, estado do agendamento além de enabled, última sync, throttle/cStat 656.
    cert = (
        client.from_("company_certificates").select("company_id").eq("company_id", company_id).limit(1).execute().data or []
    )
    if not cert:
        return False, None
    ag = (
        client.from_("document_sync_schedules")
        .select("last_run_at")
        .eq("company_id", company_id)
        .eq("owner_user_id", user_id)
        .eq("enabled", True)
        .order("last_run_at", desc=True)
        .limit(1)
        .execute()
        .data
        or []
    )
    if not ag:
        return False, None
    return True, (ag[0] or {}).get("last_run_at")  # informativo


def listar_empresas_usuario(client, user: dict) -> list[dict]:
    ids = allowed_company_ids(user, client)
    q = client.from_("companies").select("id, cnpj, razao_social, nome_exibicao").order("razao_social")
    if ids is not None:
        if not ids:
            return []
        q = q.in_("id", ids)
    empresas = q.execute().data or []
    out = []
    for e in empresas:
        company_id = str(e.get("id"))
        apta, ultima = empresa_apta(client, company_id, str(user.get("id")))
        out.append({
            "id": company_id,
            "cnpj": str(e.get("cnpj") or ""),
            "razao_social": str(e.get("razao_social") or ""),
            "nome_exibicao": str(e.get("nome_exibicao") or e.get("razao_social") or ""),
            "busca_automatica_ativa": apta,
            "ultima_sincronizacao": ultima,
        })
    return out


def _doc_type_for(tipo: str, categoria: str) -> list[str]:
    if tipo == "nfe":
        return ["nfe_emitida"] if categoria == "emitidas" else ["nfe_recebida"]
    if tipo == "nfse":
        return ["nfse"]
    if tipo == "nfce":
        return ["nfce"]
    return []


def _categoria_bate(tipo: str, categoria: str, row: dict, company_cnpj: str) -> bool:
    dt = str(row.get("document_type") or "")
    aba = str(row.get("aba") or "").strip().lower()
    emit = norm_cnpj(row.get("emitente_cnpj"))
    dest = norm_cnpj(row.get("destinatario_cnpj"))
    cnpj = norm_cnpj(company_cnpj)

    if tipo == "nfe":
        if categoria == "emitidas":
            return dt == "nfe_emitida"
        if categoria == "recebidas":
            return dt == "nfe_recebida" and aba in {"", "recebida"}
        if categoria == "transportadas":
            return dt == "nfe_recebida" and aba == "transporte"
        return False

    if tipo == "nfse":
        # NFS-e: classifica por CNPJ prestador/tomador. Sem CNPJ da empresa não classifica com segurança.
        if not cnpj:
            return False
        if categoria == "emitidas":
            return emit == cnpj
        if categoria == "recebidas":
            return dest == cnpj and emit != cnpj
        return False

    if tipo == "nfce":
        # Opções NFC-e expostas (não omitir). Classificação por CNPJ quando houver; sem emitente conhecido assume emitida.
        if categoria == "emitidas":
            return (not emit) or (not cnpj) or (emit == cnpj)
        if categoria == "recebidas":
            return bool(cnpj and dest == cnpj and emit and emit != cnpj)
        if categoria == "transportadas":
            return aba == "transporte"
        return False
    return False


def _base_select(client=None) -> str:
    cols = [
        "id", "company_id", "document_type", "document_key", "numero", "serie", "emitida_em",
        "valor", "situacao", "emitente_cnpj", "emitente_nome", "destinatario_cnpj", "destinatario_nome",
        "storage_path", "xml_disponivel", "documento_nivel", "origem",
    ]
    try:
        has_aba = tem_colunas_papeis(client) if client is not None else False
    except TypeError:
        # assinatura sem client
        has_aba = tem_colunas_papeis()
    if has_aba:
        cols.append("aba")
    return ",".join(cols)


def iter_documentos(client, company_id: str, company_cnpj: str, inicio: datetime, fim: datetime, tipo: str, categoria: str) -> Iterator[dict]:
    offset = 0
    select = _base_select(client)
    tipos_db = _doc_type_for(tipo, categoria)
    while True:
        q = (
            client.from_("document_index")
            .select(select)
            .eq("company_id", company_id)
            .in_("document_type", tipos_db)
            .gte("emitida_em", inicio.isoformat())
            .lt("emitida_em", fim.isoformat())
            .order("emitida_em", desc=False)
            .order("id", desc=False)
            .range(offset, offset + PAGE_SIZE - 1)
        )
        rows = q.execute().data or []
        if not rows:
            break
        for row in rows:
            if _categoria_bate(tipo, categoria, row, company_cnpj):
                yield row
        if len(rows) < PAGE_SIZE:
            break
        offset += PAGE_SIZE


def contar_resumo(client, company: dict, inicio: datetime, fim: datetime, tipos: list[dict[str, str]]) -> dict:
    company_id = str(company["id"])
    cnpj = str(company.get("cnpj") or "")
    grupos = []
    total_docs = 0
    total_arquivos = 0
    total_sem_xml = 0
    for item in tipos:
        tipo = item["tipo"]
        categoria = item["categoria"]
        com_arquivos = 0
        somente_metadados = 0
        total = 0
        for row in iter_documentos(client, company_id, cnpj, inicio, fim, tipo, categoria):
            total += 1
            if row.get("xml_disponivel") and row.get("storage_path"):
                com_arquivos += 1
            else:
                somente_metadados += 1
        grupos.append({
            "tipo": tipo,
            "tipo_label": TIPO_LABEL[tipo],
            "categoria": categoria,
            "categoria_label": CAT_LABEL[categoria],
            "total": total,
            "com_arquivos": com_arquivos,
            "somente_metadados": somente_metadados,
        })
        total_docs += total
        total_arquivos += com_arquivos
        total_sem_xml += somente_metadados
    return {
        "company_id": company_id,
        "empresa": str(company.get("nome_exibicao") or company.get("razao_social") or ""),
        "cnpj": cnpj,
        "grupos": grupos,
        "total": total_docs,
        "com_arquivos": total_arquivos,
        "somente_metadados": total_sem_xml,
    }


def status_arquivo(row: dict) -> str:
    nivel = str(row.get("documento_nivel") or "").lower()
    sit = str(row.get("situacao") or "").lower()
    tem_xml = bool(row.get("xml_disponivel") and row.get("storage_path"))
    if sit and sit not in {"autorizada", "autorizado", "normal", ""} and nivel == "resumo":
        return "Não autorizado"
    if nivel == "resumo" and not tem_xml:
        return "Resumo"
    if tem_xml:
        return "XML disponível"
    if nivel == "resumo":
        return "Resumo"
    return "Somente metadados (retenção)"


def nome_arquivo_doc(row: dict) -> str:
    chave = str(row.get("document_key") or row.get("chave") or row.get("id") or "documento").strip()
    chave = re.sub(r"[^A-Za-z0-9_-]", "", chave) or str(row.get("id") or "documento")
    return chave


def baixar_xml(storage, path: str) -> bytes:
    data = storage.download(path)
    return bytes(data)


def gerar_pdf_bytes(xml_bytes: bytes, document_type: str) -> bytes:
    modelo = "65" if document_type == "nfce" else "55"
    return danfe_service.gerar_pdf(xml_bytes, modelo)


def csv_bytes(rows: list[dict[str, object]]) -> bytes:
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=[
        "empresa", "cnpj", "tipo", "categoria", "chave", "numero", "emissao", "valor",
        "emitente_destinatario", "situacao", "arquivo", "pdf",
    ], delimiter=";", lineterminator="\r\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: csv_cell(v) for k, v in row.items()})
    return ("\ufeff" + out.getvalue()).encode("utf-8")


def montar_nome_zip(ano: int, mes: int, empresas: list[dict]) -> str:
    sufixo = "multiplas-empresas"
    if len(empresas) == 1:
        e = empresas[0]
        sufixo = safe_name(e.get("nome_exibicao") or e.get("razao_social") or e.get("cnpj") or "empresa")
    return f"fechamento_{ano:04d}-{mes:02d}_{sufixo}.zip"
