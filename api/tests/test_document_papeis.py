"""Papéis NF-e: classificação pura a partir do XML completo."""

from app.services.document_papeis import (
    PAPEL_CITADA,
    PAPEL_EMITIDA,
    PAPEL_RECEBIDA,
    PAPEL_TRANSPORTE,
    classificar_papeis,
)

EMPRESA = "11222333000144"


def _xml(emitente: str = "", destinatario: str = "", transp: str = "", extra: str = "") -> str:
    base = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<nfe:infNFe xmlns:nfe="http://www.portalfiscal.inf.br/nfe">'
        f"<nfe:ide><nfe:tpEmis>1</nfe:tpEmis></nfe:ide>"
        f"<nfe:emit><nfe:CNPJ>{emitente}</nfe:CNPJ><nfe:xNome>REM</nfe:xNome></nfe:emit>"
        f"<nfe:dest><nfe:CNPJ>{destinatario}</nfe:CNPJ><nfe:xNome>DEST</nfe:xNome></nfe:dest>"
        f"<nfe:transp><nfe:CNPJ>{transp}</nfe:CNPJ><nfe:xNome>TRANSP</nfe:xNome></nfe:transp>"
        f"{extra}"
        "</nfe:infNFe>"
    )
    return base


def test_nf_e_emitida_quando_empresa_eh_emitente() -> None:
    resultado = classificar_papeis(_xml(emitente=EMPRESA, destinatario="99988877000166"), EMPRESA)
    assert resultado["papeis"] == [PAPEL_EMITIDA]
    assert resultado["aba"] == PAPEL_EMITIDA


def test_nf_e_recebida_quando_empresa_eh_destinatario() -> None:
    resultado = classificar_papeis(_xml(emitente="99988877000166", destinatario=EMPRESA), EMPRESA)
    assert resultado["papeis"] == [PAPEL_RECEBIDA]
    assert resultado["aba"] == PAPEL_RECEBIDA


def test_nf_e_transporte_quando_empresa_eh_transportador() -> None:
    resultado = classificar_papeis(_xml(emitente="99988877000166", destinatario="88877766000155", transp=EMPRESA), EMPRESA)
    assert resultado["papeis"] == [PAPEL_TRANSPORTE]
    assert resultado["aba"] == PAPEL_TRANSPORTE
    assert resultado["extras"]["transportador_cnpj"] == EMPRESA
    assert resultado["extras"]["transportador_nome"] == "TRANSP"


def test_nf_e_citada_quando_cnpj_aparece_em_campo_extra() -> None:
    extra = '<nfe:autXML><nfe:CNPJ>11222333000144</nfe:CNPJ></nfe:autXML>'
    resultado = classificar_papeis(_xml(emitente="99988877000166", destinatario="88877766000155", extra=extra), EMPRESA)
    assert resultado["papeis"] == [PAPEL_CITADA]
    assert resultado["aba"] == PAPEL_CITADA


def test_resumo_nao_classifica_transporte_ou_citada() -> None:
    resumo = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<nfe:resNFe xmlns:nfe="http://www.portalfiscal.inf.br/nfe">'
        "<nfe:chNFe>35261112345678000190550010000000421000000019</nfe:chNFe>"
        "<nfe:CNPJEmit>11222333000144</nfe:CNPJEmit>"
        "<nfe:CNPJDest>11222333000144</nfe:CNPJDest>"
        "</nfe:resNFe>"
    )
    resultado = classificar_papeis(resumo, EMPRESA)
    assert resultado["papeis"] == []
    assert resultado["aba"] is None
    assert resultado["extras"]["emitente_cnpj"] == EMPRESA
    assert resultado["extras"]["destinatario_cnpj"] == EMPRESA


def test_xml_invalido_nao_classifica() -> None:
    resultado = classificar_papeis("<nfe:infNFe><nfe:ide>", EMPRESA)
    assert resultado["papeis"] == []
    assert resultado["aba"] is None


def test_precedencia_emitida_sobre_recebida() -> None:
    xml = _xml(emitente=EMPRESA, destinatario=EMPRESA, transp=EMPRESA)
    resultado = classificar_papeis(xml, EMPRESA)
    assert resultado["papeis"] == [PAPEL_EMITIDA, PAPEL_RECEBIDA, PAPEL_TRANSPORTE]
    assert resultado["aba"] == PAPEL_EMITIDA
