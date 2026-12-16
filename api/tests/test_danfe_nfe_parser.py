from app.services import danfe_service as svc


XML_NFE = b"""<?xml version="1.0" encoding="UTF-8"?>
<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe" versao="4.00">
  <NFe>
    <infNFe Id="NFe35260903034819000168550010000371111232915038" versao="4.00">
      <ide><cUF>35</cUF><natOp>VENDA</natOp><mod>55</mod><serie>1</serie><nNF>37111</nNF>
        <dhEmi>2026-09-17T17:27:42+00:00</dhEmi><tpNF>1</tpNF><tpAmb>1</tpAmb></ide>
      <emit><CNPJ>03034819000168</CNPJ><xNome>EMPRESA TESTE LTDA</xNome><xFant>TESTE</xFant><IE>123456</IE>
        <enderEmit><xLgr>Rua A</xLgr><nro>10</nro><xBairro>Centro</xBairro><xMun>Pirassununga</xMun><UF>SP</UF><CEP>13630000</CEP></enderEmit>
      </emit>
      <dest><CNPJ>54851191000124</CNPJ><xNome>CLUBE PIRASSUNUNGA</xNome><IE>999</IE>
        <enderDest><xLgr>Rua B</xLgr><nro>20</nro><xBairro>Centro</xBairro><xMun>Pirassununga</xMun><UF>SP</UF><CEP>13630001</CEP></enderDest>
      </dest>
      <det nItem="1"><prod><cProd>ABC</cProd><xProd>Produto &amp; Especial</xProd><NCM>01012100</NCM><CFOP>5102</CFOP>
        <uCom>UN</uCom><qCom>2.0000</qCom><vUnCom>10.50</vUnCom><vProd>21.00</vProd></prod>
        <imposto><ICMS><ICMS00><CST>00</CST><vBC>21.00</vBC><pICMS>18.00</pICMS><vICMS>3.78</vICMS></ICMS00></ICMS></imposto>
      </det>
      <total><ICMSTot><vBC>21.00</vBC><vICMS>3.78</vICMS><vProd>21.00</vProd><vNF>21.00</vNF><vTotTrib>4.20</vTotTrib></ICMSTot></total>
      <transp><modFrete>9</modFrete></transp>
      <infAdic><infCpl>Linha um &amp; linha dois</infCpl></infAdic>
    </infNFe>
  </NFe>
  <protNFe><infProt><tpAmb>1</tpAmb><verAplic>1</verAplic><chNFe>35260903034819000168550010000371111232915038</chNFe>
    <dhRecbto>2026-09-17T17:28:00-03:00</dhRecbto><nProt>135260000000001</nProt><cStat>100</cStat></infProt></protNFe>
</nfeProc>"""


def test_dados_nfe_mapeia_emitente_itens_totais_e_protocolo() -> None:
    dados = svc.dados_nfe(XML_NFE, "35260903034819000168550010000371111232915038")

    assert svc.modelo_xml(XML_NFE) == "55"
    assert dados["emitente"]["nome"] == "EMPRESA TESTE LTDA"
    assert dados["destinatario"]["nome"] == "CLUBE PIRASSUNUNGA"
    assert dados["itens"][0]["descricao"] == "Produto & Especial"
    assert dados["itens"][0]["cst"] == "00"
    assert dados["totais"]["total"] == "21.00"
    assert dados["protocolo"]["numero"] == "135260000000001"
    assert dados["informacoes_complementares"] == "Linha um & linha dois"


def test_modelo_desconhecido_nao_forca_nfc_e() -> None:
    xml = XML_NFE.replace(b"<mod>55</mod>", b"<mod>99</mod>")
    assert svc.modelo_xml(xml, "35260903034819000168550010000371111232915038") == "55"
