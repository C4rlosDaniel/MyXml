"""Consulta de NF-e emitida — respostas SOAP simuladas, sem rede."""

from __future__ import annotations

import pytest

from app.config import settings
from app.services import nfe_consulta

CHAVE = "35261130720420000294550010000000011000000019"

XML_NFE = f"""<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe" versao="4.00">
<NFe><infNFe Id="NFe{CHAVE}" versao="4.00">
<ide><cUF>35</cUF><nNF>42</nNF><serie>1</serie><dhEmi>2026-11-18T14:32:00-03:00</dhEmi></ide>
<total><ICMSTot><vNF>258.90</vNF></ICMSTot></total>
<emit><CNPJ>30720420000294</CNPJ></emit>
<dest><CNPJ>12345678000190</CNPJ></dest>
</infNFe></NFe>
<protNFe><infProt><chNFe>{CHAVE}</chNFe><cStat>100</cStat></infProt></protNFe>
</nfeProc>"""


def _resposta(cstat: str, xmotivo: str, com_xml: bool = True) -> bytes:
    xml = f"<procNFe>{XML_NFE}</procNFe>" if com_xml else ""
    return f"""<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:soap="http://www.w3.org/2003/05/soap-envelope">
  <soap:Body>
    <nfeConsultaNFResponse xmlns="http://www.portalfiscal.inf.br/nfe/wsdl/NFeConsultaProtocolo4">
      <retConsNF xmlns="http://www.portalfiscal.inf.br/nfe" versao="4.00">
        <tpAmb>2</tpAmb><verAplic>1.0</verAplic>
        <cStat>{cstat}</cStat><xMotivo>{xmotivo}</xMotivo>
        <cUF>35</cUF><chNFe>{CHAVE}</chNFe>
        {xml}
      </retConsNF>
    </nfeConsultaNFResponse>
  </soap:Body>
</soap:Envelope>""".encode("utf-8")


class FakeHttpResponse:
    def __init__(self, content: bytes, status_code: int = 200):
        self.content = content
        self.status_code = status_code


def _cliente(monkeypatch, resposta: bytes) -> nfe_consulta.ConsultaProtocoloClient:
    capturado: dict = {}

    def fake_post(url, data=None, **kwargs):
        capturado["url"] = url
        capturado["data"] = data.decode("utf-8")
        capturado["kwargs"] = kwargs
        return FakeHttpResponse(resposta)

    monkeypatch.setattr(
        nfe_consulta.certificate_vault, "load", lambda _empresa: (b"pfx", "senha")
    )
    monkeypatch.setattr(nfe_consulta.requests_pkcs12, "post", fake_post)
    return nfe_consulta.ConsultaProtocoloClient("empresa-1"), capturado


def test_urls_e_ambiente(monkeypatch):
    monkeypatch.setattr(settings, "nfe_env", "homologacao")
    assert "homologacao.nfe.fazenda.sp.gov.br" in nfe_consulta.base_url()
    assert nfe_consulta.ambiente() == 2
    monkeypatch.setattr(settings, "nfe_env", "producao")
    assert "nfe.fazenda.sp.gov.br/ws/nfeconsultaprotocolo4.asmx" in nfe_consulta.base_url()
    assert nfe_consulta.ambiente() == 1


def test_normalizar_chave_aceita_pontuacao_e_rejeita_curta():
    assert nfe_consulta.normalizar_chave(CHAVE) == CHAVE
    assert nfe_consulta.normalizar_chave(f"{CHAVE[:4]}.{CHAVE[4:]}") == CHAVE
    with pytest.raises(nfe_consulta.ConsultaError):
        nfe_consulta.normalizar_chave("1234")


def test_consulta_por_chave_devolve_xml(monkeypatch):
    cliente, capturado = _cliente(
        monkeypatch, _resposta("100", "Autorizado o uso da NF-e")
    )

    xml = cliente.consultar(CHAVE)

    assert b"30720420000294" in xml
    assert f"<chNFe>{CHAVE}</chNFe>" in capturado["data"]
    assert "<xServ>CONSULTAR</xServ>" in capturado["data"]
    assert "<tpAmb>2</tpAmb>" in capturado["data"]
    assert "homologacao.nfe.fazenda.sp.gov.br" in capturado["url"]
    assert capturado["kwargs"]["pkcs12_data"] == b"pfx"


def test_rejeicao_217_vira_erro_com_cstat(monkeypatch):
    cliente, _ = _cliente(
        monkeypatch, _resposta("217", "Rejeição: NF-e não consta na base de dados da SEFAZ")
    )
    with pytest.raises(nfe_consulta.ConsultaError) as excinfo:
        cliente.consultar(CHAVE)
    assert excinfo.value.cstat == "217"
    assert "não consta" in str(excinfo.value)


def test_resposta_autorizada_sem_xml_vira_erro(monkeypatch):
    cliente, _ = _cliente(monkeypatch, _resposta("100", "Autorizado o uso da NF-e", False))
    with pytest.raises(nfe_consulta.ConsultaError):
        cliente.consultar(CHAVE)
