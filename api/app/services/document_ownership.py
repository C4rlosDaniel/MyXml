"""Validação de pertencimento: certificado autentica; CNPJ da empresa define a nota."""

from __future__ import annotations

import re
from typing import Any

from lxml import etree


def digitos(valor: object) -> str:
    return re.sub(r"\D", "", str(valor or ""))


def mesma_raiz_cnpj(a: object, b: object) -> bool:
    """Matriz/filial da mesma raiz podem compartilhar o mesmo A1."""
    a_norm = digitos(a)
    b_norm = digitos(b)
    return len(a_norm) >= 8 and len(b_norm) >= 8 and a_norm[:8] == b_norm[:8]


def cnpj_da_chave_nfce(chave: object) -> str:
    """CNPJ do emitente na chave NFC-e: posições 7 a 20 (slice 6:20)."""
    chave_limpa = digitos(chave)
    if len(chave_limpa) != 44:
        return ""
    return chave_limpa[6:20]


def chave_nfce_pertence(chave: object, cnpj_empresa: object) -> bool:
    cnpj = digitos(cnpj_empresa)
    cnpj_chave = cnpj_da_chave_nfce(chave)
    return len(cnpj) == 14 and len(cnpj_chave) == 14 and cnpj_chave == cnpj


def _local(tag: object) -> str:
    return etree.QName(tag).localname.lower() if isinstance(tag, str) else ""


def xml_subarvore(raiz: etree._Element, nomes: set[str]) -> etree._Element | None:
    alvo = {n.lower() for n in nomes}
    for no in raiz.iter():
        if _local(no.tag) in alvo:
            return no
    return None


def xml_campo(raiz: etree._Element | None, nomes: set[str]) -> str:
    if raiz is None:
        return ""
    alvo = {n.lower() for n in nomes}
    for no in raiz.iter():
        if _local(no.tag) in alvo:
            valor = "".join(no.itertext()).strip()
            if valor:
                return valor
    return ""


def xml_cnpj_de(raiz: etree._Element | None, nomes: set[str] | None = None) -> str:
    if raiz is None:
        return ""
    if nomes:
        return digitos(xml_campo(raiz, nomes))
    return digitos(xml_campo(raiz, {"CNPJ", "CPF"}))


def _xml_raiz(xml: bytes | str) -> etree._Element | None:
    try:
        return etree.fromstring(xml.encode("utf-8") if isinstance(xml, str) else xml)
    except etree.XMLSyntaxError:
        return None


def chave_nfce_xml(xml: bytes | str) -> str:
    raiz = _xml_raiz(xml)
    if raiz is None:
        return ""
    inf_encontrado = xml_subarvore(raiz, {"infnfe", "infnfce"})
    inf = inf_encontrado if inf_encontrado is not None else raiz
    identificador = inf.get("Id") or inf.get("id") or ""
    chave = identificador[3:] if identificador.startswith("NFe") else identificador
    return digitos(chave or xml_campo(raiz, {"chNFe", "chNFCe"}))


def nfce_xml_pertence(xml: bytes | str, cnpj_empresa: object) -> bool:
    """Exige emit/CNPJ da empresa e, se houver chave, CNPJ na chave também."""
    cnpj = digitos(cnpj_empresa)
    if len(cnpj) != 14:
        return False
    raiz = _xml_raiz(xml)
    if raiz is None:
        return False
    emit = xml_subarvore(raiz, {"emit"})
    emit_cnpj = xml_cnpj_de(emit, {"CNPJ"})
    if emit_cnpj and emit_cnpj != cnpj:
        return False
    chave = chave_nfce_xml(xml)
    if chave:
        if len(chave) != 44:
            return False
        if cnpj_da_chave_nfce(chave) != cnpj:
            return False
    return emit_cnpj == cnpj or bool(chave and chave_nfce_pertence(chave, cnpj))


def nfe_recebida_pertence(dados: Any, xml: bytes, cnpj_empresa: object, papeis: list[str] | None = None) -> bool:
    """NF-e recebida pertence se a empresa aparece em qualquer papel permitido."""
    cnpj = digitos(cnpj_empresa)
    if len(cnpj) != 14:
        return False
    if papeis:
        return True
    for campo in ("emitente_cnpj", "destinatario_cnpj"):
        if digitos(getattr(dados, campo, "")) == cnpj:
            return True
    # Papéis extras (transporte/citada) e resumos são verificados no XML quando disponível.
    try:
        from app.services import document_papeis

        info = document_papeis.classificar_papeis(xml, cnpj)
        if info.get("papeis"):
            return True
        raiz = _xml_raiz(xml)
        if raiz is None:
            return False
        for campo in (
            "CNPJ",
            "CNPJEmit",
            "CNPJEmitente",
            "CNPJDest",
            "CNPJDestinatario",
            "CNPJDestinatário",
        ):
            if digitos(xml_campo(raiz, {campo})) == cnpj:
                return True
        return False
    except Exception:
        return False


def nfse_pertence(documento: Any, cnpj_empresa: object) -> bool:
    """NFS-e pertence quando a empresa é prestadora ou tomadora (conforme aba/ADN)."""
    cnpj = digitos(cnpj_empresa)
    if len(cnpj) != 14:
        return False
    papels = {digitos(getattr(documento, "prestador_cnpj", "")), digitos(getattr(documento, "tomador_cnpj", ""))}
    papels.discard("")
    return cnpj in papels
