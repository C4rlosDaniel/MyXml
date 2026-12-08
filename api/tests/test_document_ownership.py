"""Matriz/filial, certificado compartilhado e pertencimento por CNPJ."""

from __future__ import annotations

from app.services.document_ownership import (
    chave_nfce_pertence,
    mesma_raiz_cnpj,
    nfce_xml_pertence,
    nfse_pertence,
)

MATRIZ = "12345678000190"
FILIAL = "12345678000271"
OUTRA_RAIZ = "99887766000100"


def _chave_nfce(cnpj: str) -> str:
    chave = "0" * 6 + cnpj + "0" * (44 - 6 - len(cnpj))
    assert len(chave) == 44
    return chave


def _xml_nfce(cnpj: str, chave_cnpj: str | None = None) -> bytes:
    chave = _chave_nfce(chave_cnpj or cnpj)
    return f"""<nfeProc><NFe><infNFe Id="NFe{chave}">
    <emit><CNPJ>{cnpj}</CNPJ></emit>
    </infNFe></NFe></nfeProc>""".encode()


def test_matriz_filial_mesma_raiz_pode_compartilhar_certificado() -> None:
    assert mesma_raiz_cnpj(MATRIZ, FILIAL)
    assert mesma_raiz_cnpj("12.345.678/0001-90", "12.345.678/0002-71")
    assert not mesma_raiz_cnpj(MATRIZ, OUTRA_RAIZ)
    assert not mesma_raiz_cnpj(MATRIZ[:7], FILIAL)


def test_cnpj_da_chave_nfce_posicoes_7_a_20() -> None:
    chave = _chave_nfce(MATRIZ)
    assert chave[6:20] == MATRIZ
    assert chave_nfce_pertence(chave, MATRIZ)
    assert not chave_nfce_pertence(chave, FILIAL)
    assert not chave_nfce_pertence(chave[:-1], MATRIZ)


def test_duas_empresas_mesmo_certificado_recebem_apenas_notas_do_proprio_cnpj() -> None:
    xml_matriz = _xml_nfce(MATRIZ)
    xml_filial = _xml_nfce(FILIAL)
    xml_outra = _xml_nfce(OUTRA_RAIZ)

    assert nfce_xml_pertence(xml_matriz, MATRIZ)
    assert not nfce_xml_pertence(xml_matriz, FILIAL)
    assert nfce_xml_pertence(xml_filial, FILIAL)
    assert not nfce_xml_pertence(xml_filial, MATRIZ)
    assert not nfce_xml_pertence(xml_outra, MATRIZ)
    assert not nfce_xml_pertence(xml_outra, FILIAL)


def test_chave_da_nfce_incompativel_com_emitente_descarta() -> None:
    xml = _xml_nfce(MATRIZ, chave_cnpj=FILIAL)
    assert not nfce_xml_pertence(xml, MATRIZ)
    assert not nfce_xml_pertence(xml, FILIAL)


def test_jobs_de_certificado_compartilhado_sao_serializados_por_tipo() -> None:
    from app.workers import sync_worker

    certificados = {"matriz": "mesmo-pfx", "filial": "mesmo-pfx", "outra": "outro-pfx"}
    ativos = [{"id": "j1", "company_id": "matriz", "document_type": "nfce", "status": "running"}]
    job_filial = {"id": "j2", "company_id": "filial", "document_type": "nfce"}
    assert sync_worker._bloqueado_por_certificado_compartilhado(job_filial, ativos, certificados)
    assert not sync_worker._bloqueado_por_certificado_compartilhado(
        {**job_filial, "document_type": "nfse"}, ativos, certificados
    )
    assert not sync_worker._bloqueado_por_certificado_compartilhado(
        {"id": "j3", "company_id": "outra", "document_type": "nfce"}, ativos, certificados
    )


def test_nfse_aceita_prestador_ou_tomador_da_empresa_e_descarta_outros() -> None:
    def documento(prestador: str, tomador: str):
        return type("Documento", (), {"prestador_cnpj": prestador, "tomador_cnpj": tomador})()

    assert nfse_pertence(documento(MATRIZ, OUTRA_RAIZ), MATRIZ)
    assert nfse_pertence(documento(OUTRA_RAIZ, FILIAL), FILIAL)
    assert not nfse_pertence(documento(OUTRA_RAIZ, OUTRA_RAIZ), MATRIZ)
    assert not nfse_pertence(documento("", ""), MATRIZ)
