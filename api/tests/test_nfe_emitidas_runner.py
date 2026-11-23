"""Runner de NF-e emitida com autorizador e Supabase simulados (sem rede)."""

from __future__ import annotations

import pytest

from app.config import settings
from app.services import nfe_consulta, nfe_emitidas_runner
from test_nfe_runner import FakeClient, _agora

CHAVE = "35261130720420000294550010000000011000000019"
OUTRA = "35261130720420000294550010000000011000000020"

NFE_XML = f"""<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe" versao="4.00">
<NFe><infNFe Id="NFe{CHAVE}" versao="4.00">
<ide><cUF>35</cUF><nNF>42</nNF><serie>1</serie><dhEmi>2026-11-18T14:32:00-03:00</dhEmi></ide>
<total><ICMSTot><vNF>258.90</vNF></ICMSTot></total>
<emit><CNPJ>30720420000294</CNPJ></emit>
<dest><CNPJ>12345678000190</CNPJ></dest>
</infNFe></NFe>
<protNFe><infProt><chNFe>{CHAVE}</chNFe><cStat>100</cStat></infProt></protNFe>
</nfeProc>""".encode("utf-8")


class FakeConsultaClient:
    respostas: dict[str, bytes | Exception] = {}
    chamadas: list[str] = []

    def __init__(self, _empresa: str) -> None:
        pass

    def consultar(self, chave: str) -> bytes:
        FakeConsultaClient.chamadas.append(chave)
        valor = FakeConsultaClient.respostas.get(chave, NFE_XML)
        if isinstance(valor, Exception):
            raise valor
        return valor


@pytest.fixture
def cenario(monkeypatch):
    fake = FakeClient()
    FakeConsultaClient.chamadas = []
    FakeConsultaClient.respostas = {}
    monkeypatch.setattr(nfe_emitidas_runner, "get_supabase_admin", lambda: fake)
    monkeypatch.setattr(
        nfe_emitidas_runner.nfe_consulta, "ConsultaProtocoloClient", FakeConsultaClient
    )
    monkeypatch.setattr(settings, "nfe_enabled", True)
    monkeypatch.setattr(nfe_emitidas_runner, "_dormir", lambda *_args: None)
    return fake


def _job(fake: FakeClient, chaves=None, **campos) -> dict:
    fake.tabelas["companies"] = [{"id": "empresa-1", "cnpj": "30.720.420/0002-94"}]
    job = {
        "id": "job-1",
        "company_id": "empresa-1",
        "status": "executando",
        "chaves": chaves if chaves is not None else [CHAVE],
        "total": len(chaves) if chaves is not None else 1,
        "indice": 0,
        "atualizado_em": _agora(),
    }
    job.update(campos)
    fake.tabelas["nfe_emitidas_runs"] = [job]
    return job


def test_consulta_salva_nota_e_xml_e_avanca_indice(cenario):
    _job(cenario)

    nfe_emitidas_runner.executar("job-1")

    assert FakeConsultaClient.chamadas == [CHAVE]
    notas = cenario.tabelas["nfe_emitidas_notes"]
    assert len(notas) == 1
    assert notas[0]["chave"] == CHAVE
    assert notas[0]["storage_path"] == f"empresa-1/nfe/emitidas/{CHAVE}.xml"
    assert f"documentos/empresa-1/nfe/emitidas/{CHAVE}.xml" in cenario.storage.arquivos
    job = cenario.tabelas["nfe_emitidas_runs"][0]
    assert job["status"] == "concluido"
    assert job["indice"] == 1
    assert job["consultadas"] == 1


def test_nota_ja_salva_nao_duplica(cenario):
    _job(cenario)
    cenario.tabelas["nfe_emitidas_notes"] = [
        {"id": "nota-1", "company_id": "empresa-1", "chave": CHAVE, "situacao": "autorizada"}
    ]

    nfe_emitidas_runner.executar("job-1")

    assert len(cenario.tabelas["nfe_emitidas_notes"]) == 1
    job = cenario.tabelas["nfe_emitidas_runs"][0]
    assert job["ja_existiam"] == 1
    assert job["consultadas"] == 0
    assert job["status"] == "concluido"


def test_chave_invalida_e_ignorada_com_erro(cenario):
    _job(cenario, [CHAVE[:10], CHAVE], total=2)

    nfe_emitidas_runner.executar("job-1")

    assert FakeConsultaClient.chamadas == [CHAVE]
    job = cenario.tabelas["nfe_emitidas_runs"][0]
    assert job["status"] == "com_erros"
    assert job["erros"] == 1
    assert job["indice"] == 2
    assert len(cenario.tabelas["nfe_emitidas_notes"]) == 1


def test_falha_transitoria_para_no_indice_para_retomar(cenario):
    _job(cenario)
    FakeConsultaClient.respostas = {
        CHAVE: nfe_consulta.ConsultaError("timeout na SEFAZ")
    }

    nfe_emitidas_runner.executar("job-1")

    assert FakeConsultaClient.chamadas == [CHAVE, CHAVE]
    job = cenario.tabelas["nfe_emitidas_runs"][0]
    assert job["status"] == "com_erros"
    assert job["indice"] == 0
    assert "parou nesta chave" in job["mensagem"]
    assert cenario.tabelas.get("nfe_emitidas_notes", []) == []


def test_rejeicao_permanente_segue_para_proxima_chave(cenario):
    _job(cenario, [CHAVE, OUTRA], total=2)
    FakeConsultaClient.respostas = {
        CHAVE: nfe_consulta.ConsultaError("NF-e não consta na base da SEFAZ", "217"),
        OUTRA: NFE_XML,
    }

    nfe_emitidas_runner.executar("job-1")

    assert FakeConsultaClient.chamadas == [CHAVE, OUTRA]
    job = cenario.tabelas["nfe_emitidas_runs"][0]
    assert job["status"] == "com_erros"
    assert job["erros"] == 1
    assert job["indice"] == 2


def test_retoma_do_indice_salvo(cenario):
    _job(cenario, [CHAVE, OUTRA], total=2, indice=1)

    nfe_emitidas_runner.executar("job-1")

    assert FakeConsultaClient.chamadas == [OUTRA]
    job = cenario.tabelas["nfe_emitidas_runs"][0]
    assert job["indice"] == 2
    assert job["status"] == "concluido"


def test_sem_cnpj_nao_chama_autorizador(cenario):
    _job(cenario)
    cenario.tabelas["companies"] = []

    nfe_emitidas_runner.executar("job-1")

    assert FakeConsultaClient.chamadas == []
    assert cenario.tabelas["nfe_emitidas_runs"][0]["status"] == "falhou"
