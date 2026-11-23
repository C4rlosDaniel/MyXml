"""Consulta de NF-e emitida no autorizador da UF (somente leitura).

Não é Distribuição DFe: a AN não entrega a própria NF-e ao emitente (rejeição
641). Aqui usamos ``NfeConsultaProtocolo`` (v4.00), por chave de 44 dígitos,
com o mesmo certificado A1 do cofre usado pela NFC-e.

Endpoints padrão da SEFAZ-SP (podem ser sobrescritos por variáveis de ambiente).
"""

from __future__ import annotations

import re

import requests_pkcs12
from lxml import etree

from app.config import settings
from app.services import certificate_vault

NS_NFE = "http://www.portalfiscal.inf.br/nfe"
NS_WSDL = "http://www.portalfiscal.inf.br/nfe/wsdl/NFeConsultaProtocolo4"
VERSAO = "4.00"

# Rejeições que não melhoram com nova tentativa imediata.
PERMANENTES = {
    "217",  # NF-e não consta na base de dados da SEFAZ
    "225",
    "230",
    "236",
    "238",
    "239",
    "252",
    "280",
    "281",
    "632",
    "640",
    "653",
    "654",
}


class ConsultaError(RuntimeError):
    """Falha de transporte ou rejeição da SEFAZ."""

    def __init__(self, mensagem: str, cstat: str = "") -> None:
        super().__init__(mensagem)
        self.cstat = cstat


def base_url() -> str:
    if settings.nfe_env == "producao":
        return settings.nfe_consulta_url_producao
    return settings.nfe_consulta_url_homologacao


def ambiente() -> int:
    return 1 if settings.nfe_env == "producao" else 2


def normalizar_chave(valor: object) -> str:
    """Aceita chave pontuada, com espaços ou apenas dígitos."""
    digitos = re.sub(r"\D", "", str(valor or ""))
    if len(digitos) != 44:
        raise ConsultaError("Chave de acesso inválida (esperados 44 dígitos).")
    return digitos


def _texto(elemento: etree._Element, tag: str) -> str:
    achados = elemento.xpath(f".//*[local-name()='{tag}']")
    if not achados or achados[0].text is None:
        return ""
    return achados[0].text.strip()


def _local(elemento: etree._Element) -> str:
    return etree.QName(elemento).localname if isinstance(elemento.tag, str) else ""


class ConsultaProtocoloClient:
    """Sessão autenticada com o A1 de uma empresa no autorizador."""

    def __init__(self, company_id: str) -> None:
        self.pfx, self.senha = certificate_vault.load(company_id)
        self.url = base_url()

    def _envelope(self, corpo: str) -> str:
        return (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<soap12:Envelope xmlns:soap12="http://www.w3.org/2003/05/soap-envelope">'
            "<soap12:Body>"
            f'<nfeConsultaNF xmlns="{NS_WSDL}">'
            f"<nfeDadosMsg>{corpo}</nfeDadosMsg>"
            "</nfeConsultaNF>"
            "</soap12:Body>"
            "</soap12:Envelope>"
        )

    def consultar(self, chave: str) -> bytes:
        """Devolve o XML completo da NF-e emitida; não transmite nada."""
        chave = normalizar_chave(chave)
        corpo = (
            f'<consNF xmlns="{NS_NFE}" versao="{VERSAO}">'
            f"<tpAmb>{ambiente()}</tpAmb>"
            "<xServ>CONSULTAR</xServ>"
            f"<chNFe>{chave}</chNFe>"
            "</consNF>"
        )
        try:
            resposta = requests_pkcs12.post(
                self.url,
                data=self._envelope(corpo).encode("utf-8"),
                headers={"Content-Type": "application/soap+xml; charset=utf-8"},
                pkcs12_data=self.pfx,
                pkcs12_password=self.senha,
                timeout=60,
            )
        except Exception as exc:  # noqa: BLE001 - erro de transporte
            raise ConsultaError(
                f"Não foi possível falar com a SEFAZ ({type(exc).__name__}): {exc}"
            ) from exc

        if resposta.status_code != 200:
            raise ConsultaError(f"A SEFAZ respondeu HTTP {resposta.status_code}.")
        try:
            raiz = etree.fromstring(resposta.content)
        except etree.XMLSyntaxError as exc:
            raise ConsultaError("A SEFAZ devolveu uma resposta inválida.") from exc

        ret = None
        for no in raiz.iter():
            if _local(no).lower() == "retconsnf":
                ret = no
                break
        if ret is None:
            raise ConsultaError("A SEFAZ não devolveu o resultado da consulta.")

        cstat = _texto(ret, "cStat") or ""
        xmotivo = _texto(ret, "xMotivo") or ""
        if cstat != "100":
            raise ConsultaError(
                xmotivo or f"A SEFAZ recusou a consulta (cStat {cstat or '?'}).", cstat
            )

        # A resposta traz procNFe/nfeProc (ou um procNFe com a NFe dentro).
        for alvo in ("nfeproc", "procnfe", "nfe"):
            for no in ret.iter():
                if _local(no).lower() == alvo:
                    return etree.tostring(no, encoding="utf-8", xml_declaration=True)
        raise ConsultaError("A SEFAZ não devolveu o XML da NF-e.", "100")
