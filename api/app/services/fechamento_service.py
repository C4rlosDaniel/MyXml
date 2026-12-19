from __future__ import annotations

import heapq
import io
import os
import re
import unicodedata
from datetime import datetime, timedelta
from typing import Iterator
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.config import settings
from app.services import danfe_service
from app.services.access import allowed_company_ids
from app.services.document_index_schema import tem_colunas_papeis

TZ = ZoneInfo("America/Sao_Paulo")
RETENCAO_DIAS = int(os.getenv("FECHAMENTO_RETENCAO_DIAS", "100"))
MAX_EMPRESAS = int(os.getenv("FECHAMENTO_MAX_EMPRESAS", "5"))
MAX_DOCS = int(os.getenv("FECHAMENTO_MAX_DOCS", "2000"))
MAX_DOCS_COM_PDF = int(os.getenv("FECHAMENTO_MAX_DOCS_COM_PDF", "200"))
MAX_LINHAS_RELATORIO = int(os.getenv("FECHAMENTO_MAX_LINHAS_RELATORIO", "20000"))
MAX_LINHAS_PDF = int(os.getenv("FECHAMENTO_MAX_LINHAS_PDF", "5000"))
TAMANHO_PARTE = max(int(os.getenv("FECHAMENTO_TAMANHO_PARTE", "500")), 1)
PAGE_SIZE = 300

TIPOS_CATEGORIAS: dict[str, set[str]] = {
    "nfe": {"recebidas", "emitidas", "transportadas"},
    "nfse": {"recebidas", "emitidas"},
    "nfce": {"recebidas", "emitidas", "transportadas"},
}
TIPO_LABEL = {"nfe": "NFe", "nfse": "NFSe", "nfce": "NFCe"}
CAT_LABEL = {"recebidas": "Recebidas", "emitidas": "Emitidas", "transportadas": "Transportadas"}

# Colunas por tipo (variam conforme a escolha do usuário; alinhadas ao padrão do modelo/sistema)
COLUNAS_POR_TIPO: dict[str, list[tuple[str, str]]] = {
    "nfe": [
        ("tipo", "Tipo"),
        ("chave", "Chave de acesso"),
        ("numero", "Número"),
        ("serie", "Série"),
        ("emitente_nome", "Nome/Razão Social Emitente"),
        ("emitente_cnpj", "CNPJ Emitente"),
        ("destinatario_nome", "Nome/Razão Social Destinatário"),
        ("destinatario_cnpj", "CNPJ Destinatário"),
        ("emissao", "Emissão"),
        ("valor", "Valor"),
        ("situacao", "Status"),
        ("origem", "Origem"),
        ("cfops", "CFOP"),
        ("finalidade", "Finalidade"),
        ("documento_nivel", "Nível"),
    ],
    "nfce": [
        ("tipo", "Tipo"),
        ("chave", "Chave de acesso"),
        ("numero", "Número"),
        ("serie", "Série"),
        ("emitente_nome", "Nome/Razão Social Emitente"),
        ("emitente_cnpj", "CNPJ Emitente"),
        ("destinatario_nome", "Nome/Razão Social Destinatário"),
        ("destinatario_cnpj", "CNPJ/CPF Destinatário"),
        ("emissao", "Emissão"),
        ("valor", "Valor"),
        ("situacao", "Status"),
        ("origem", "Origem"),
    ],
    "nfse": [
        ("tipo", "Tipo"),
        ("chave", "Chave/ID"),
        ("numero", "Número"),
        ("emitente_nome", "Nome Prestador"),
        ("emitente_cnpj", "CNPJ Prestador"),
        ("destinatario_nome", "Nome Tomador"),
        ("destinatario_cnpj", "CNPJ/CPF Tomador"),
        ("emissao", "Emissão"),
        ("valor", "Valor"),
        ("situacao", "Status"),
        ("origem", "Origem"),
    ],
}

COLUNAS_COMUNS_INICIO = [("empresa", "Empresa"), ("cnpj_empresa", "CNPJ Empresa"), ("categoria", "Categoria")]
COLUNAS_COMUNS_FIM = [("arquivo", "Arquivo"), ("pdf", "PDF")]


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


def _safe_excel(valor: object) -> object:
    if isinstance(valor, str):
        s = valor.strip()
        if s.startswith(("=", "+", "-", "@", "\t", "\r")):
            return "'" + s
        return s
    return valor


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
    parte = None
    parte_in = payload.get("parte")
    if parte_in is not None:
        if not isinstance(parte_in, dict):
            raise HTTPException(status_code=422, detail="Parte inválida.")
        p_tipo = str(parte_in.get("tipo") or "").strip().lower()
        p_categoria = str(parte_in.get("categoria") or "").strip().lower()
        try:
            p_numero = int(parte_in.get("numero") or 0)
        except (TypeError, ValueError):
            p_numero = 0
        if p_tipo not in TIPOS_CATEGORIAS or p_categoria not in TIPOS_CATEGORIAS[p_tipo]:
            raise HTTPException(status_code=422, detail="Tipo ou categoria de documento inválido.")
        if p_numero < 1:
            raise HTTPException(status_code=422, detail="Número da parte inválido.")
        if not any(t["tipo"] == p_tipo and t["categoria"] == p_categoria for t in tipos):
            raise HTTPException(status_code=422, detail="A parte solicitada não pertence aos tipos selecionados.")
        parte = {"tipo": p_tipo, "categoria": p_categoria, "numero": p_numero}
    return {
        "ano": ano, "mes": mes, "inicio": inicio, "fim": fim, "corte": corte,
        "fora_retencao": fora_retencao, "empresas": empresas, "tipos": tipos,
        "parte": parte,
        "incluir_pdf": bool(payload.get("incluir_pdf")),
        "incluir_relatorio_pdf": bool(payload.get("incluir_relatorio_pdf", True)),
    }


def empresa_apta(client, company_id: str, user_id: str) -> tuple[bool, str | None]:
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
        if not cnpj:
            return False
        if categoria == "emitidas":
            return emit == cnpj
        if categoria == "recebidas":
            return dest == cnpj and emit != cnpj
        return False

    if tipo == "nfce":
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
        "storage_path", "xml_disponivel", "documento_nivel", "origem", "cfops", "finalidade",
    ]
    try:
        has_aba = tem_colunas_papeis(client) if client is not None else False
    except TypeError:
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


def iter_documentos_empresas(
    client,
    empresas: list[dict],
    inicio: datetime,
    fim: datetime,
    tipo: str,
    categoria: str,
) -> Iterator[tuple[str, str, dict, dict]]:
    """Itera documentos do grupo (tipo/categoria) entre empresas em ordem de emissão."""
    streams = []
    for empresa in empresas:
        company_id = str(empresa.get("id"))
        cnpj = str(empresa.get("cnpj") or "")

        def _gerar(empresa=empresa, company_id=company_id, cnpj=cnpj):
            for row in iter_documentos(client, company_id, cnpj, inicio, fim, tipo, categoria):
                yield (str(row.get("emitida_em") or ""), str(row.get("id") or ""), empresa, row)

        streams.append(_gerar())
    yield from heapq.merge(*streams, key=lambda item: (item[0], item[1]))


def _dia_emissao(row: dict) -> int | None:
    valor = row.get("emitida_em")
    if not valor:
        return None
    try:
        dt = datetime.fromisoformat(str(valor).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=TZ)
        return dt.astimezone(TZ).day
    except (TypeError, ValueError):
        return None


def calcular_resumo_e_partes(
    client,
    empresas: list[dict],
    inicio: datetime,
    fim: datetime,
    tipos: list[dict[str, str]],
) -> dict:
    """Calcula resumo por empresa e divide cada tipo/categoria em partes de TAMANHO_PARTE."""
    stats: dict[tuple[str, str, str], dict[str, int]] = {}
    for empresa in empresas:
        cid = str(empresa.get("id"))
        for item in tipos:
            stats[(cid, item["tipo"], item["categoria"])] = {"total": 0, "com_arquivos": 0}

    partes: list[dict] = []
    for item in tipos:
        tipo = item["tipo"]
        categoria = item["categoria"]
        parte_atual: dict | None = None
        partes_do_grupo = 0
        for _emissao, _id, empresa, row in iter_documentos_empresas(client, empresas, inicio, fim, tipo, categoria):
            cid = str(empresa.get("id"))
            st = stats[(cid, tipo, categoria)]
            st["total"] += 1
            if row.get("xml_disponivel") and row.get("storage_path"):
                st["com_arquivos"] += 1
            if parte_atual is None or parte_atual["total"] >= TAMANHO_PARTE:
                partes_do_grupo += 1
                parte_atual = {
                    "tipo": tipo,
                    "tipo_label": TIPO_LABEL[tipo],
                    "categoria": categoria,
                    "categoria_label": CAT_LABEL[categoria],
                    "numero": partes_do_grupo,
                    "rotulo": f"Parte {partes_do_grupo}",
                    "total": 0,
                    "dias": [],
                }
                partes.append(parte_atual)
            parte_atual["total"] += 1
            dia = _dia_emissao(row)
            if dia is not None and dia not in parte_atual["dias"]:
                parte_atual["dias"].append(dia)

    for parte in partes:
        parte["dias"].sort()

    resumo_empresas: list[dict] = []
    total_docs = 0
    total_com_arquivos = 0
    for empresa in empresas:
        cid = str(empresa.get("id"))
        grupos = []
        emp_total = 0
        emp_com = 0
        for item in tipos:
            st = stats[(cid, item["tipo"], item["categoria"])]
            grupos.append({
                "tipo": item["tipo"],
                "tipo_label": TIPO_LABEL[item["tipo"]],
                "categoria": item["categoria"],
                "categoria_label": CAT_LABEL[item["categoria"]],
                "total": st["total"],
                "com_arquivos": st["com_arquivos"],
                "somente_metadados": st["total"] - st["com_arquivos"],
            })
            emp_total += st["total"]
            emp_com += st["com_arquivos"]
        resumo_empresas.append({
            "company_id": cid,
            "empresa": str(empresa.get("nome_exibicao") or empresa.get("razao_social") or ""),
            "cnpj": str(empresa.get("cnpj") or ""),
            "grupos": grupos,
            "total": emp_total,
            "com_arquivos": emp_com,
            "somente_metadados": emp_total - emp_com,
        })
        total_docs += emp_total
        total_com_arquivos += emp_com

    return {
        "empresas": resumo_empresas,
        "partes": partes,
        "total": total_docs,
        "total_com_arquivos": total_com_arquivos,
        "total_somente_metadados": total_docs - total_com_arquivos,
    }


def selecionar_partes_grupo(
    client,
    empresas: list[dict],
    inicio: datetime,
    fim: datetime,
    tipo: str,
    categoria: str,
    numero: int,
    tamanho: int | None = None,
) -> list[tuple[dict, dict]]:
    """Retorna os documentos de uma parte (1-based) do grupo tipo/categoria."""
    tam = TAMANHO_PARTE if tamanho is None else max(int(tamanho), 1)
    inicio_idx = (max(int(numero), 1) - 1) * tam
    fim_idx = inicio_idx + tam
    selecionados: list[tuple[dict, dict]] = []
    for idx, (_emissao, _id, empresa, row) in enumerate(
        iter_documentos_empresas(client, empresas, inicio, fim, tipo, categoria)
    ):
        if idx < inicio_idx:
            continue
        if idx >= fim_idx:
            break
        selecionados.append((empresa, row))
    return selecionados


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


def _fmt_data(valor: object) -> str:
    if not valor:
        return ""
    s = str(valor)
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt.astimezone(TZ).strftime("%d/%m/%Y %H:%M")
    except Exception:
        return s


def _valor_row(row: dict, key: str, *, tipo: str, categoria: str, empresa: str, cnpj_empresa: str, arquivo: str, pdf: str) -> object:
    if key == "empresa":
        return empresa
    if key == "cnpj_empresa":
        return cnpj_empresa
    if key == "categoria":
        return CAT_LABEL.get(categoria, categoria)
    if key == "tipo":
        return TIPO_LABEL.get(tipo, tipo)
    if key == "chave":
        return str(row.get("document_key") or "")
    if key == "emissao":
        return _fmt_data(row.get("emitida_em"))
    if key == "valor":
        v = row.get("valor")
        try:
            return float(v) if v is not None and v != "" else ""
        except Exception:
            return str(v or "")
    if key == "cfops":
        cfops = row.get("cfops")
        if isinstance(cfops, list):
            return ", ".join(str(c) for c in cfops if c)
        return str(cfops or "")
    if key == "arquivo":
        return arquivo
    if key == "pdf":
        return pdf
    return row.get(key) or ""


def montar_relatorio_xlsx(grupos: list[dict]) -> bytes:
    """Monta XLSX com colunas por tipo selecionado (NF-e/NFC-e/NFS-e) + formatação laranja/branca."""
    wb = Workbook()
    wb.remove(wb.active)

    header_fill = PatternFill("solid", fgColor="F26522")  # laranja do sistema
    header_font = Font(color="FFFFFF", bold=True)
    header_align = Alignment(horizontal="center", vertical="center", wrap_text=True)
    body_align = Alignment(vertical="top", wrap_text=False)
    thin = Side(style="thin", color="D9D9D9")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    alt_fill = PatternFill("solid", fgColor="FFF7F2")

    por_tipo: dict[str, list[dict]] = {}
    for item in grupos:
        por_tipo.setdefault(item["tipo"], []).append(item)

    for tipo in ["nfe", "nfce", "nfse"]:
        itens = por_tipo.get(tipo) or []
        if not itens:
            continue
        ws = wb.create_sheet(title=TIPO_LABEL.get(tipo, tipo)[:31])
        colunas = COLUNAS_COMUNS_INICIO + COLUNAS_POR_TIPO.get(tipo, COLUNAS_POR_TIPO["nfe"]) + COLUNAS_COMUNS_FIM
        headers = [label for _, label in colunas]
        ws.append(headers)
        for col_idx, _h in enumerate(headers, start=1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = header_align
            cell.border = border

        row_num = 2
        for item in itens:
            row = item["row"]
            vals = []
            for key, _label in colunas:
                vals.append(_safe_excel(_valor_row(
                    row, key,
                    tipo=tipo,
                    categoria=item["categoria"],
                    empresa=item["empresa"],
                    cnpj_empresa=item["cnpj_empresa"],
                    arquivo=item["arquivo"],
                    pdf=item["pdf"],
                )))
            ws.append(vals)
            for col_idx, val in enumerate(vals, start=1):
                cell = ws.cell(row=row_num, column=col_idx)
                cell.border = border
                cell.alignment = body_align
                if row_num % 2 == 0:
                    cell.fill = alt_fill
                if colunas[col_idx - 1][0] == "valor" and isinstance(val, (int, float)):
                    cell.number_format = "#,##0.00"
            row_num += 1

        for col_idx, (key, label) in enumerate(colunas, start=1):
            width = min(max(len(label) + 2, 12), 42)
            if key in {"chave", "emitente_nome", "destinatario_nome", "empresa"}:
                width = min(max(width, 28), 48)
            ws.column_dimensions[get_column_letter(col_idx)].width = width
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(colunas))}{max(row_num - 1, 1)}"

    if not wb.sheetnames:
        ws = wb.create_sheet("Relatório")
        ws.append(["Sem documentos no período selecionado."])

    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


def montar_nome_zip(ano: int, mes: int, empresas: list[dict], parte: dict | None = None) -> str:
    sufixo = "multiplas-empresas"
    if len(empresas) == 1:
        e = empresas[0]
        sufixo = safe_name(e.get("nome_exibicao") or e.get("razao_social") or e.get("cnpj") or "empresa")
    if parte:
        rotulo_tipo = TIPO_LABEL.get(str(parte.get("tipo") or ""), str(parte.get("tipo") or ""))
        rotulo_cat = CAT_LABEL.get(str(parte.get("categoria") or ""), str(parte.get("categoria") or ""))
        sufixo = f"{sufixo}_{rotulo_tipo}_{rotulo_cat}_parte{int(parte.get('numero') or 1)}"
    return f"fechamento_{ano:04d}-{mes:02d}_{sufixo}.zip"
