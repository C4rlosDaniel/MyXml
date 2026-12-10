from __future__ import annotations

import base64
import logging
from datetime import datetime, timezone
from dataclasses import dataclass

import requests_pkcs12
from lxml import etree
from cryptography.hazmat.primitives.serialization import pkcs12

from app.config import settings
from app.services import certificate_vault

log = logging.getLogger("myxml.nfe_manifestacao")

NS_NFE = "http://www.portalfiscal.inf.br/nfe"
NS_WSDL = "http://www.portalfiscal.inf.br/nfe/wsdl/NFeRecepcaoEvento4"
NS_SOAP12 = "http://www.w3.org/2003/05/soap-envelope"
NS_DS = "http://www.w3.org/2000/09/xmldsig#"

URLS = {
    "producao": "https://www.nfe.fazenda.gov.br/NFeRecepcaoEvento4/NFeRecepcaoEvento4.asmx",
    "homologacao": "https://hom.nfe.fazenda.gov.br/NFeRecepcaoEvento4/NFeRecepcaoEvento4.asmx",
}

DESC_EVENTO = {
    "210200": "Confirmacao da Operacao",
    "210210": "Ciencia da Operacao",
    "210220": "Desconhecimento da Operacao",
    "210240": "Operacao nao Realizada",
}


class ManifestacaoError(RuntimeError):
    def __init__(self, message: str, *, cstat: str | None = None):
        super().__init__(message)
        self.cstat = cstat


@dataclass
class ManifestacaoResult:
    cstat: str
    xmotivo: str
    protocolo: str | None
    xml_resposta: str


def _limpar_cnpj(valor: str | None) -> str:
    return "".join(ch for ch in str(valor or "") if ch.isdigit())


def _ambiente() -> str:
    ambiente = (settings.nfe_env or "producao").strip().lower()
    return ambiente if ambiente in URLS else "producao"


def _tp_amb() -> str:
    return "1" if _ambiente() == "producao" else "2"


def _url() -> str:
    return URLS[_ambiente()]


def _agora_iso() -> str:
    # formato aceito pela SEFAZ: -03:00 / UTC offset
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _extrair_key_cert(pfx_bytes: bytes, senha: str):
    key, cert, _chain = pkcs12.load_key_and_certificates(pfx_bytes, senha.encode("utf-8"))
    if key is None or cert is None:
        raise ManifestacaoError("Certificado A1 invalido (sem chave/cert).")
    return key, cert


def _assinar_evento(evento: etree._Element, pfx_bytes: bytes, senha: str) -> etree._Element:
    """Assina o elemento <evento> (infEvento deve ter Id)."""
    try:
        from signxml import XMLSigner, methods
    except Exception as exc:
        raise ManifestacaoError(f"Dependencia de assinatura indisponivel: {exc}") from exc

    key, cert = _extrair_key_cert(pfx_bytes, senha)
    signer = XMLSigner(
        method=methods.enveloped,
        signature_algorithm="rsa-sha1",
        digest_algorithm="sha1",
        c14n_algorithm="http://www.w3.org/TR/2001/REC-xml-c14n-20010315",
    )
    # signxml espera cert em PEM
    from cryptography.hazmat.primitives import serialization
    cert_pem = cert.public_bytes(serialization.Encoding.PEM)
    key_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    signed = signer.sign(evento, key=key_pem, cert=cert_pem, reference_uri="#" + evento.find(f"{{{NS_NFE}}}infEvento").get("Id"))
    return signed


def _montar_evento(*, cnpj: str, chave: str, tp_evento: str, n_seq_evento: int = 1, x_just: str | None = None) -> etree._Element:
    cnpj = _limpar_cnpj(cnpj)
    chave = "".join(ch for ch in str(chave or "") if ch.isdigit())
    if len(cnpj) != 14:
        raise ManifestacaoError("CNPJ invalido para manifestacao.")
    if len(chave) != 44:
        raise ManifestacaoError("Chave NF-e invalida para manifestacao.")
    desc = DESC_EVENTO.get(tp_evento)
    if not desc:
        raise ManifestacaoError("Tipo de evento de manifestacao invalido.")

    event_id = f"ID{tp_evento}{chave}{n_seq_evento:02d}"
    evento = etree.Element(f"{{{NS_NFE}}}evento", versao="1.00")
    inf = etree.SubElement(evento, f"{{{NS_NFE}}}infEvento", Id=event_id)
    etree.SubElement(inf, f"{{{NS_NFE}}}cOrgao").text = "91"
    etree.SubElement(inf, f"{{{NS_NFE}}}tpAmb").text = _tp_amb()
    etree.SubElement(inf, f"{{{NS_NFE}}}CNPJ").text = cnpj
    etree.SubElement(inf, f"{{{NS_NFE}}}chNFe").text = chave
    etree.SubElement(inf, f"{{{NS_NFE}}}dhEvento").text = _agora_iso()
    etree.SubElement(inf, f"{{{NS_NFE}}}tpEvento").text = tp_evento
    etree.SubElement(inf, f"{{{NS_NFE}}}nSeqEvento").text = str(n_seq_evento)
    etree.SubElement(inf, f"{{{NS_NFE}}}verEvento").text = "1.00"
    det = etree.SubElement(inf, f"{{{NS_NFE}}}detEvento", versao="1.00")
    etree.SubElement(det, f"{{{NS_NFE}}}descEvento").text = desc
    if tp_evento == "210240" and x_just:
        etree.SubElement(det, f"{{{NS_NFE}}}xJust").text = x_just.strip()[:255]
    return evento


def _montar_envelope(evento_assinado: etree._Element) -> bytes:
    env_evento = etree.Element(f"{{{NS_NFE}}}envEvento", versao="1.00")
    etree.SubElement(env_evento, f"{{{NS_NFE}}}idLote").text = datetime.now().strftime("%Y%m%d%H%M%S%f")[:15]
    env_evento.append(evento_assinado)

    envelope = etree.Element(f"{{{NS_SOAP12}}}Envelope")
    body = etree.SubElement(envelope, f"{{{NS_SOAP12}}}Body")
    nfe_dados = etree.SubElement(body, f"{{{NS_WSDL}}}nfeDadosMsg")
    nfe_dados.append(env_evento)
    return etree.tostring(envelope, encoding="utf-8", xml_declaration=True)


def _texto(node: etree._Element | None, tag: str) -> str | None:
    if node is None:
        return None
    el = node.find(f".//{{{NS_NFE}}}{tag}")
    return el.text.strip() if el is not None and el.text else None


def _parse_retorno(xml_bytes: bytes) -> ManifestacaoResult:
    try:
        root = etree.fromstring(xml_bytes)
    except Exception as exc:
        raise ManifestacaoError(f"Resposta invalida da SEFAZ (evento): {exc}") from exc
    ret_evento = root.find(f".//{{{NS_NFE}}}retEvento")
    if ret_evento is None:
        # algumas respostas trazem cStat no retEnvEvento
        cstat = _texto(root, "cStat") or ""
        xmotivo = _texto(root, "xMotivo") or "Resposta sem retEvento."
        raise ManifestacaoError(f"SEFAZ rejeitou o evento: {cstat} - {xmotivo}".strip(), cstat=cstat or None)
    inf = ret_evento.find(f"{{{NS_NFE}}}infEvento")
    cstat = _texto(inf, "cStat") or _texto(ret_evento, "cStat") or ""
    xmotivo = _texto(inf, "xMotivo") or _texto(ret_evento, "xMotivo") or ""
    protocolo = _texto(inf, "nProt")
    return ManifestacaoResult(cstat=cstat, xmotivo=xmotivo, protocolo=protocolo, xml_resposta=xml_bytes.decode("utf-8", errors="replace"))


def enviar_manifestacao(*, company_id: str, cnpj: str, chave: str, tp_evento: str = "210210", n_seq_evento: int = 1, x_just: str | None = None) -> ManifestacaoResult:
    """Transmite evento de manifestação do destinatário (NF-e modelo 55) via SEFAZ.

    Usa certificado A1 da empresa (mTLS + assinatura XML). Não loga segredos.
    """
    pfx_bytes, senha = certificate_vault.load(company_id)
    evento = _montar_evento(cnpj=cnpj, chave=chave, tp_evento=tp_evento, n_seq_evento=n_seq_evento, x_just=x_just)
    evento_assinado = _assinar_evento(evento, pfx_bytes, senha)
    envelope = _montar_envelope(evento_assinado)

    try:
        resp = requests_pkcs12.post(
            _url(),
            data=envelope,
            headers={"Content-Type": f"application/soap+xml; charset=utf-8"},
            pkcs12_data=pfx_bytes,
            pkcs12_password=senha,
            timeout=45,
        )
    except Exception as exc:
        raise ManifestacaoError(f"Falha de comunicacao com SEFAZ (evento): {exc}") from exc

    if resp.status_code >= 400:
        raise ManifestacaoError(f"SEFAZ retornou HTTP {resp.status_code} no evento.", cstat=str(resp.status_code))

    result = _parse_retorno(resp.content)
    # 135 = Evento registrado e vinculado a NF-e; 136 = Evento registrado, mas não vinculado
    if result.cstat not in {"135", "136"}:
        raise ManifestacaoError(f"SEFAZ rejeitou manifestacao: {result.cstat} - {result.xmotivo}".strip(), cstat=result.cstat)
    return result
