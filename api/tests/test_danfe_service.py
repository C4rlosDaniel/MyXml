"""DANFE local: parsedo do XML, autorização e limites (sem SEFAZ, sem persistência)."""

import pytest

from app.services import danfe_service as svc

XML_NFCE = b"""<?xml version="1.0" encoding="UTF-8"?>
<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe" versao="4.00">
<protNFe><infProt><cStat>100</cStat><nProt>123456789012345</nProt></infProt></protNFe>
<NFe><infNFe Id="NFe35261130720420000294650040000000821432513934" versao="4.00">
<ide><mod>65</mod><serie>4</serie><nNF>82</nNF><dhEmi>2026-11-03T11:35:17-03:00</dhEmi><tpEmis>1</tpEmis></ide>
<emit><CNPJ>30720420000294</CNPJ><xNome>EMPRESA TESTE LTDA</xNome><xFant>TESTE</xFant><IE>123</IE>
<xLgr>RUA A</xLgr><nro>1</nro><xBairro>CENTRO</xBairro><xMun>CAMPOS</xMun><UF>SP</UF><CEP>12467056</CEP></emit>
<det nItem="1"><prod><cProd>1</cProd><xProd>PRODUTO A</xProd><qCom>2</qCom><uCom>UN</uCom><vUnCom>10.00</vUnCom><vProd>20.00</vProd></prod></det>
<total><ICMSTot><vProd>20.00</vProd><vNF>20.00</vNF><vTotTrib>5.00</vTotTrib></ICMSTot></total>
<pag><detPag><tPag>17</tPag><vPag>20.00</vPag></detPag><vTroco>1.00</vTroco></pag>
</infNFe><infNFeSupl><qrCode>https://nfce.example/qr?p=abc</qrCode><urlChave>https://nfce.example/consulta</urlChave></infNFeSupl>
</NFe></nfeProc>"""


def test_dados_cupom_nfce():
    d = svc.dados_cupom(XML_NFCE)
    assert d["modelo"] == "65"
    assert d["numero"] == "82"
    assert len(d["itens"]) == 1
    assert d["itens"][0]["descricao"] == "PRODUTO A"
    assert d["pagamentos"][0]["valor"] == "20.00"
    assert d["pagamentos"][0]["forma"] == "PIX"
    assert d["troco"] == "1.00"
    assert "RUA A, 1" in d["emitente"]["endereco_completo"]
    assert d["qr_code"].startswith("https://nfce.example/qr")
    assert d["url_chave"] == "https://nfce.example/consulta"
    assert d["consumidor"] is None


def test_validar_autorizado_aceita_cstat_100():
    assert svc.validar_autorizado(XML_NFCE)["cstat"] == "100"


def test_validar_autorizado_rejeita_sem_protocolo():
    xml = XML_NFCE.replace(b"<protNFe><infProt><cStat>100</cStat><nProt>123456789012345</nProt></infProt></protNFe>", b"")
    with pytest.raises(svc.DanfeIndisponivel) as e:
        svc.validar_autorizado(xml)
    assert e.value.classe == "nao_autorizado"


def test_carregar_xml_bloqueia_resumo_e_sem_caminho():
    with pytest.raises(svc.DanfeIndisponivel) as e:
        svc.carregar_xml({"documento_nivel": "resumo"}, "resumo")
    assert e.value.classe == "resumo"
    with pytest.raises(svc.DanfeIndisponivel) as e:
        svc.carregar_xml({"documento_nivel": "completo"}, "completo")
    assert e.value.classe == "xml_ausente"


def test_limite_lote():
    assert svc.LIMITE_LOTE == 50
