"""Classificação de papéis NF-e (Emitida / Recebida / Transporte / Citada).

Função pura: recebe o XML completo (str/bytes) e o CNPJ da empresa, devolve os
papéis aplicáveis, a aba derivada e os extras (transportador, modalidade, citado como).

Regras (decisão D001/D002/D003 registradas em docs/DECISIONS.md):
- resNFe/resumo: sem transp/autXML → não classifica como Transporte/Citada por suposição.
- XML completo obrigatório para papéis Transporte/Citada.
- Precedência: Emitidas > Recebidas > Transporte > Citadas.
"""

from __future__ import annotations

import re
from typing import Any

from lxml import etree

PAPEL_EMITIDA = "emitida"
PAPEL_RECEBIDA = "recebida"
PAPEL_TRANSPORTE = "transporte"
PAPEL_CITADA = "citada"
ORDEM_PAPEIS = (PAPEL_EMITIDA, PAPEL_RECEBIDA, PAPEL_TRANSPORTE, PAPEL_CITADA)
ABAS = ("emitida", "recebida", "transporte", "citada")
TIPOS_NFE = ("nfe_recebida", "nfe_emitida")


def _local(tag: str) -> str:
    return etree.QName(tag).localname if isinstance(tag, str) else ""


def _texto(elemento: etree._Element | None, nomes: tuple[str, ...] = ()) -> str:
    if elemento is None:
        return ""
    desejos = {n.lower() for n in nomes}
    pilha = [elemento]
    while pilha:
        atual = pilha.pop(0)
        if (_local(atual.tag) or "").lower() in desejos and (atual.text or "").strip():
            return atual.text.strip()
        pilha.extend(list(atual))
    return ""


def _cnpj_de(elemento: etree._Element | None) -> str:
    if elemento is None:
        return ""
    pilha = [elemento]
    while pilha:
        atual = pilha.pop(0)
        tag = (_local(atual.tag) or "").lower()
        if tag in {"cnpj", "cnpjdest", "cnpjemit"} and (atual.text or "").strip():
            return re.sub(r"\D", "", atual.text.strip())
        pilha.extend(list(atual))
    return ""


def _eh_resumo(raiz: etree._Element) -> bool:
    tag = _local(raiz.tag)
    return tag.lower().startswith("resnfe") or tag.lower().startswith("res_nfe") or tag.lower().startswith("nres")


def classificar_papeis(xml: Any, cnpj_empresa: str) -> dict[str, Any]:
    """Retorna {'papeis': [...], 'aba': str|None, 'extras': {...}} para um NF-e."""

    vazio: dict[str, Any] = {
        "papeis": [],
        "aba": None,
        "extras": {
            "transportador_cnpj": "",
            "transportador_nome": "",
            "mod_frete": "",
            "citado_como": "",
            "emitente_cnpj": "",
            "destinatario_cnpj": "",
        },
    }
    if not xml:
        return vazio
    conteudo = xml if isinstance(xml, str) else (xml.decode("utf-8", "ignore") if isinstance(xml, (bytes, bytearray)) else str(xml))
    try:
        raiz = etree.fromstring(conteudo.encode("utf-8"))
    except Exception:
        # XML inválido: não classifica (não rebaixa).
        return vazio

    if _eh_resumo(raiz):
        return {
            "papeis": [],
            "aba": None,
            "extras": {
                "transportador_cnpj": "",
                "transportador_nome": "",
                "mod_frete": "",
                "citado_como": "",
                "emitente_cnpj": _cnpj_de(
                    _sub_raiz(raiz, {"cnpjemit", "emit", "emitente"})
                ),
                "destinatario_cnpj": _cnpj_de(
                    _sub_raiz(raiz, {"cnpjdest", "dest", "destinatario"})
                ),
            },
        }

    emitente = _cnpj_de(_sub_raiz(raiz, {"emit", "emitente"}))
    destinatario = _cnpj_de(_sub_raiz(raiz, {"dest", "destinatario"}))
    transp = _cnpj_de(_sub_raiz(raiz, {"transp"}))

    extras = {
        "transportador_cnpj": transp,
        "transportador_nome": _texto(_sub_raiz(raiz, {"transp"}), ("xNome", "nome")) or "",
        "mod_frete": _texto(_sub_raiz(raiz, {"transp"}), ("modFrete", "modalidade")) or "",
        "citado_como": "",
        "emitente_cnpj": emitente,
        "destinatario_cnpj": destinatario,
    }

    papeis: list[str] = []
    if emitente and _normalizar(cnpj_empresa) and _normalizar(emitente) == _normalizar(cnpj_empresa):
        papeis.append(PAPEL_EMITIDA)
    if destinatario and _normalizar(cnpj_empresa) and _normalizar(destinatario) == _normalizar(cnpj_empresa):
        papeis.append(PAPEL_RECEBIDA)
    if transp and _normalizar(cnpj_empresa) and _normalizar(transp) == _normalizar(cnpj_empresa):
        papeis.append(PAPEL_TRANSPORTE)

    if not papeis and not _cnpj_aparece_citado(raiz, cnpj_empresa):
        papeis = []

    if _cnpj_aparece_citado(raiz, cnpj_empresa) and PAPEL_CITADA not in papeis:
        papeis.append(PAPEL_CITADA)

    if not papeis:
        return {"papeis": [], "aba": None, "extras": extras}

    aba = next((p for p in ORDEM_PAPEIS if p in papeis), None)
    return {"papeis": papeis, "aba": aba, "extras": extras}


def _sub_raiz(raiz: etree._Element, nomes: set[str]) -> etree._Element | None:
    pilha = [raiz]
    while pilha:
        atual = pilha.pop(0)
        if (_local(atual.tag) or "").lower() in nomes:
            return atual
        pilha.extend(list(atual))
    return None


CANDIDATOS_CITADO = {"retirada", "entrega", "autxml", "terceiro", "infanexo"}


def _cnpj_aparece_citado(raiz: etree._Element, cnpj_empresa: str) -> bool:
    """Empresa citada em campo outro (autXML/retirada/entrega/teu)."""

    alvo = _normalizar(cnpj_empresa)
    if not alvo:
        return False
    pilha = [raiz]
    while pilha:
        atual = pilha.pop(0)
        tag = _local(atual.tag)
        nome = (tag or "").lower()
        if nome in CANDIDATOS_CITADO and _cnpj_de(atual) == alvo:
            return True
        pilha.extend(list(atual))
    return False


def _normalizar(valor: object) -> str:
    return re.sub(r"\D", "", str(valor or ""))
