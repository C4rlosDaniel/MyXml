"""Geração local de DANFE/DANFCE a partir do XML autorizado armazenado.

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

TIPOS_CO_XML = {"nfce", "nfe_recebida", "nfe_emitida"}
LIMITE_LOTE = 50
NS = {"nfe": "http://www.portalfiscal.inf.br/nfe"}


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
    }
    nome = tabelas.get(document_type)
    if not nome:
        return None
    return maybe_data(
        client.from_(nome)
        .select("*")
        .eq("company_id", company_id)
        .eq("chave", document_key)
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
        "tp_emis": _local(ide, "tpEmis"),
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


def gerar_pdf(conteudo: bytes, modelo: str) -> bytes:
    validar_autorizado(conteudo)
    if modelo == "65":
        from brazilfiscalreport.danfce import Danfce, DanfceConfig

        return bytes(Danfce(xml=conteudo, config=DanfceConfig(paper_width=80)).output())
    from brazilfiscalreport.danfe import Danfe

    return bytes(Danfe(xml=conteudo).output())
