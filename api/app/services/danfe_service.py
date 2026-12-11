"""Geração local de DANFE/DANFCE/DANFSe a partir do XML autorizado armazenado.

Nenhuma chamada à SEFAZ. Nenhum PDF é gravado no banco nem no Storage.
O QR Code e a URL de consulta vêm de ``infNFeSupl`` do próprio XML.
"""

from __future__ import annotations

import io
import re
from typing import Any

from lxml import etree

from app.config import settings
from app.services import certificate_vault  # noqa: F401 - mantém padrão de import
from app.services.supabase_client import get_supabase_admin, maybe_data

TIPOS_CO_XML = {"nfce", "nfe_recebida", "nfe_emitida", "nfse"}
LIMITE_LOTE = 50
NS = {
    "nfe": "http://www.portalfiscal.inf.br/nfe",
    "nfse": "http://www.portalfiscal.inf.br/nfse",
}


class DanfeIndisponivel(Exception):
    """Erro classificado para o usuário, com mensagem em português."""

    def __init__(self, mensagem: str, classe: str = "indisponivel") -> None:
        super().__init__(mensagem)
        self.classe = classe


def _local(elemento: etree._Element | None, tag: str) -> str:
    if elemento is None:
        return ""
    for no in elemento.iter():
        if isinstance(no.tag, str) and etree.QName(no).localname.lower() == tag.lower():
            texto = "".join(no.itertext()).strip()
            if texto:
                return texto
    return ""


def localizar_documento(company_id: str, document_type: str, document_key: str) -> dict | None:
    client = get_supabase_admin()
    tabela = "document_index"
    linha = maybe_data(
        client.from_(tabela)
        .select("company_id,document_type,document_key,storage_path,xml_disponivel,documento_nivel,valor,situacao,emitida_em,numero,serie")
        .eq("company_id", company_id)
        .eq("document_type", document_type)
        .eq("document_key", document_key)
        .maybe_single()
        .execute()
    )
    if linha:
        return linha
    # Fallback legado para tabelas de origem.
    tabelas = {
        "nfce": "notes",
        "nfe_recebida": "nfe_notes",
        "nfe_emitida": "nfe_emitidas_notes",
        "nfse": "nfse_notes",
    }
    nome = tabelas.get(document_type)
    if not nome:
        return None
    consulta = (
        client.from_(nome)
        .select("*")
        .eq("company_id", company_id)
        .eq("chave", document_key)
        .maybe_single()
        .execute()
    )
    row = maybe_data(consulta)
    if row or document_type != "nfse" or not document_key.isdigit():
        return row
    return maybe_data(
        client.from_("nfse_notes")
        .select("*")
        .eq("company_id", company_id)
        .eq("nsu", int(document_key))
        .maybe_single()
        .execute()
    )


def carregar_xml(doc: dict | None, documento_nivel: str | None = None) -> bytes:
    if not doc:
        raise DanfeIndisponivel("Documento não encontrado para esta empresa.", "nao_encontrado")
    nivel = str(documento_nivel or doc.get("documento_nivel") or "completo")
    if nivel == "resumo":
        raise DanfeIndisponivel(
            "DANFE indisponível: nota em resumo, sem XML completo.", "resumo"
        )
    caminho = doc.get("storage_path")
    if not caminho or doc.get("xml_disponivel") is False:
        raise DanfeIndisponivel(
            "DANFE indisponível: XML não armazenado (retenção de 100 dias ou resumo).",
            "xml_ausente",
        )
    try:
        conteudo = get_supabase_admin().storage.from_(settings.storage_bucket).download(str(caminho))
    except Exception as exc:  # noqa: BLE001
        raise DanfeIndisponivel(
            "DANFE indisponível: não foi possível localizar o XML armazenado.",
            "xml_ausente",
        ) from exc
    return bytes(conteudo)


def validar_autorizado(conteudo: bytes) -> dict:
    try:
        raiz = etree.fromstring(conteudo)
    except Exception as exc:  # noqa: BLE001
        raise DanfeIndisponivel("O XML armazenado está inválido.", "xml_invalido") from exc

    # NFS-e nacional: não usa protNFe/cStat da NF-e.
    nome_raiz = etree.QName(raiz).localname.lower() if isinstance(raiz.tag, str) else ""
    if nome_raiz in {"nfsenacional", "nfse", "compnfse", "dps"} or _local(raiz, "infNFSe"):
        chave = _local(raiz, "chaveAcesso") or _local(raiz, "chave")
        numero = _local(raiz, "nNFSe") or _local(raiz, "nDPS")
        if not (chave or numero or _local(raiz, "infNFSe")):
            raise DanfeIndisponivel(
                "O DANFSe não pode ser gerado: XML sem dados da NFS-e.",
                "nao_autorizado",
            )
        return {"cstat": "100", "protocolo": ""}

    prot = raiz.find(".//nfe:protNFe/nfe:infProt", namespaces=NS)
    if prot is None:
        prot = raiz.find(".//protNFe/infProt")
    cstat = _local(prot, "cStat")
    nprot = _local(raiz, "nProt")
    if not cstat and not nprot:
        raise DanfeIndisponivel(
            "O DANFE não pode ser gerado: XML sem protocolo de autorização.",
            "nao_autorizado",
        )
    if cstat and cstat not in {"100", "150"}:
        raise DanfeIndisponivel(
            f"O DANFE não pode ser gerado: nota não autorizada (cStat {cstat}).",
            "nao_autorizado",
        )
    return {"cstat": cstat or "100", "protocolo": nprot}


def dados_cupom(conteudo: bytes) -> dict[str, Any]:
    """Extrai os campos necessários ao DANFE NFC-e (modelo 65)."""
    raiz = etree.fromstring(conteudo)
    inf = raiz.find(".//nfe:infNFe", namespaces=NS)
    if inf is None:
        for no in raiz.iter():
            if isinstance(no.tag, str) and etree.QName(no).localname.lower() == "infnfe":
                inf = no
                break
    if inf is None:
        raise DanfeIndisponivel("XML NFC-e sem infNFe.", "xml_invalido")

    emit = inf.find("nfe:emit", namespaces=NS)
    dest = inf.find("nfe:dest", namespaces=NS)
    ide = inf.find("nfe:ide", namespaces=NS)
    total = inf.find("nfe:total", namespaces=NS)
    pag = inf.find("nfe:pag", namespaces=NS)
    supl = raiz.find(".//nfe:infNFeSupl", namespaces=NS)

    itens = []
    for det in inf.findall("nfe:det", namespaces=NS):
        prod = det.find("nfe:prod", namespaces=NS)
        itens.append({
            "codigo": _local(prod, "cProd"),
            "descricao": _local(prod, "xProd"),
            "quantidade": _local(prod, "qCom"),
            "unidade": _local(prod, "uCom"),
            "valor_unitario": _local(prod, "vUnCom"),
            "valor_total": _local(prod, "vProd"),
        })

    pagamentos = []
    for detpag in pag.findall("nfe:detPag", namespaces=NS) if pag is not None else []:
        pagamentos.append({
            "forma": _local(detpag, "tPag"),
            "valor": _local(detpag, "vPag"),
        })

    chave = str(inf.get("Id") or "").replace("NFe", "")
    return {
        "modelo": _local(ide, "mod") or (chave[20:22] if len(chave) == 44 else "65"),
        "serie": _local(ide, "serie"),
        "numero": _local(ide, "nNF"),
        "emitida_em": _local(ide, "dhEmi") or _local(ide, "dEmi"),
        "chave": chave,
        "emitente": {
            "nome": _local(emit, "xNome"),
            "fantasia": _local(emit, "xFant"),
            "cnpj": _local(emit, "CNPJ"),
            "ie": _local(emit, "IE"),
            "endereco": _local(emit, "xLgr"),
            "numero": _local(emit, "nro"),
            "bairro": _local(emit, "xBairro"),
            "municipio": _local(emit, "xMun"),
            "uf": _local(emit, "UF"),
            "cep": _local(emit, "CEP"),
        },
        "consumidor": {
            "nome": _local(dest, "xNome"),
            "cnpj_cpf": _local(dest, "CNPJ") or _local(dest, "CPF"),
        } if dest is not None else None,
        "itens": itens,
        "totais": {
            "produtos": _local(total, "vProd"),
            "desconto": _local(total, "vDesc"),
            "frete": _local(total, "vFrete"),
            "total": _local(total, "vNF"),
            "tributos": _local(total, "vTotTrib"),
        },
        "pagamentos": pagamentos,
        "qr_code": _local(supl, "qrCode"),
        "url_chave": _local(supl, "urlChave"),
    }


def _nome_cnpj(valor: str, nome: str) -> str:
    doc = re.sub(r"\D", "", valor or "")
    if len(doc) == 14:
        doc = f"{doc[:2]}.{doc[2:5]}.{doc[5:8]}/{doc[8:12]}-{doc[12:]}"
    elif len(doc) == 11:
        doc = f"{doc[:3]}.{doc[3:6]}.{doc[6:9]}-{doc[9:]}"
    return " · ".join(part for part in [nome.strip(), doc] if part)


def dados_nfse(conteudo: bytes) -> dict[str, Any]:
    """Extrai campos principais da NFS-e nacional para visualização."""
    raiz = etree.fromstring(conteudo)

    def local(tag: str) -> str:
        return _local(raiz, tag)

    prest_nome = local("xNome")
    # Em alguns layouts o primeiro xNome pode ser do prestador; tenta por blocos.
    prest = None
    toma = None
    interm = None
    for no in raiz.iter():
        if not isinstance(no.tag, str):
            continue
        nome = etree.QName(no).localname.lower()
        if nome in {"prest", "emit"} and prest is None:
            prest = no
        elif nome in {"toma", "tomador"} and toma is None:
            toma = no
        elif nome in {"interm", "intermediario"} and interm is None:
            interm = no

    prest_nome = _local(prest, "xNome") or prest_nome
    toma_nome = _local(toma, "xNome")
    interm_nome = _local(interm, "xNome")
    prest_doc = _local(prest, "CNPJ") or _local(prest, "CPF")
    toma_doc = _local(toma, "CNPJ") or _local(toma, "CPF")
    interm_doc = _local(interm, "CNPJ") or _local(interm, "CPF")

    municipio = _local(raiz, "xMun") or _local(raiz, "cMun")
    uf = _local(raiz, "UF")
    serv_desc = _local(raiz, "xDescServ") or _local(raiz, "xServico") or _local(raiz, "discriminacao")
    codigo_servico = _local(raiz, "cTribNac") or _local(raiz, "cServico") or _local(raiz, "codigoServico")
    return {
        "modelo": "NFS-e",
        "chave": local("chaveAcesso") or local("chave"),
        "numero": local("nNFSe") or local("nDPS"),
        "serie": local("serie") or local("serieDPS"),
        "emitida_em": local("dhEmi") or local("dhEmissao") or local("dCompet"),
        "competencia": local("dCompet") or local("competencia"),
        "situacao": local("cStat") or "",
        "prestador": {"nome": prest_nome, "cnpj_cpf": prest_doc},
        "tomador": {"nome": toma_nome, "cnpj_cpf": toma_doc},
        "intermediario": {"nome": interm_nome, "cnpj_cpf": interm_doc} if (interm_nome or interm_doc) else None,
        "servico": {
            "descricao": serv_desc,
            "codigo": codigo_servico,
            "municipio": municipio,
            "uf": uf,
        },
        "valores": {
            "servicos": local("vServ") or local("vPrest"),
            "deducoes": local("vDed"),
            "base_calculo": local("vBC"),
            "iss": local("vISSQN") or local("vISS"),
            "iss_retido": local("tpRetISSQN") or local("issRetido"),
            "liquido": local("vLiq") or local("vServ"),
        },
    }


def _gerar_pdf_nfse_simples(dados: dict[str, Any]) -> bytes:
    """Fallback quando o XML não é compatível com o gerador DANFSe."""
    from brazilfiscalreport.xfpdf import xFPDF
    from fpdf.enums import XPos, YPos

    pdf = xFPDF()
    pdf.set_margins(10, 10, 10)
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=10)

    def txt(valor: str) -> str:
        # Fontes core do PDF usam latin-1; normaliza para evitar erro de renderização.
        return str(valor).encode("latin-1", "replace").decode("latin-1")

    def linha(titulo: str, valor: str = "", negrito: bool = False) -> None:
        pdf.set_font("Helvetica", "B" if negrito else "", 9)
        texto = f"{titulo}: {valor}".strip() if valor else titulo
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(w=pdf.epw, h=5, text=txt(texto), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(0, 8, txt("DANFSe - Documento Auxiliar da NFS-e"), new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="C")
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(0, 5, txt("Visualização gerada pelo MyXML a partir do XML armazenado."), new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="C")
    pdf.ln(2)

    linha("Número", str(dados.get("numero") or "-"), True)
    linha("Série", str(dados.get("serie") or "-"))
    linha("Emissão", str(dados.get("emitida_em") or "-"))
    linha("Competência", str(dados.get("competencia") or "-"))
    linha("Chave", str(dados.get("chave") or "-"))
    pdf.ln(1)

    prest = dados.get("prestador") or {}
    toma = dados.get("tomador") or {}
    linha("Prestador", _nome_cnpj(str(prest.get("cnpj_cpf") or ""), str(prest.get("nome") or "")), True)
    linha("Tomador", _nome_cnpj(str(toma.get("cnpj_cpf") or ""), str(toma.get("nome") or "")), True)
    interm = dados.get("intermediario") or {}
    if interm.get("nome") or interm.get("cnpj_cpf"):
        linha("Intermediário", _nome_cnpj(str(interm.get("cnpj_cpf") or ""), str(interm.get("nome") or "")))
    pdf.ln(1)

    serv = dados.get("servico") or {}
    linha("Serviço", str(serv.get("descricao") or "-"), True)
    linha("Código do serviço", str(serv.get("codigo") or "-"))
    municipio = " / ".join(p for p in [str(serv.get("municipio") or ""), str(serv.get("uf") or "")] if p)
    linha("Município", municipio or "-")
    pdf.ln(1)

    valores = dados.get("valores") or {}
    linha("Valor dos serviços", str(valores.get("servicos") or "-"), True)
    linha("Deduções", str(valores.get("deducoes") or "-"))
    linha("Base de cálculo", str(valores.get("base_calculo") or "-"))
    linha("ISS", str(valores.get("iss") or "-"))
    linha("ISS retido", str(valores.get("iss_retido") or "-"))
    linha("Valor líquido", str(valores.get("liquido") or "-"), True)

    saida = pdf.output()
    return bytes(saida) if not isinstance(saida, (bytes, bytearray)) else bytes(saida)


def gerar_pdf(conteudo: bytes, modelo: str) -> bytes:
    validar_autorizado(conteudo)
    if modelo == "65":
        from brazilfiscalreport.danfce import Danfce, DanfceConfig

        return bytes(Danfce(xml=conteudo, config=DanfceConfig(paper_width=80)).output())
    if modelo == "nfse":
        try:
            from brazilfiscalreport.danfse import Danfse

            return bytes(Danfse(xml=conteudo).output())
        except Exception:
            return _gerar_pdf_nfse_simples(dados_nfse(conteudo))
    from brazilfiscalreport.danfe import Danfe

    return bytes(Danfe(xml=conteudo).output())
