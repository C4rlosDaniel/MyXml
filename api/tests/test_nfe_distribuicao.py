"""Cliente da Distribuição DFe da NF-e — respostas SOAP simuladas, sem rede."""

from __future__ import annotations

import base64
import gzip

import pytest

from app.config import settings
from app.services import nfe_distribuicao as dist

CHAVE = "35261130720420000294550010000000011000000019"
CNPJ = "30720420000294"

RESUMO = f"""<?xml version="1.0" encoding="UTF-8"?>
<resNFe xmlns="http://www.portalfiscal.inf.br/nfe" versao="1.01">
  <chNFe>{CHAVE}</chNFe><dhEmi>2026-11-18T14:32:00-03:00</dhEmi>
  <vNF>258.90</vNF><CNPJDest>{CNPJ}</CNPJDest>
</resNFe>""".encode("utf-8")

NFE_COMPLETA = f"""<?xml version="1.0" encoding="UTF-8"?>
<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe" versao="4.00">
  <NFe><infNFe Id="NFe{CHAVE}" versao="4.00">
    <ide><cUF>35</cUF><nNF>42</nNF><serie>1</serie><dhEmi>2026-11-18T14:32:00-03:00</dhEmi></ide>
    <total><ICMSTot><vNF>258.90</vNF></ICMSTot></total>
    <emit><CNPJ>12345678000190</CNPJ></emit>
    <dest><CNPJ>{CNPJ}</CNPJ></dest>
  </infNFe></NFe>
  <protNFe><infProt><chNFe>{CHAVE}</chNFe><cStat>100</cStat></infProt></protNFe>
</nfeProc>""".encode("utf-8")


def _resposta(
    cstat: str,
    xmotivo: str = "",
    documentos: tuple[tuple[int, str, bytes], ...] = (),
    ultimo_nsu: int = 0,
    max_nsu: int = 0,
) -> bytes:
    doc_zip = "".join(
        f'<docZip NSU="{nsu:015d}" schema="{schema}">'
        f"{base64.b64encode(gzip.compress(xml)).decode('ascii')}</docZip>"
        for nsu, schema, xml in documentos
    )
    lote = f"<loteDistDFeInt>{doc_zip}</loteDistDFeInt>" if doc_zip else ""
    return f"""<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:soap="http://www.w3.org/2003/05/soap-envelope">
  <soap:Body>
    <nfeDistDFeInteresseResponse xmlns="http://www.portalfiscal.inf.br/nfe/wsdl/NFeDistribuicaoDFe">
      <retDistDFeInt xmlns="http://www.portalfiscal.inf.br/nfe" versao="1.01">
        <tpAmb>2</tpAmb><verAplic>1.0</verAplic>
        <cStat>{cstat}</cStat><xMotivo>{xmotivo}</xMotivo>
        <dhResp>2026-11-19T10:00:00-03:00</dhResp>
        <ultNSU>{ultimo_nsu:015d}</ultNSU><maxNSU>{max_nsu:015d}</maxNSU>
        {lote}
      </retDistDFeInt>
    </nfeDistDFeInteresseResponse>
  </soap:Body>
</soap:Envelope>""".encode("utf-8")


class FakeHttpResponse:
    def __init__(self, content: bytes, status_code: int = 200):
        self.content = content
        self.status_code = status_code


def _cliente(monkeypatch, resposta: bytes) -> dist.DistribuicaoClient:
    capturado: dict = {}

    def fake_post(url, data=None, **kwargs):
        capturado["url"] = url
        capturado["data"] = data.decode("utf-8")
        capturado["kwargs"] = kwargs
        return FakeHttpResponse(resposta)

    monkeypatch.setattr(dist.certificate_vault, "load", lambda _empresa: (b"pfx", "senha"))
    monkeypatch.setattr(dist.requests_pkcs12, "post", fake_post)
    cliente = dist.DistribuicaoClient("empresa-1", "30.720.420/0002-94")
    return cliente


def test_dist_nsu_usa_cnpj_uf_ambiente_e_descompacta(monkeypatch):
    resposta = _resposta(
        "138",
        "Documento(s) localizado(s)",
        ((7, "resNFe_v1.01.xsd", RESUMO),),
        ultimo_nsu=7,
        max_nsu=9,
    )
    cliente = _cliente(monkeypatch, resposta)

    resultado = cliente.consultar(6)

    assert "hom1.nfe.fazenda.gov.br" in cliente.url
    assert resultado.cstat == "138"
    assert resultado.ultimo_nsu == 7
    assert resultado.max_nsu == 9
    assert len(resultado.documentos) == 1
    assert resultado.documentos[0].xml == RESUMO
    assert resultado.documentos[0].eh_resumo is True
    assert dist.extrair_chave(resultado.documentos[0].xml) == CHAVE


def test_corpo_dist_nsu_esta_correto(monkeypatch):
    capturado: dict = {}

    def fake_post(_url, data=None, **_kwargs):
        capturado["data"] = data.decode("utf-8")
        return FakeHttpResponse(_resposta("137", "Nenhum documento localizado"))

    monkeypatch.setattr(dist.certificate_vault, "load", lambda _empresa: (b"pfx", "senha"))
    monkeypatch.setattr(dist.requests_pkcs12, "post", fake_post)
    cliente = dist.DistribuicaoClient("empresa-1", CNPJ)

    cliente.consultar(5)

    corpo = capturado["data"]
    assert "<CNPJ>30720420000294</CNPJ>" in corpo
    assert "<cUFAutor>35</cUFAutor>" in corpo
    assert "<tpAmb>2</tpAmb>" in corpo
    assert "<ultNSU>000000000000005</ultNSU>" in corpo
    assert "<distNSU>" in corpo


def test_cstat_137_e_fim_de_fila(monkeypatch):
    cliente = _cliente(monkeypatch, _resposta("137", "Nenhum documento localizado"))
    resposta = cliente.consultar(99)
    assert resposta.vazia is True
    assert resposta.documentos == []


def test_cstat_589_tambem_e_fim_de_fila(monkeypatch):
    cliente = _cliente(monkeypatch, _resposta("589", "NSU acima do máximo"))
    assert cliente.consultar(99).vazia is True


def test_consulta_chave_devolve_xml_completo(monkeypatch):
    capturado: dict = {}

    def fake_post(_url, data=None, **_kwargs):
        capturado["data"] = data.decode("utf-8")
        return FakeHttpResponse(
            _resposta("138", "Documento(s) localizado(s)", ((8, "procNFe_v4.00.xsd", NFE_COMPLETA),))
        )

    monkeypatch.setattr(dist.certificate_vault, "load", lambda _empresa: (b"pfx", "senha"))
    monkeypatch.setattr(dist.requests_pkcs12, "post", fake_post)
    cliente = dist.DistribuicaoClient("empresa-1", CNPJ)

    assert cliente.consultar_chave(CHAVE) == NFE_COMPLETA
    assert f"<chNFe>{CHAVE}</chNFe>" in capturado["data"]
    assert "<consChNFe>" in capturado["data"]
    assert "<distNSU>" not in capturado["data"]


def test_rejeicao_641_vira_erro_com_cstat(monkeypatch):
    cliente = _cliente(monkeypatch, _resposta("641", "Rejeicao: NF-e indisponível para o emitente"))
    with pytest.raises(dist.DistribuicaoError) as excinfo:
        cliente.consultar_chave(CHAVE)
    assert excinfo.value.cstat == "641"
    assert "indisponível" in str(excinfo.value)


def test_interpretar_documento_extrai_campos():
    doc = dist.interpretar_documento(NFE_COMPLETA)
    assert doc.chave == CHAVE
    assert doc.numero == "42"
    assert doc.serie == "1"
    assert doc.valor == 258.9
    assert doc.emitente_cnpj == "12345678000190"
    assert doc.destinatario_cnpj == CNPJ
    assert doc.situacao == "autorizada"
    assert doc.emitida_em is not None and doc.emitida_em.startswith("2026-11-18")


def test_ambientes(monkeypatch):
    monkeypatch.setattr(settings, "nfe_env", "homologacao")
    assert "hom1.nfe.fazenda.gov.br" in dist.base_url()
    assert dist.ambiente() == 2
    monkeypatch.setattr(settings, "nfe_env", "producao")
    assert "www1.nfe.fazenda.gov.br" in dist.base_url()
    assert dist.ambiente() == 1


def test_cnpj_invalido_nao_faz_chamada(monkeypatch):
    def falha(*_args, **_kwargs):
        raise AssertionError("não deveria chamar a rede")

    monkeypatch.setattr(dist.certificate_vault, "load", lambda _empresa: (b"pfx", "senha"))
    monkeypatch.setattr(dist.requests_pkcs12, "post", falha)
    with pytest.raises(dist.DistribuicaoError):
        dist.DistribuicaoClient("empresa-1", "123")
