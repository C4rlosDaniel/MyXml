"""Enriquecimento tolerante do document_index a partir do XML já armazenado.

Funções puras (sem I/O/rede) usadas pelos runners e pelo backfill. Nenhuma
chamada à SEFAZ/ADN é feita aqui: só leitura do XML capturado.

Escopo permitido: documentos fiscais autorizados/consultados.
"""

from __future__ import annotations

import re
from typing import Any

from lxml import etree

# tPag -> forma normalizada exibida no filtro.
_FORMAS_PAGAMENTO = {
    "01": "dinheiro",
    "02": "outros",  # cheque
    "03": "cartao_credito",
    "04": "cartao_debito",
    "05": "outros",  # crédito loja
    "10": "voucher",
    "11": "voucher",
    "12": "voucher",
    "13": "voucher",
    "15": "outros",  # boleto
    "16": "outros",  # depósito
    "17": "pix",
    "18": "outros",  # transferência/carteira digital
    "19": "outros",  # fidelidade
    "20": "pix",
}

_MODALIDADE_FRETE = {
    "0": "remetente",
    "1": "destinatario",
    "2": "terceiros",
    "3": "proprio_remetente",
    "4": "proprio_destinatario",
    "9": "sem_frete",
}

_DENEGADAS = {"110", "301", "302", "303"}


def _localname(no: etree._Element) -> str:
    return etree.QName(no).localname.lower() if isinstance(no.tag, str) else ""


def _subarvore(raiz: etree._Element, nomes: set[str]) -> etree._Element | None:
    for no in raiz.iter():
        if isinstance(no.tag, str) and _localname(no) in nomes:
            return no
    return None


def _campo(raiz: etree._Element | None, nomes: set[str]) -> str:
    if raiz is None:
        return ""
    for no in raiz.iter():
        if isinstance(no.tag, str) and _localname(no) in nomes:
            valor = "".join(no.itertext()).strip()
            if valor:
                return valor
    return ""


def _digitos(valor: object) -> str:
    return re.sub(r"\D", "", str(valor or ""))


def _valor(valor: object) -> float | None:
    texto = str(valor or "").strip().replace(".", "").replace(",", ".")
    if not texto:
        return None
    try:
        return float(texto)
    except ValueError:
        return None


def _data(valor: object) -> str | None:
    """Normaliza datas do XML para YYYY-MM-DD (aceita ISO com fuso)."""
    texto = str(valor or "").strip()
    if not texto:
        return None
    encontrada = re.match(r"(\d{4}-\d{2}-\d{2})", texto)
    return encontrada.group(1) if encontrada else None


def _campo_data(raiz: etree._Element | None, nomes: set[str]) -> str | None:
    return _data(_campo(raiz, nomes))


def _cnpj_em(raiz: etree._Element | None, nomes: set[str]) -> str:
    if raiz is None:
        return ""
    for no in raiz.iter():
        if isinstance(no.tag, str) and _localname(no) in nomes:
            documento = _digitos("".join(no.itertext()))
            if documento:
                return documento
    return ""


def _nome_em(raiz: etree._Element | None) -> str:
    return _campo(raiz, {"xnome", "nome", "razaosocial", "nomerazaosocial"})


def _formas_pagamento(raiz: etree._Element) -> list[str]:
    formas: list[str] = []
    for no in raiz.iter():
        if not isinstance(no.tag, str) or _localname(no) != "tpag":
            continue
        codigo = "".join(no.itertext()).strip().zfill(2)
        forma = _FORMAS_PAGAMENTO.get(codigo, "outros")
        if forma not in formas:
            formas.append(forma)
    return formas


def _citada_como(raiz: etree._Element, cnpj_empresa: str | None) -> list[str]:
    empresa = _digitos(cnpj_empresa)
    if not empresa:
        return []
    papeis: list[str] = []
    autxml = _subarvore(raiz, {"autxml"})
    if autxml is not None and any(_digitos("".join(no.itertext())) == empresa for no in autxml.iter() if isinstance(no.tag, str)):
        papeis.append("autxml")
    for papel in ("retirada", "entrega"):
        no = _subarvore(raiz, {papel})
        if no is not None and any(
            _digitos("".join(item.itertext())) == empresa
            for item in no.iter()
            if isinstance(item.tag, str)
        ):
            papeis.append(papel)
    return papeis


def enriquecer_nfe(xml: bytes, cnpj_empresa: str | None = None) -> dict[str, Any]:
    """Campos derivados de NF-e/NFC-e (procNFe/procNFCe)."""
    if not xml:
        return {}
    try:
        raiz = etree.fromstring(xml)
    except etree.XMLSyntaxError:
        return {}

    inf = _subarvore(raiz, {"infnfe"})
    base = inf if inf is not None else raiz
    ide = _subarvore(base, {"ide"})
    prot = _subarvore(raiz, {"protnfe", "infprot"})
    emit = _subarvore(base, {"emit"})
    dest = _subarvore(base, {"dest"})
    transp = _subarvore(base, {"transp"})
    transporta = _subarvore(transp if transp is not None else raiz, {"transporta"})

    situacao = "autorizada"
    cstat = _campo(prot, {"cstat"}) or _campo(raiz, {"cstatsitnfe", "cstat"})
    motivo = _campo(prot, {"xmotivo"}) or _campo(raiz, {"xmotivo"})
    protocolo = _campo(prot, {"nprot", "nprotocolo"}) or _campo(raiz, {"nprot", "nprotocolo"})
    if cstat in {"101", "102", "135", "151", "155"} or b"cancelamento" in xml.lower():
        situacao = "cancelada"
    elif cstat in _DENEGADAS:
        situacao = "denegada"

    tp_emis = _campo(ide, {"tpemis"})
    contingencia_tipo = {
        "2": "FS - Formulário de Segurança",
        "3": "SCAN",
        "4": "DPEC",
        "5": "FS-DA - Formulário de Segurança",
        "6": "SVC-AN",
        "7": "SVC-RS",
        "9": "Offline",
    }.get(tp_emis)
    if cstat:
        status_sefaz = f"{cstat} - {motivo or 'Resposta recebida'}"
    elif protocolo:
        status_sefaz = "Autorização com protocolo"
    else:
        status_sefaz = "Status não confirmado"

    patch: dict[str, Any] = {
        "autorizada_em": _campo_data(prot, {"dhrecbto", "dhprot", "dhautorizacao"}),
        "formas_pagamento": _formas_pagamento(base),
        "consumidor_documento": _cnpj_em(dest, {"cpf", "cnpj"}),
        "tipo_operacao": {"0": "entrada", "1": "saida"}.get(_campo(ide, {"tpnf"})),
        "natureza_operacao": _campo(ide, {"natop"}) or None,
        "modalidade_frete": _MODALIDADE_FRETE.get(_campo(transp, {"modfrete"})),
        "transportador_cnpj": _cnpj_em(transporta, {"cnpj", "cpf"}),
        "transportador_nome": _nome_em(transporta),
        "citada_como": _citada_como(base, cnpj_empresa),
        "situacao": situacao,
        "status_sefaz": status_sefaz,
        "motivo_sefaz": motivo or None,
        "protocolo_sefaz": protocolo or None,
        "contingencia_tipo": contingencia_tipo,
        "emitente_nome": _nome_em(emit),
        "destinatario_nome": _nome_em(dest),
    }
    return {chave: valor for chave, valor in patch.items() if valor not in (None, "", [], {})}


def _iss_retido(raiz: etree._Element) -> bool | None:
    explicito = _campo(raiz, {"issretido", "iss_retido"})
    if explicito:
        return explicito.strip().lower() in {"1", "true", "sim", "s"}
    trib = _campo(raiz, {"tribissqn"})
    if trib:
        # 2 = retido pelo tomador; 3 = retido pelo intermediário.
        return trib.strip() in {"2", "3"}
    return None


def enriquecer_nfse(xml: bytes, cnpj_empresa: str | None = None) -> dict[str, Any]:
    """Campos derivados de NFS-e (padrão nacional/ADN)."""
    if not xml:
        return {}
    try:
        raiz = etree.fromstring(xml)
    except etree.XMLSyntaxError:
        return {}

    prestador = _subarvore(raiz, {"prest", "prestador"})
    tomador = _subarvore(raiz, {"toma", "tomador"})
    intermediario = _subarvore(raiz, {"interm", "intermediario"})
    municipio = _campo(raiz, {"xmunicipio", "municipioincidencia", "munincidencia"})
    codigo_municipio = _campo(raiz, {"cmun", "codigomunicipio", "codigomunicipioibge"})
    patch: dict[str, Any] = {
        "competencia": _campo_data(raiz, {"competencia", "dcompet", "datacompetencia"}),
        "municipio_incidencia": municipio or codigo_municipio or None,
        "codigo_servico": _campo(
            raiz, {"cserv", "codigoservico", "itemlistaservico", "ctribnac", "codigotributacaonacional"}
        )
        or None,
        "iss_retido": _iss_retido(raiz),
        "aliquota": _valor(_campo(raiz, {"aliquota", "paliq", "paliqaplic", "aliquotaservico"})),
        "prestador_nome": _nome_em(prestador),
        "tomador_nome": _nome_em(tomador),
        # Compatibilidade com a coluna gen?rica usada na listagem/exporta??o.
        "emitente_nome": _nome_em(prestador),
        "destinatario_nome": _nome_em(tomador),
        "intermediario_cnpj": _cnpj_em(intermediario, {"cnpj", "cpf"}),
        "intermediario_nome": _nome_em(intermediario),
    }
    if b"substituicao" in xml.lower() or b"substituida" in xml.lower():
        patch["situacao"] = "substituida"
    return {chave: valor for chave, valor in patch.items() if valor not in (None, "", [], {})}


def enriquecer(tipo: str, xml: bytes, cnpj_empresa: str | None = None) -> dict[str, Any]:
    if tipo in {"nfce", "nfe_recebida", "nfe_emitida"}:
        return enriquecer_nfe(xml, cnpj_empresa)
    if tipo == "nfse":
        return enriquecer_nfse(xml, cnpj_empresa)
    return {}
