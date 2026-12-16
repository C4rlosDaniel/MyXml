"""Geração local de DANFE/DANFCE/DANFSe a partir do XML autorizado armazenado.

Nenhuma chamada à SEFAZ. Nenhum PDF é gravado no banco nem no Storage.
O QR Code e a URL de consulta vêm de ``infNFeSupl`` do próprio XML.
"""

from __future__ import annotations

import io
import base64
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
TPAG_LABELS = {
    "01": "Dinheiro",
    "02": "Cheque",
    "03": "Cartão de Crédito",
    "04": "Cartão de Débito",
    "05": "Crédito Loja",
    "10": "Vale Alimentação",
    "11": "Vale Refeição",
    "12": "Vale Presente",
    "13": "Vale Combustível",
    "15": "Boleto",
    "17": "PIX",
    "99": "Outros",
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


def _child(elemento: etree._Element | None, tag: str) -> etree._Element | None:
    if elemento is None:
        return None
    for no in elemento:
        if isinstance(no.tag, str) and etree.QName(no).localname.lower() == tag.lower():
            return no
    return None


def _inf_nfe(conteudo: bytes) -> tuple[etree._Element, etree._Element]:
    try:
        raiz = etree.fromstring(conteudo)
    except Exception as exc:  # noqa: BLE001
        raise DanfeIndisponivel("O XML armazenado está inválido.", "xml_invalido") from exc
    inf = raiz.find(".//nfe:infNFe", namespaces=NS)
    if inf is None:
        for no in raiz.iter():
            if isinstance(no.tag, str) and etree.QName(no).localname.lower() == "infnfe":
                inf = no
                break
    if inf is None:
        raise DanfeIndisponivel("XML NF-e sem infNFe.", "xml_invalido")
    return raiz, inf


def _documento(valor: str) -> str:
    numeros = re.sub(r"\D", "", str(valor or ""))
    if len(numeros) == 14:
        return f"{numeros[:2]}.{numeros[2:5]}.{numeros[5:8]}/{numeros[8:12]}-{numeros[12:]}"
    if len(numeros) == 11:
        return f"{numeros[:3]}.{numeros[3:6]}.{numeros[6:9]}-{numeros[9:]}"
    return numeros


def modelo_xml(conteudo: bytes, fallback_key: str = "") -> str:
    _, inf = _inf_nfe(conteudo)
    ide = _child(inf, "ide")
    modelo = _local(ide, "mod")
    if modelo in {"55", "65"}:
        return modelo
    chave = str(inf.get("Id") or "").replace("NFe", "")
    chave = re.sub(r"\D", "", chave or fallback_key)
    return chave[20:22] if len(chave) == 44 and chave[20:22] in {"55", "65"} else ""


def _endereco(elemento: etree._Element | None) -> dict[str, str]:
    return {
        "logradouro": _local(elemento, "xLgr"),
        "numero": _local(elemento, "nro"),
        "complemento": _local(elemento, "xCpl"),
        "bairro": _local(elemento, "xBairro"),
        "municipio": _local(elemento, "xMun"),
        "uf": _local(elemento, "UF"),
        "cep": _local(elemento, "CEP"),
        "fone": _local(elemento, "fone"),
    }


def _pessoa(elemento: etree._Element | None, endereco_tag: str) -> dict[str, Any]:
    endereco = _endereco(_child(elemento, endereco_tag))
    return {
        "nome": _local(elemento, "xNome"),
        "fantasia": _local(elemento, "xFant"),
        "cnpj": _local(elemento, "CNPJ"),
        "cpf": _local(elemento, "CPF"),
        "ie": _local(elemento, "IE"),
        "iest": _local(elemento, "IEST"),
        "endereco": endereco,
    }


def _taxa_item(det: etree._Element | None) -> dict[str, str]:
    imposto = _child(det, "imposto")
    icms = None
    if imposto is not None:
        for no in imposto:
            if isinstance(no.tag, str) and etree.QName(no).localname.lower() == "icms":
                icms = next((filho for filho in no if isinstance(filho.tag, str)), None)
                break
    ipi = _child(imposto, "IPI")
    return {
        "cst": _local(icms, "CST"),
        "csosn": _local(icms, "CSOSN"),
        "vBC": _local(icms, "vBC"),
        "vICMS": _local(icms, "vICMS"),
        "pICMS": _local(icms, "pICMS"),
        "vIPI": _local(ipi, "vIPI"),
        "pIPI": _local(ipi, "pIPI"),
    }


def _qr_data_uri(valor: str) -> str | None:
    if not valor:
        return None


def _barcode_data_uri(valor: str) -> str | None:
    if not valor or len(re.sub(r"\D", "", valor)) != 44:
        return None
    try:
        from barcode import Code128
        from barcode.writer import SVGWriter

        svg = Code128(re.sub(r"\D", "", valor), writer=SVGWriter()).render(
            {"write_text": False, "module_width": 0.25, "module_height": 12, "quiet_zone": 1}
        )
        return "data:image/svg+xml;base64," + base64.b64encode(svg).decode("ascii")
    except Exception:
        return None
    try:
        import qrcode

        imagem = qrcode.make(valor)
        buffer = io.BytesIO()
        imagem.save(buffer, format="PNG")
        return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
    except Exception:
        return None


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
    if cstat and cstat not in {"100", "150", "101", "151", "110", "301", "302", "573"}:
        raise DanfeIndisponivel(
            f"O DANFE não pode ser gerado: nota não autorizada (cStat {cstat}).",
            "nao_autorizado",
        )
    return {
        "cstat": cstat or "100",
        "protocolo": nprot,
        "recebido_em": _local(prot, "dhRecbto"),
        "motivo": _local(prot, "xMotivo"),
    }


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
        codigo = _local(detpag, "tPag")
        pagamentos.append({
            "codigo": codigo,
            "forma": TPAG_LABELS.get(codigo, codigo or "Outros"),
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
            "endereco_completo": ", ".join(
                parte for parte in [
                    _local(emit, "xLgr"),
                    _local(emit, "nro"),
                    _local(emit, "xCpl"),
                    _local(emit, "xBairro"),
                    " / ".join(parte for parte in [_local(emit, "xMun"), _local(emit, "UF")] if parte),
                    f"CEP {_local(emit, 'CEP')}" if _local(emit, "CEP") else "",
                ] if parte
            ),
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
        "troco": _local(pag, "vTroco"),
        "tipo_emissao": _local(ide, "tpEmis"),
        "ambiente": _local(ide, "tpAmb"),
        "informacoes_complementares": _local(inf, "infCpl"),
        "qr_code": _local(supl, "qrCode"),
        "url_chave": _local(supl, "urlChave"),
        "qr_code_image": _qr_data_uri(_local(supl, "qrCode")),
    }


def dados_nfe(conteudo: bytes, fallback_key: str = "") -> dict[str, Any]:
    """Extrai os dados normalizados do DANFE modelo 55."""
    raiz, inf = _inf_nfe(conteudo)
    ide = _child(inf, "ide")
    emit = _child(inf, "emit")
    dest = _child(inf, "dest")
    total = _child(inf, "total")
    icms_tot = _child(total, "ICMSTot")
    transp = _child(inf, "transp")
    transporta = _child(transp, "transporta")
    veic = _child(transp, "veicTransp")
    cobr = _child(inf, "cobr")
    fat = _child(cobr, "fat")
    inf_adic = _child(inf, "infAdic")
    supl = raiz.find(".//nfe:infNFeSupl", namespaces=NS)
    if supl is None:
        supl = next(
            (no for no in raiz.iter() if isinstance(no.tag, str) and etree.QName(no).localname.lower() == "infnfesupl"),
            None,
        )

    chave = re.sub(r"\D", "", str(inf.get("Id") or "").replace("NFe", "") or fallback_key)
    prot = raiz.find(".//nfe:protNFe/nfe:infProt", namespaces=NS)
    if prot is None:
        prot = next(
            (no for no in raiz.iter() if isinstance(no.tag, str) and etree.QName(no).localname.lower() == "infprot"),
            None,
        )
    cstat = _local(prot, "cStat")
    nprot = _local(prot, "nProt")
    dh_rec = _local(prot, "dhRecbto")

    itens: list[dict[str, Any]] = []
    for det in inf:
        if not isinstance(det.tag, str) or etree.QName(det).localname.lower() != "det":
            continue
        prod = _child(det, "prod")
        imposto = _taxa_item(det)
        itens.append({
            "numero": str(det.get("nItem") or len(itens) + 1),
            "codigo": _local(prod, "cProd"),
            "descricao": _local(prod, "xProd"),
            "informacao_adicional": _local(det, "infAdProd"),
            "ncm": _local(prod, "NCM"),
            "cfop": _local(prod, "CFOP"),
            "unidade": _local(prod, "uCom"),
            "quantidade": _local(prod, "qCom"),
            "valor_unitario": _local(prod, "vUnCom"),
            "valor_total": _local(prod, "vProd"),
            "desconto": _local(prod, "vDesc"),
            **imposto,
        })

    duplicatas = []
    for dup in cobr.iter() if cobr is not None else []:
        if isinstance(dup.tag, str) and etree.QName(dup).localname.lower() == "dup":
            duplicatas.append({
                "numero": _local(dup, "nDup"),
                "vencimento": _local(dup, "dVenc"),
                "valor": _local(dup, "vDup"),
            })

    volumes = []
    for vol in transp.iter() if transp is not None else []:
        if isinstance(vol.tag, str) and etree.QName(vol).localname.lower() == "vol":
            volumes.append({
                "quantidade": _local(vol, "qVol"),
                "especie": _local(vol, "esp"),
                "marca": _local(vol, "marca"),
                "numeracao": _local(vol, "nVol"),
                "peso_liquido": _local(vol, "pesoL"),
                "peso_bruto": _local(vol, "pesoB"),
            })

    inf_supl_qr = _local(supl, "qrCode")
    return {
        "modelo": _local(ide, "mod") or (chave[20:22] if len(chave) == 44 else ""),
        "tipo_operacao": _local(ide, "tpNF"),
        "serie": _local(ide, "serie"),
        "numero": _local(ide, "nNF"),
        "natureza_operacao": _local(ide, "natOp"),
        "emitida_em": _local(ide, "dhEmi") or _local(ide, "dEmi"),
        "saida_entrada_em": _local(ide, "dhSaiEnt") or _local(ide, "dSaiEnt"),
        "chave": chave,
        "emitente": _pessoa(emit, "enderEmit"),
        "destinatario": _pessoa(dest, "enderDest") if dest is not None else None,
        "protocolo": {"numero": nprot, "recebido_em": dh_rec, "cstat": cstat, "motivo": _local(prot, "xMotivo")},
        "itens": itens,
        "totais": {
            "base_icms": _local(icms_tot, "vBC"),
            "icms": _local(icms_tot, "vICMS"),
            "icms_desonerado": _local(icms_tot, "vICMSDeson"),
            "fcp": _local(icms_tot, "vFCP"),
            "base_st": _local(icms_tot, "vBCST"),
            "st": _local(icms_tot, "vST"),
            "produtos": _local(icms_tot, "vProd"),
            "frete": _local(icms_tot, "vFrete"),
            "seguro": _local(icms_tot, "vSeg"),
            "desconto": _local(icms_tot, "vDesc"),
            "outros": _local(icms_tot, "vOutro"),
            "ipi": _local(icms_tot, "vIPI"),
            "total": _local(icms_tot, "vNF"),
            "tributos": _local(icms_tot, "vTotTrib"),
        },
        "transportador": {
            "nome": _local(transporta, "xNome"),
            "cnpj": _local(transporta, "CNPJ"),
            "cpf": _local(transporta, "CPF"),
            "ie": _local(transporta, "IE"),
            "endereco": _local(transporta, "xEnder"),
            "municipio": _local(transporta, "xMun"),
            "uf": _local(transporta, "UF"),
        } if transporta is not None else None,
        "frete": _local(transp, "modFrete"),
        "veiculo": {
            "placa": _local(veic, "placa"),
            "uf": _local(veic, "UF"),
            "rntc": _local(veic, "RNTC"),
        } if veic is not None else None,
        "volumes": volumes,
        "fatura": {
            "numero": _local(fat, "nFat"),
            "original": _local(fat, "vOrig"),
            "desconto": _local(fat, "vDesc"),
            "liquido": _local(fat, "vLiq"),
        } if fat is not None else None,
        "duplicatas": duplicatas,
        "informacoes_complementares": _local(inf_adic, "infCpl"),
        "informacoes_fisco": _local(inf_adic, "infAdFisco"),
        "issqn": _local(inf, "vISSQN") or _local(inf, "vDeducao"),
        "qr_code": inf_supl_qr,
        "qr_code_image": _qr_data_uri(inf_supl_qr),
        "barcode_image": _barcode_data_uri(chave),
        "url_chave": _local(supl, "urlChave"),
        "consumidor": {
            "nome": _local(dest, "xNome"),
            "cnpj_cpf": _documento(_local(dest, "CNPJ") or _local(dest, "CPF")),
        } if dest is not None else None,
        "status": cstat or "100",
        "ambiente": _local(ide, "tpAmb"),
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
