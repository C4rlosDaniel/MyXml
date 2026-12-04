from __future__ import annotations

from datetime import datetime
from decimal import Decimal

import pytest

from app.config import settings
from app.sped.audit import AuditDocument, audit_documents, resumo
from app.sped.generator import CompanyInfo, EfdDocument, generate_efd
from app.sped.parser import (
    ParsedEvent,
    XmlInvalido,
    extract_events_from_text,
    parse_xml,
)
from app.sped.service import parse_periodo

CHAVE_NFCE = "35261107053106000100650010000001091711853222"
CHAVE_NFE = "35261111222333000181550010000000011000000010"
PERIODO = {
    "ano": 2026,
    "mes": 11,
    "dt_ini": "2026-11-01",
    "dt_fin": "2026-11-30",
}


def _xml(
    *,
    chave: str = CHAVE_NFCE,
    modelo: str = "65",
    serie: str = "1",
    numero: str = "109",
    ncm: str = "21069090",
    cfop: str = "5102",
    csosn: str = "102",
    cst: str = "",
    v_bc: str = "0.00",
    p_icms: str = "0.00",
    v_icms: str = "0.00",
    v_prod: str = "10.00",
    v_desc: str = "0.00",
    v_frete: str = "0.00",
    v_nf: str = "10.00",
    emitente_cnpj: str = "07053106000100",
    destinatario_cnpj: str = "",
    destinatario_cpf: str = "12345678909",
    comentario: bool = False,
) -> bytes:
    icms = (
        f"<ICMS><ICMS{'00' if cst else 'SN102'}>"
        f"<orig>0</orig>"
        f"{f'<CST>{cst}</CST>' if cst else f'<CSOSN>{csosn}</CSOSN>'}"
        f"<vBC>{v_bc}</vBC><pICMS>{p_icms}</pICMS><vICMS>{v_icms}</vICMS>"
        f"</ICMS{'00' if cst else 'SN102'}></ICMS>"
    )
    if comentario:
        icms = icms.replace("</ICMS>", "<!-- comentario no ICMS --></ICMS>")
    dest = (
        f"<dest><CNPJ>{destinatario_cnpj}</CNPJ><xNome>CLIENTE</xNome>"
        "<indIEDest>9</indIEDest></dest>"
        if destinatario_cnpj
        else f"<dest><CPF>{destinatario_cpf}</CPF><xNome>CONSUMIDOR</xNome>"
        "<indIEDest>9</indIEDest></dest>"
    )
    total_comment = "<!-- comentario no total -->" if comentario else ""
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe" versao="4.00">
  <NFe><infNFe Id="NFe{chave}" versao="4.00">
    <ide>
      <cUF>35</cUF><cNF>12345678</cNF><natOp>VENDA</natOp>
      <mod>{modelo}</mod><serie>{serie}</serie><nNF>{numero}</nNF>
      <dhEmi>2026-11-04T12:00:00-03:00</dhEmi><tpNF>1</tpNF>
      <idDest>1</idDest><cMunFG>3550308</cMunFG><tpImp>4</tpImp>
      <tpEmis>1</tpEmis><cDV>2</cDV><tpAmb>1</tpAmb><finNFe>1</finNFe>
      <indFinal>1</indFinal><indPres>1</indPres><procEmi>0</procEmi>
      <verProc>teste</verProc>
    </ide>
    <emit>
      <CNPJ>{emitente_cnpj}</CNPJ><xNome>EMITENTE TESTE</xNome>
      <xFant>TESTE</xFant>
      <enderEmit>
        <xLgr>RUA TESTE</xLgr><nro>1</nro><xBairro>CENTRO</xBairro>
        <cMun>3550308</cMun><xMun>SAO PAULO</xMun><UF>SP</UF>
        <CEP>01001000</CEP>
      </enderEmit>
      <IE>536118896111</IE><CRT>1</CRT>
    </emit>
    {dest}
    <det nItem="1">
      <prod>
        <cProd>1</cProd><cEAN></cEAN><xProd>PASTEL</xProd>
        <NCM>{ncm}</NCM><CFOP>{cfop}</CFOP><uCom>UN</uCom>
        <qCom>1.0000</qCom><vUnCom>{v_prod}</vUnCom><vProd>{v_prod}</vProd>
        <vDesc>{v_desc}</vDesc><vFrete>{v_frete}</vFrete><vSeg>0.00</vSeg>
        <vOutro>0.00</vOutro><cEANTrib></cEANTrib><uTrib>UN</uTrib>
        <qTrib>1.0000</qTrib><vUnTrib>{v_prod}</vUnTrib><indTot>1</indTot>
      </prod>
      <imposto>{icms}</imposto>
    </det>
    <total><ICMSTot>{total_comment}
      <vBC>{v_bc}</vBC><vICMS>{v_icms}</vICMS><vProd>{v_prod}</vProd>
      <vFrete>{v_frete}</vFrete><vSeg>0.00</vSeg><vDesc>{v_desc}</vDesc>
      <vIPI>0.00</vIPI><vPIS>0.00</vPIS><vCOFINS>0.00</vCOFINS>
      <vOutro>0.00</vOutro><vNF>{v_nf}</vNF>
    </ICMSTot></total>
    <transp><modFrete>9</modFrete></transp>
    <pag><detPag><indPag>0</indPag><tPag>01</tPag><vPag>{v_nf}</vPag></detPag></pag>
  </infNFe></NFe>
  <protNFe><infProt><chNFe>{chave}</chNFe><cStat>100</cStat>
    <xMotivo>Autorizado</xMotivo><nProt>13526000000000001</nProt></infProt></protNFe>
</nfeProc>""".encode("utf-8")


def _evento(chave: str = CHAVE_NFCE) -> bytes:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<procEventoNFe xmlns="http://www.portalfiscal.inf.br/nfe" versao="1.00">
  <evento versao="1.00"><infEvento Id="ID110111{chave}01">
    <cOrgao>35</cOrgao><tpAmb>1</tpAmb><CNPJ>07053106000100</CNPJ>
    <chNFe>{chave}</chNFe><dhEvento>2026-11-10T23:26:23-03:00</dhEvento>
    <tpEvento>110111</tpEvento><nSeqEvento>1</nSeqEvento>
    <detEvento versao="1.00"><descEvento>Cancelamento</descEvento>
      <nProt>13526007759398036</nProt><xJust>Cancelado pelo Contribuinte</xJust>
    </detEvento>
  </infEvento></evento>
</procEventoNFe>""".encode("utf-8")


def _company(perfil: str = "C", regime: str = "simples") -> CompanyInfo:
    return CompanyInfo(
        cnpj="07053106000100",
        nome="CRISTIANO OLIVEIRA MARTINS LANCHONETE",
        fantasia="CRIS",
        uf="SP",
        ie="536118896111",
        cod_mun="3550308",
        cep="01001000",
        endereco="RUA TESTE",
        numero="1",
        bairro="CENTRO",
        perfil=perfil,
        ind_ativ="1",
        cod_fin="0",
        regime=regime,
    )


def _fields(line: str) -> list[str]:
    # Não usar strip("|"): ele removeria os campos vazios do fim da linha.
    partes = line.split("|")
    assert partes[0] == "" and partes[-1] == ""
    return partes[1:-1]


def _lines(content: str, reg: str) -> list[str]:
    return [linha for linha in content.splitlines() if linha.startswith(f"|{reg}|")]


def test_parse_nfce_extrai_campos_e_itens():
    parsed = parse_xml(_xml())
    assert parsed.chave == CHAVE_NFCE
    assert parsed.modelo == "65"
    assert parsed.serie == "1"
    assert parsed.numero == "109"
    assert parsed.situacao == "autorizada"
    assert parsed.valor == Decimal("10.00")
    assert len(parsed.itens) == 1
    item = parsed.itens[0]
    assert item.ncm == "21069090"
    assert item.cfop == "5102"
    assert item.csosn == "102"
    assert item.v_prod == Decimal("10.00")
    assert parsed.total["vProd"] == Decimal("10.00")
    assert not parsed.cancelada


def test_parser_ignora_comentarios_no_xml():
    parsed = parse_xml(_xml(comentario=True))
    assert parsed.total["vProd"] == Decimal("10.00")
    assert parsed.itens[0].csosn == "102"


def test_parser_rejeita_xml_sem_infnfe():
    with pytest.raises(XmlInvalido):
        parse_xml(b"<root><foo/></root>")


def test_evento_de_cancelamento_marca_documento():
    parsed = parse_xml(_xml())
    eventos = extract_events_from_text(_evento().decode("utf-8"))
    assert len(eventos) == 1
    assert eventos[0].tp_evento == "110111"
    assert eventos[0].n_prot == "13526007759398036"
    parsed.eventos.extend(eventos)
    assert parsed.cancelada


def test_texto_de_nfe_nao_e_confundido_com_evento():
    assert extract_events_from_text(_xml().decode("utf-8")) == []


def test_auditoria_limpa_nao_gera_achados():
    parsed = parse_xml(_xml())
    documento = AuditDocument(
        source="nfce",
        document_id="doc-1",
        parsed=parsed,
        source_situacao="autorizada",
        situacao="autorizada",
    )
    achados = audit_documents(
        [documento], PERIODO, {"regime": "simples"}, inventory_available=True
    )
    assert achados == []


def test_auditoria_detecta_erros_de_item():
    parsed = parse_xml(
        _xml(
            ncm="",
            cfop="6102",
            csosn="999",
            v_bc="100.00",
            p_icms="18.00",
            v_icms="10.00",
            v_nf="10.00",
        )
    )
    documento = AuditDocument(
        source="nfce",
        document_id="doc-1",
        parsed=parsed,
        source_situacao="autorizada",
        situacao="autorizada",
    )
    achados = audit_documents(
        [documento], PERIODO, {"regime": "simples"}, inventory_available=True
    )
    codigos = {achado.code for achado in achados}
    assert "NCM_AUSENTE" in codigos
    assert "CFOP_INCOMPATIVEL" in codigos
    assert "CSOSN_INCOMPATIVEL" in codigos
    assert "ALIQUOTA_DIVERGENTE" in codigos


def test_auditoria_detecta_cancelamento_e_duplicidade():
    parsed = parse_xml(_xml())
    parsed.eventos.append(
        ParsedEvent(chave=parsed.chave, tp_evento="110111", n_seq=1)
    )
    documento = AuditDocument(
        source="nfce",
        document_id="doc-1",
        parsed=parsed,
        source_situacao="autorizada",
        situacao="autorizada",
    )
    outro = AuditDocument(
        source="nfce",
        document_id="doc-2",
        parsed=parsed,
        source_situacao="autorizada",
        situacao="autorizada",
    )
    achados = audit_documents(
        [documento, outro], PERIODO, {"regime": "simples"}, inventory_available=True
    )
    codigos = {achado.code for achado in achados}
    assert "DUPLICIDADE_CHAVE" in codigos
    assert "CANCELAMENTO_NORMALIZADO" in codigos
    assert "DOCUMENTO_CANCELADO" in codigos


def test_auditoria_detecta_cancelamento_sem_evento_local():
    parsed = parse_xml(_xml())
    parsed.situacao = "cancelada"
    documento = AuditDocument(
        source="nfce",
        document_id="doc-1",
        parsed=parsed,
        source_situacao="cancelada",
        situacao="cancelada",
    )
    achados = audit_documents(
        [documento], PERIODO, {"regime": "simples"}, inventory_available=True
    )
    codigos = {achado.code for achado in achados}
    assert "CANCELAMENTO_SEM_EVENTO" in codigos
    assert "DOCUMENTO_CANCELADO" in codigos


def test_auditoria_sem_documentos_e_sem_estoque():
    achados = audit_documents([], PERIODO, {"regime": "simples"})
    codigos = {achado.code for achado in achados}
    assert "SEM_DOCUMENTOS" in codigos
    assert "ESTOQUE_AUSENTE" in codigos
    assert resumo(achados)["alertas"] == 2


def test_geracao_perfil_c_c100_com_campos_nfce_vazios():
    parsed = parse_xml(_xml())
    gerado = generate_efd(
        _company("C"),
        PERIODO,
        [EfdDocument(source="nfce", parsed=parsed)],
    )
    linhas = gerado.content.splitlines()
    c100 = _fields(_lines(gerado.content, "C100")[0])
    assert len(c100) == 29
    assert c100[1] == "1"  # IND_OPER saída
    assert c100[2] == "0"  # IND_EMIT própria
    assert c100[3] == ""  # NFC-e sem COD_PART
    assert c100[4] == "65"
    assert c100[5] == "00"
    assert c100[8] == CHAVE_NFCE
    assert c100[11] == "10.00"  # VL_DOC
    assert c100[15] == "10.00"  # VL_MERC bruto
    assert c100[22:] == [""] * 7  # ST/IPI/PIS/COFINS não informados
    assert not _lines(gerado.content, "C170")
    assert not _lines(gerado.content, "C190")
    assert int(_fields(_lines(gerado.content, "9999")[0])[1]) == len(linhas)
    assert _lines(gerado.content, "9900")[0].startswith("|9900|0000|1|")


def test_geracao_cancelado_usa_c100_codsit_02_sem_filhos():
    parsed = parse_xml(_xml())
    eventos = extract_events_from_text(_evento().decode("utf-8"))
    parsed.eventos.extend(eventos)
    gerado = generate_efd(
        _company("A", "normal"),
        PERIODO,
        [
            EfdDocument(
                source="nfce",
                parsed=parsed,
                situacao="cancelada",
                source_situacao="autorizada",
            )
        ],
    )
    c100 = _fields(_lines(gerado.content, "C100")[0])
    assert len(c100) == 29
    assert c100[5] == "02"
    assert c100[9:] == [""] * 20
    assert not _lines(gerado.content, "C170")
    assert not _lines(gerado.content, "C190")


def test_geracao_nfe_recebida_perfil_a_tem_c170_e_c190():
    parsed = parse_xml(
        _xml(
            chave=CHAVE_NFE,
            modelo="55",
            numero="1",
            ncm="10063021",
            cfop="1102",
            csosn="",
            cst="00",
            v_bc="100.00",
            p_icms="18.00",
            v_icms="18.00",
            v_prod="100.00",
            v_nf="100.00",
            emitente_cnpj="11222333000181",
            destinatario_cnpj="07053106000100",
        )
    )
    gerado = generate_efd(
        _company("A", "normal"),
        PERIODO,
        [EfdDocument(source="nfe_recebida", parsed=parsed)],
    )
    c100 = _fields(_lines(gerado.content, "C100")[0])
    assert c100[1] == "0"  # entrada
    assert c100[2] == "1"  # terceiros
    assert c100[3].startswith("P11222333000181")
    c170 = _fields(_lines(gerado.content, "C170")[0])
    assert len(c170) == 38
    assert c170[6] == "100.00"  # VL_ITEM bruto
    assert c170[7] == "0.00"  # VL_DESC
    c190 = _fields(_lines(gerado.content, "C190")[0])
    assert len(c190) == 12
    assert c190[4] == "100.00"  # VL_OPR
    assert _lines(gerado.content, "0150")
    assert _lines(gerado.content, "0200")


def test_geracao_nfce_perfil_a_nao_gera_c170():
    parsed = parse_xml(_xml())
    gerado = generate_efd(
        _company("A", "simples"),
        PERIODO,
        [EfdDocument(source="nfce", parsed=parsed)],
    )
    assert not _lines(gerado.content, "C170")
    assert _lines(gerado.content, "C190")


def test_todos_os_registros_tem_quantidade_de_campos_do_leiaute():
    parsed = parse_xml(
        _xml(
            chave=CHAVE_NFE,
            modelo="55",
            numero="1",
            ncm="10063021",
            cfop="1102",
            csosn="",
            cst="00",
            v_bc="100.00",
            p_icms="18.00",
            v_icms="18.00",
            v_prod="100.00",
            v_nf="100.00",
            emitente_cnpj="11222333000181",
            destinatario_cnpj="07053106000100",
        )
    )
    gerado = generate_efd(
        _company("A", "normal"),
        PERIODO,
        [EfdDocument(source="nfe_recebida", parsed=parsed)],
    )
    esperado = {
        "0000": 15,
        "0001": 2,
        "0005": 10,
        "0150": 13,
        "0190": 3,
        "0200": 13,
        "0990": 2,
        "C001": 2,
        "C100": 29,
        "C170": 38,
        "C190": 12,
        "C990": 2,
        "E001": 2,
        "E100": 3,
        "E110": 15,
        "E990": 2,
        "9001": 2,
        "9900": 3,
        "9990": 2,
        "9999": 2,
    }
    for linha in gerado.content.splitlines():
        campos = _fields(linha)
        reg = campos[0]
        assert reg in esperado, f"registro sem expectativa: {reg}"
        assert len(campos) == esperado[reg], f"{reg}: {len(campos)} campos"

    for reg in ("C100", "C170", "C190"):
        qtd = len(_lines(gerado.content, reg))
        linha_9900 = next(
            linha
            for linha in _lines(gerado.content, "9900")
            if _fields(linha)[1] == reg
        )
        assert int(_fields(linha_9900)[2]) == qtd


def test_parse_periodo_formatos():
    ano, mes, inicio, fim, rotulo = parse_periodo("2026-11")
    assert (ano, mes, rotulo) == (2026, 11, "2026-11")
    assert inicio.isoformat() == "2026-11-01"
    assert fim.isoformat() == "2026-11-30"
    assert parse_periodo("11/2026")[4] == "2026-11"
    with pytest.raises(ValueError):
        parse_periodo("2026-13")


def test_api_sped_desabilitado_por_padrao(client, monkeypatch):
    monkeypatch.setattr(settings, "sped_enabled", False)
    resposta = client.get("/sped/config")
    assert resposta.status_code == 200
    assert resposta.json()["habilitado"] is False
    assert resposta.json()["transmissao"] == "manual_pva"

    status = client.get("/sped/status?company_id=x&period=2026-11")
    assert status.status_code == 501

    normalize = client.post("/sped/normalize", json={"company_id": "x", "period": "2026-11"})
    assert normalize.status_code == 501
