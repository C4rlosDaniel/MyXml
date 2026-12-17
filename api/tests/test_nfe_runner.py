"""Runner da NF-e recebida com Distribuição DFe e Supabase simulados (sem rede).

Cobre os pontos que mais importam: resumo -> consChNFe, gravação por NSU,
retomada, fim de fila, falha isolada, eventos locais e deduplicação por chave.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.config import settings
from app.services import nfe_distribuicao as dist
from app.services import nfe_runner

CHAVE = "35261112345678000190550010000000421000000019"

RESUMO = f"""<resNFe xmlns="http://www.portalfiscal.inf.br/nfe" versao="1.01">
<chNFe>{CHAVE}</chNFe><dhEmi>2026-11-18T14:32:00-03:00</dhEmi><vNF>258.90</vNF>
<CNPJDest>30720420000294</CNPJDest>
</resNFe>""".encode("utf-8")

NFE_COMPLETA = f"""<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe" versao="4.00">
<NFe><infNFe Id="NFe{CHAVE}" versao="4.00">
<ide><cUF>35</cUF><cNF>00000001</cNF><natOp>VENDA</natOp><mod>55</mod><serie>1</serie><nNF>42</nNF><dhEmi>2026-11-18T14:32:00-03:00</dhEmi><tpEmis>1</tpEmis></ide>
<emit><CNPJ>12345678000190</CNPJ></emit>
<dest><CNPJ>30720420000294</CNPJ></dest>
<total><ICMSTot><vNF>258.90</vNF></ICMSTot></total>
</infNFe></NFe>
<protNFe versao="4.00"><infProt><chNFe>{CHAVE}</chNFe><cStat>100</cStat><nProt>135260000000001</nProt></infProt></protNFe>
</nfeProc>""".encode("utf-8")

EVENTO = f"""<procEventoNFe xmlns="http://www.portalfiscal.inf.br/nfe" versao="1.00">
<evento><infEvento><chNFe>{CHAVE}</chNFe><tpEvento>101101</tpEvento>
<xDescricao>Cancelamento de NF-e</xDescricao></infEvento></evento>
</procEventoNFe>""".encode("utf-8")


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat()


def _doc(nsu: int, schema: str, xml: bytes) -> dist.DocZip:
    return dist.DocZip(nsu=nsu, schema=schema, xml=xml)


def _resposta(*documentos: dist.DocZip) -> dist.RespostaDistDFe:
    return dist.RespostaDistDFe(
        cstat="138" if documentos else "137",
        xmotivo="Documento(s) localizado(s)" if documentos else "Nenhum documento localizado",
        ultimo_nsu=0,
        max_nsu=0,
        documentos=list(documentos),
    )


class FakeResponse:
    def __init__(self, data):
        self.data = data


class FakeQuery:
    """Subconjunto do query builder do supabase-py usado pelo runner."""

    def __init__(self, tabelas: dict, tabela: str):
        self.tabelas = tabelas
        self.tabela = tabela
        self.op: str | None = None
        self.payload = None
        self.filtros: list[tuple[str, str, object]] = []
        self.single = False
        self.limite: int | None = None
        self.on_conflict: str | None = None

    def select(self, _colunas: str = "*"):
        self.op = "select"
        return self

    def insert(self, payload):
        self.op = "insert"
        self.payload = payload
        return self

    def update(self, payload):
        self.op = "update"
        self.payload = payload
        return self

    def upsert(self, payload, on_conflict=None, **_kwargs):
        self.op = "upsert"
        self.payload = payload
        self.on_conflict = on_conflict
        return self

    def eq(self, coluna: str, valor):
        self.filtros.append(("eq", coluna, valor))
        return self

    def neq(self, coluna: str, valor):
        self.filtros.append(("neq", coluna, valor))
        return self

    def limit(self, n: int):
        self.limite = n
        return self

    def maybe_single(self):
        self.single = True
        return self

    def _casa(self, linha: dict) -> bool:
        for operacao, coluna, valor in self.filtros:
            if operacao == "eq" and linha.get(coluna) != valor:
                return False
            if operacao == "neq" and linha.get(coluna) == valor:
                return False
        return True

    def execute(self) -> FakeResponse:
        linhas = self.tabelas.setdefault(self.tabela, [])
        encontradas = [linha for linha in linhas if self._casa(linha)]

        if self.op == "select":
            if self.single:
                return FakeResponse(dict(encontradas[0]) if encontradas else None)
            if self.limite is not None:
                encontradas = encontradas[: self.limite]
            return FakeResponse([dict(linha) for linha in encontradas])

        if self.op == "insert":
            linha = dict(self.payload)
            linha.setdefault("id", f"{self.tabela}-{len(linhas) + 1}")
            linhas.append(linha)
            return FakeResponse([dict(linha)])

        if self.op == "update":
            for linha in encontradas:
                linha.update(self.payload)
            return FakeResponse([dict(linha) for linha in encontradas])

        if self.op == "upsert":
            chave = self.on_conflict or "id"
            for linha in linhas:
                if linha.get(chave) == self.payload.get(chave):
                    linha.update(self.payload)
                    return FakeResponse([dict(linha)])
            linha = dict(self.payload)
            linha.setdefault("id", f"{self.tabela}-{len(linhas) + 1}")
            linhas.append(linha)
            return FakeResponse([dict(linha)])

        raise AssertionError(f"operação inesperada: {self.op}")


class FakeStorage:
    def __init__(self):
        self.arquivos: dict[str, bytes] = {}
        self.bucket = ""
        self.falhar_apos: int | None = None
        self.envios = 0
        self.ao_enviar = None

    def from_(self, bucket: str):
        self.bucket = bucket
        return self

    def upload(self, caminho: str, conteudo: bytes, _opcoes=None):
        self.envios += 1
        if self.ao_enviar is not None:
            self.ao_enviar(self.envios)
        if self.falhar_apos is not None and self.envios > self.falhar_apos:
            raise RuntimeError("Storage indisponível")
        self.arquivos[f"{self.bucket}/{caminho}"] = conteudo
        return FakeResponse([{"path": caminho}])


class FakeClient:
    def __init__(self):
        self.tabelas: dict[str, list[dict]] = {}
        self.storage = FakeStorage()

    def from_(self, tabela: str) -> FakeQuery:
        return FakeQuery(self.tabelas, tabela)


class FakeDistribuicaoClient:
    respostas: dict[int, dist.RespostaDistDFe | Exception] = {}
    chamadas: list[int] = []
    chaves: list[str] = []
    xmls: dict[str, bytes | Exception] = {}

    def __init__(self, _empresa: str, _cnpj: str, _cuf: str | None = None) -> None:
        pass

    def consultar(self, ultimo_nsu: int) -> dist.RespostaDistDFe:
        FakeDistribuicaoClient.chamadas.append(ultimo_nsu)
        valor = FakeDistribuicaoClient.respostas.get(ultimo_nsu)
        if isinstance(valor, Exception):
            raise valor
        return valor or _resposta()

    def consultar_chave(self, chave: str) -> bytes:
        FakeDistribuicaoClient.chaves.append(chave)
        valor = FakeDistribuicaoClient.xmls.get(chave, NFE_COMPLETA)
        if isinstance(valor, Exception):
            raise valor
        return valor


@pytest.fixture
def cenario(monkeypatch):
    fake = FakeClient()
    FakeDistribuicaoClient.chamadas = []
    FakeDistribuicaoClient.chaves = []
    FakeDistribuicaoClient.respostas = {}
    FakeDistribuicaoClient.xmls = {}
    monkeypatch.setattr(nfe_runner, "get_supabase_admin", lambda: fake)
    monkeypatch.setattr(dist, "DistribuicaoClient", FakeDistribuicaoClient)
    monkeypatch.setattr(settings, "nfe_enabled", True)
    monkeypatch.setattr(settings, "sefaz_throttle_enabled", False)
    # Mantém os testes existentes independentes da data corrente; os testes da
    # janela de emissão ajustam explicitamente o valor.
    monkeypatch.setattr(settings, "nfe_max_age_days", 0)
    monkeypatch.setattr(nfe_runner, "_dormir", lambda *_args: None)
    return fake


def _job(fake: FakeClient, **campos) -> dict:
    fake.tabelas["companies"] = [{"id": "empresa-1", "cnpj": "30.720.420/0002-94"}]
    job = {
        "id": "job-1",
        "company_id": "empresa-1",
        "status": "executando",
        "nsu_ini": 1,
        "nsu_fim": 3,
        "atualizado_em": _agora(),
    }
    job.update(campos)
    fake.tabelas["nfe_download_runs"] = [job]
    return job


def test_resumo_gera_consulta_por_chave_e_grava_nota(cenario):
    _job(cenario)
    FakeDistribuicaoClient.respostas = {
        1: _resposta(_doc(1, "resNFe_v1.01.xsd", RESUMO)),
    }

    nfe_runner.executar("job-1")

    assert FakeDistribuicaoClient.chamadas == [1, 2]
    assert FakeDistribuicaoClient.chaves == [CHAVE]
    notas = cenario.tabelas["nfe_notes"]
    assert len(notas) == 1
    assert notas[0]["chave"] == CHAVE
    assert notas[0]["numero"] == "42"
    assert notas[0]["storage_path"] == "empresa-1/nfe/1.xml"
    assert notas[0]["valor"] == 258.9
    assert cenario.tabelas["nfe_sync_state"][0]["ultimo_nsu"] == 1
    job = cenario.tabelas["nfe_download_runs"][0]
    assert job["status"] == "concluido"
    assert job["baixadas"] == 1
    assert "baixada do dia 18/11/26" in job["log"]


RESUMO_ANTIGO = f"""<resNFe xmlns="http://www.portalfiscal.inf.br/nfe" versao="1.01">
<chNFe>{CHAVE}</chNFe><dhEmi>2026-09-18T10:00:00-03:00</dhEmi><vNF>258.90</vNF>
<CNPJDest>30720420000294</CNPJDest>
</resNFe>""".encode("utf-8")


def test_resumo_fora_da_janela_avanca_nsu_sem_baixar_xml(cenario, monkeypatch):
    monkeypatch.setattr(settings, "nfe_max_age_days", 30)
    monkeypatch.setattr(
        nfe_runner,
        "_referencia_agora",
        lambda: datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc),
    )
    _job(cenario)
    FakeDistribuicaoClient.respostas = {
        1: _resposta(_doc(1, "resNFe_v1.01.xsd", RESUMO_ANTIGO)),
    }

    nfe_runner.executar("job-1")

    assert FakeDistribuicaoClient.chaves == []
    assert cenario.tabelas.get("nfe_notes", []) == []
    assert cenario.storage.arquivos == {}
    assert cenario.tabelas["nfe_sync_state"][0]["ultimo_nsu"] == 1
    assert FakeDistribuicaoClient.chamadas == [1, 2]
    job = cenario.tabelas["nfe_download_runs"][0]
    assert job["status"] == "concluido"
    assert job["baixadas"] == 0
    assert "1 documento(s) ignorado(s) por estarem fora da janela de 30 dias" in job["mensagem"]
    assert "fora da janela de 30 dias" in job["log"]
    assert "ignorado sem consultar/armazenar o XML completo" in job["log"]


def test_busca_automatica_nao_aplica_janela_de_emissao_manual(cenario, monkeypatch):
    monkeypatch.setattr(settings, "nfe_max_age_days", 30)
    monkeypatch.setattr(
        nfe_runner,
        "_referencia_agora",
        lambda: datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc),
    )
    _job(cenario, log="Execucao automatica (worker/agendamento).")
    FakeDistribuicaoClient.respostas = {
        1: _resposta(_doc(1, "resNFe_v1.01.xsd", RESUMO_ANTIGO)),
    }

    nfe_runner.executar("job-1", aplicar_janela_emissao=False)

    assert FakeDistribuicaoClient.chaves == [CHAVE]
    assert len(cenario.tabelas["nfe_notes"]) == 1
    assert cenario.storage.arquivos
    assert cenario.tabelas["nfe_sync_state"][0]["ultimo_nsu"] == 1
    job = cenario.tabelas["nfe_download_runs"][0]
    assert job["status"] == "concluido"
    assert job["baixadas"] == 1
    assert "fora da janela" not in (job.get("log") or "")
    assert "fora da janela" not in (job.get("mensagem") or "")


def test_resumo_dentro_da_janela_baixa_xml_normalmente(cenario, monkeypatch):
    monkeypatch.setattr(settings, "nfe_max_age_days", 30)
    monkeypatch.setattr(
        nfe_runner,
        "_referencia_agora",
        lambda: datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc),
    )
    _job(cenario)
    FakeDistribuicaoClient.respostas = {
        1: _resposta(_doc(1, "resNFe_v1.01.xsd", RESUMO)),
    }

    nfe_runner.executar("job-1")

    assert FakeDistribuicaoClient.chaves == [CHAVE]
    assert len(cenario.tabelas["nfe_notes"]) == 1
    job = cenario.tabelas["nfe_download_runs"][0]
    assert job["status"] == "concluido"
    assert job["baixadas"] == 1
    assert "fora da janela" not in job["log"]


def test_xml_completo_antigo_entregue_direto_tambem_e_ignorado(cenario, monkeypatch):
    monkeypatch.setattr(settings, "nfe_max_age_days", 30)
    monkeypatch.setattr(
        nfe_runner,
        "_referencia_agora",
        lambda: datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc),
    )
    _job(cenario)
    nfe_antiga = NFE_COMPLETA.replace(b"2026-11-18", b"2026-09-18")
    FakeDistribuicaoClient.respostas = {
        1: _resposta(_doc(1, "procNFe_v4.00.xsd", nfe_antiga)),
    }

    nfe_runner.executar("job-1")

    assert cenario.tabelas.get("nfe_notes", []) == []
    assert cenario.storage.arquivos == {}
    assert cenario.tabelas["nfe_sync_state"][0]["ultimo_nsu"] == 1
    job = cenario.tabelas["nfe_download_runs"][0]
    assert job["status"] == "concluido"
    assert "1 documento(s) ignorado(s) por estarem fora da janela de 30 dias" in job["mensagem"]


def test_primeira_consulta_usa_ult_nsu_zero_e_nao_gera_656(cenario):
    _job(cenario, nsu_ini=0, nsu_fim=3)
    FakeDistribuicaoClient.respostas = {
        0: _resposta(_doc(1, "procNFe_v4.00.xsd", NFE_COMPLETA)),
    }

    nfe_runner.executar("job-1")

    assert FakeDistribuicaoClient.chamadas[0] == 0
    assert cenario.tabelas["nfe_sync_state"][0]["ultimo_nsu"] == 1
    assert cenario.tabelas["nfe_download_runs"][0]["status"] == "concluido"


def test_retoma_do_ultimo_nsu_e_nao_repete_nota(cenario):
    _job(cenario, nsu_ini=0, nsu_fim=4)
    cenario.tabelas["nfe_sync_state"] = [
        {"company_id": "empresa-1", "ultimo_nsu": 2, "updated_at": _agora()}
    ]
    FakeDistribuicaoClient.respostas = {3: _resposta(_doc(3, "procNFe_v4.00.xsd", NFE_COMPLETA))}

    nfe_runner.executar("job-1")

    assert FakeDistribuicaoClient.chamadas == [3, 4]
    assert FakeDistribuicaoClient.chaves == []
    assert cenario.tabelas["nfe_sync_state"][0]["ultimo_nsu"] == 3
    assert [nota["nsu"] for nota in cenario.tabelas["nfe_notes"]] == [3]


def test_fim_da_fila_nao_avanca_o_ultimo_nsu(cenario):
    _job(cenario, nsu_ini=0, nsu_fim=10)
    cenario.tabelas["nfe_sync_state"] = [
        {"company_id": "empresa-1", "ultimo_nsu": 5, "updated_at": _agora()}
    ]

    nfe_runner.executar("job-1")

    assert FakeDistribuicaoClient.chamadas == [6]
    assert cenario.tabelas["nfe_sync_state"][0]["ultimo_nsu"] == 5
    job = cenario.tabelas["nfe_download_runs"][0]
    assert job["status"] == "concluido"
    assert "sem documentos novos" in job["log"]


def test_falha_no_xml_completo_para_no_nsu_e_preserva_o_salvo(cenario):
    _job(cenario)
    FakeDistribuicaoClient.respostas = {
        1: _resposta(_doc(1, "resNFe_v1.01.xsd", RESUMO)),
    }
    FakeDistribuicaoClient.xmls = {
        CHAVE: dist.DistribuicaoError("641: NF-e indispon?vel para o emitente", "641")
    }

    nfe_runner.executar("job-1")

    # Mesmo falhando o XML completo, o resumo fica salvo (comportamento documentado).
    assert len(cenario.tabelas.get("nfe_notes", [])) == 1
    assert cenario.tabelas["nfe_sync_state"][0]["ultimo_nsu"] == 1  # resumo confirmado
    job = cenario.tabelas["nfe_download_runs"][0]
    assert job["status"] == "com_erros"
    assert "NSU avançou até 1" in job["mensagem"]
    assert "1 item(ns) com erro" in job["mensagem"]
    assert job["progresso"] == 100
    assert "resumo salvo para complementar depois" in job["log"]
    # pendencia registrada so porque o resumo pertence a empresa
    pend = cenario.tabelas.get("nfe_pendencias", [])
    assert len(pend) == 1
    assert pend[0]["chave"] == CHAVE


RESUMO_OUTRO_CNPJ = f"""<resNFe xmlns="http://www.portalfiscal.inf.br/nfe" versao="1.01">
<chNFe>{CHAVE}</chNFe><dhEmi>2026-11-18T14:32:00-03:00</dhEmi><vNF>258.90</vNF>
<CNPJ>48594805000137</CNPJ><CNPJDest>48594805000137</CNPJDest>
</resNFe>""".encode("utf-8")


def test_resumo_sem_xml_completo_de_outro_cnpj_nao_gera_pendencia_nem_erro(cenario):
    """Caso NSU 272 (MF REPRES): resumo indisponivel no consChNFe e documento de outro CNPJ."""
    _job(cenario)
    FakeDistribuicaoClient.respostas = {
        1: _resposta(_doc(272, "resNFe_v1.01.xsd", RESUMO_OUTRO_CNPJ)),
    }
    FakeDistribuicaoClient.xmls = {
        CHAVE: dist.DistribuicaoError("A SEFAZ n?o devolveu o XML completo da NF-e.", "217")
    }

    nfe_runner.executar("job-1")

    # Nao deve gravar nota/index nem criar pendencia para documento de terceiro.
    assert cenario.tabelas.get("nfe_notes", []) == []
    assert cenario.tabelas.get("nfe_pendencias", []) == []
    assert cenario.tabelas["nfe_sync_state"][0]["ultimo_nsu"] == 272
    job = cenario.tabelas["nfe_download_runs"][0]
    assert job["status"] == "concluido"
    assert job["erros"] == 0
    assert "ignorado por" in job["log"].lower() and "pertencer" in job["log"].lower()
    assert "resumo salvo para complementar depois" not in job["log"]
    assert job["mensagem"].startswith("0 nota(s) nova(s)")
    assert "1 documento(s) ignorado(s)" in job["mensagem"]
    assert "pertencer(em) ao CNPJ" in job["mensagem"]


def test_evento_de_cancelamento_atualiza_nota_local(cenario):
    _job(cenario, nsu_fim=2)
    cenario.tabelas["nfe_notes"] = [
        {
            "id": "nota-1",
            "company_id": "empresa-1",
            "nsu": 1,
            "chave": CHAVE,
            "situacao": "autorizada",
            "eventos": None,
            "storage_path": "empresa-1/nfe/1.xml",
        }
    ]
    FakeDistribuicaoClient.respostas = {
        1: _resposta(_doc(2, "procEventoNFe_v1.00.xsd", EVENTO)),
    }

    nfe_runner.executar("job-1")

    nota = cenario.tabelas["nfe_notes"][0]
    assert nota["situacao"] == "cancelada"
    assert "Cancelamento de NF-e" in nota["eventos"]
    assert any("eventos/" in caminho for caminho in cenario.storage.arquivos)
    assert cenario.tabelas["nfe_sync_state"][0]["ultimo_nsu"] == 2


def test_nota_ja_salva_por_chave_nao_duplica(cenario):
    _job(cenario, nsu_fim=1)
    cenario.tabelas["nfe_notes"] = [
        {
            "id": "nota-1",
            "company_id": "empresa-1",
            "nsu": 50,
            "chave": CHAVE,
            "situacao": "autorizada",
            "storage_path": "empresa-1/nfe/50.xml",
        }
    ]
    FakeDistribuicaoClient.respostas = {
        1: _resposta(_doc(1, "resNFe_v1.01.xsd", RESUMO)),
    }

    nfe_runner.executar("job-1")

    assert len(cenario.tabelas["nfe_notes"]) == 1
    assert cenario.tabelas["nfe_notes"][0]["nsu"] == 50
    assert cenario.tabelas["nfe_download_runs"][0]["ja_existiam"] == 1


def test_sem_cnpj_nao_chama_a_sefaz(cenario):
    _job(cenario)
    cenario.tabelas["companies"] = []

    nfe_runner.executar("job-1")

    assert FakeDistribuicaoClient.chamadas == []
    job = cenario.tabelas["nfe_download_runs"][0]
    assert job["status"] == "falhou"
    assert "CNPJ" in job["mensagem"]
    assert "Falha: " in job["log"] and "CNPJ" in job["log"]


def test_falha_inesperada_preserva_nota_e_registra_causa_no_log(cenario, monkeypatch):
    _job(cenario, nsu_fim=2)
    FakeDistribuicaoClient.respostas = {
        1: _resposta(
            _doc(1, "resNFe_v1.01.xsd", RESUMO),
            _doc(2, "resNFe_v1.01.xsd", RESUMO),
        ),
    }
    original = nfe_runner._salvar_estado
    chamadas = {"n": 0}

    def salvar_com_falha(*args, **kwargs):
        chamadas["n"] += 1
        if chamadas["n"] >= 2:
            raise RuntimeError("banco indisponível na gravação do cursor")
        return original(*args, **kwargs)

    monkeypatch.setattr(nfe_runner, "_salvar_estado", salvar_com_falha)

    nfe_runner.executar("job-1")

    assert len(cenario.tabelas["nfe_notes"]) == 1
    job = cenario.tabelas["nfe_download_runs"][0]
    assert job["status"] == "falhou"
    assert job["baixadas"] == 1
    assert "1 nota(s) já baixada(s) foram preservadas" in job["mensagem"]
    assert "baixada do dia 18/11/26" in job["log"]
    assert "Falha inesperada: RuntimeError: banco indisponível" in job["log"]


def test_cnpj_com_dv_invalido_nao_chama_sefaz_nem_avança_nsu(cenario):
    _job(cenario)
    # 12.***.***/0001-** com DV inválido
    cenario.tabelas["companies"] = [{"id": "empresa-1", "cnpj": "12345678000199"}]
    cenario.tabelas["nfe_sync_state"] = [{"company_id": "empresa-1", "ultimo_nsu": 7}]

    nfe_runner.executar("job-1")

    assert FakeDistribuicaoClient.chamadas == []
    job = cenario.tabelas["nfe_download_runs"][0]
    assert job["status"] == "falhou"
    assert "inválido" in job["mensagem"] or "invalido" in job["mensagem"]
    assert "inicie novamente" not in job["mensagem"].lower()
    assert cenario.tabelas["nfe_sync_state"][0]["ultimo_nsu"] == 7


def test_rejeicao_cadastro_preserva_nsu_e_nao_pede_para_recomeçar(cenario):
    _job(cenario, nsu_fim=10)
    cenario.tabelas["nfe_sync_state"] = [{"company_id": "empresa-1", "ultimo_nsu": 4}]
    FakeDistribuicaoClient.respostas[5] = dist.DistribuicaoError(
        "Rejeição: CNPJ informado inválido (DV ou zeros)", "217"
    )

    nfe_runner.executar("job-1")

    job = cenario.tabelas["nfe_download_runs"][0]
    assert job["status"] == "com_erros"
    assert "inicie novamente" not in job["mensagem"].lower()
    assert "cadastro" in job["mensagem"].lower()
    assert job["progresso"] < 100
    assert cenario.tabelas["nfe_sync_state"][0]["ultimo_nsu"] == 4


def test_lote_com_nsu_acima_do_teto_local_processa_e_avanca(cenario):
    """Empresas antigas tem NSU alto; o teto local (100) nao pode descartar o lote."""
    _job(cenario, nsu_ini=0, nsu_fim=0)
    cenario.tabelas["nfe_sync_state"] = [
        {"company_id": "empresa-1", "ultimo_nsu": 0, "ambiente": "producao", "updated_at": _agora()}
    ]
    FakeDistribuicaoClient.respostas = {
        0: _resposta(_doc(1234567, "resNFe_v1.01.xsd", RESUMO)),
    }

    nfe_runner.executar("job-1")

    assert FakeDistribuicaoClient.chamadas == [0]
    notas = cenario.tabelas["nfe_notes"]
    assert len(notas) == 1
    assert notas[0]["nsu"] == 1234567
    assert cenario.tabelas["nfe_sync_state"][0]["ultimo_nsu"] == 1234567
    job = cenario.tabelas["nfe_download_runs"][0]
    assert job["status"] == "concluido"
    assert job["baixadas"] == 1


def test_intervalo_respeita_o_maximo_por_execucao():
    assert nfe_runner.calcular_intervalo(0, 0, 0) == (0, 99)
    assert nfe_runner.calcular_intervalo(10, 0, 0) == (11, 110)
    assert nfe_runner.calcular_intervalo(0, 1, 500) == (1, 100)
    assert nfe_runner.calcular_intervalo(0, 50, 60, maximo=5) == (50, 54)
    assert nfe_runner.calcular_intervalo(10, 0, 5) == (11, 10)


def test_formata_e_detecta_job_sem_sinal():
    assert nfe_runner.formatar_data("2026-11-18T14:32:00") == "18/11/26"
    assert nfe_runner.formatar_data(None) == ""
    agora = datetime.now(timezone.utc)
    assert nfe_runner.sem_sinal(agora.isoformat(), 180) is False
    assert nfe_runner.sem_sinal((agora - timedelta(minutes=5)).isoformat(), 180) is True
