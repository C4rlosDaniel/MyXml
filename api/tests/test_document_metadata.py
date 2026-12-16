from __future__ import annotations

from app.services.document_enrichment import enriquecer_nfe


def test_nfe_metadata_identifica_contingencia_e_protocolo() -> None:
    xml = b"""
    <nfeProc xmlns="http://www.portalfiscal.inf.br/nfe">
      <NFe><infNFe><ide><tpEmis>6</tpEmis></ide></infNFe></NFe>
      <protNFe><infProt>
        <cStat>100</cStat><xMotivo>Autorizado o uso da NF-e</xMotivo>
        <nProt>135260000000001</nProt>
      </infProt></protNFe>
    </nfeProc>
    """

    dados = enriquecer_nfe(xml)

    assert dados["status_sefaz"].startswith("100 -")
    assert dados["protocolo_sefaz"] == "135260000000001"
    assert dados["contingencia_tipo"] == "SVC-AN"


def test_nfe_metadata_nao_confirma_autorizacao_sem_status() -> None:
    dados = enriquecer_nfe(
        b"<NFe xmlns='http://www.portalfiscal.inf.br/nfe'><infNFe><ide><tpEmis>9</tpEmis></ide></infNFe></NFe>"
    )

    assert dados["status_sefaz"] == "Status não confirmado"
    assert dados["contingencia_tipo"] == "Offline"
