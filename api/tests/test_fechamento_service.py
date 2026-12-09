from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

from app.services import fechamento_service as svc


TZ = ZoneInfo("America/Sao_Paulo")


class FakeQuery:
    def __init__(self, rows):
        self._rows = list(rows)
        self._filters = []
        self._order = []
        self._range = None
        self._single = False
        self._maybe_single = False

    def select(self, *a, **k):
        return self

    def eq(self, field, value):
        self._filters.append(("eq", field, value))
        return self

    def in_(self, field, values):
        self._filters.append(("in", field, set(values)))
        return self

    def gte(self, field, value):
        self._filters.append(("gte", field, value))
        return self

    def lt(self, field, value):
        self._filters.append(("lt", field, value))
        return self

    def order(self, field, desc=False):
        self._order.append((field, desc))
        return self

    def limit(self, n):
        self._limit = n
        return self

    def range(self, start, end):
        self._range = (start, end)
        return self

    def maybe_single(self):
        self._maybe_single = True
        return self

    def single(self):
        self._single = True
        return self

    def execute(self):
        rows = list(self._rows)
        for op, field, value in self._filters:
            if op == "eq":
                rows = [r for r in rows if str(r.get(field)) == str(value)]
            elif op == "in":
                rows = [r for r in rows if r.get(field) in value]
            elif op == "gte":
                rows = [r for r in rows if str(r.get(field) or "") >= str(value)]
            elif op == "lt":
                rows = [r for r in rows if str(r.get(field) or "") < str(value)]
        for field, desc in reversed(self._order):
            rows.sort(key=lambda r: (r.get(field) is None, r.get(field)), reverse=desc)
        if self._range:
            start, end = self._range
            rows = rows[start:end + 1]
        if self._maybe_single or self._single:
            return SimpleNamespace(data=(rows[0] if rows else None))
        return SimpleNamespace(data=rows)


class FakeTableClient:
    def __init__(self, tables):
        self.tables = tables

    def from_(self, name):
        return FakeQuery(self.tables.get(name, []))


def test_periodo_mes_rejeita_futuro():
    agora = datetime.now(TZ)
    ano = agora.year + 1
    with pytest.raises(HTTPException) as exc:
        svc.periodo_mes(ano, 1)
    assert exc.value.status_code == 422


def test_periodo_mes_fora_retencao():
    agora = datetime.now(TZ)
    # escolhe um mês claramente inteiro fora da janela de 100 dias
    antigo = agora - timedelta(days=200)
    inicio, fim, corte, fora = svc.periodo_mes(antigo.year, antigo.month)
    assert inicio.tzinfo == TZ
    assert fim > inicio
    assert fora is True


def test_periodo_mes_dentro_retencao():
    agora = datetime.now(TZ)
    inicio, fim, corte, fora = svc.periodo_mes(agora.year, agora.month)
    assert fora is False
    assert inicio.day == 1


def test_validar_payload_whitelist():
    payload = {
        "ano": 2026, "mes": 1,
        "empresas": ["c1"],
        "tipos": [{"tipo": "nfe", "categoria": "hack"}],
        "incluir_pdf": False,
    }
    with pytest.raises(HTTPException) as exc:
        svc.validar_payload(payload)
    assert exc.value.status_code == 422


def test_validar_payload_limite_empresas(monkeypatch):
    monkeypatch.setattr(svc, "MAX_EMPRESAS", 1)
    payload = {
        "ano": 2026, "mes": 1,
        "empresas": ["c1", "c2"],
        "tipos": [{"tipo": "nfe", "categoria": "recebidas"}],
        "incluir_pdf": False,
    }
    with pytest.raises(HTTPException) as exc:
        svc.validar_payload(payload)
    assert "máximo" in str(exc.value.detail).lower()


def test_empresa_apta_requer_certificado_e_schedule_enabled():
    client = FakeTableClient({
        "company_certificates": [{"company_id": "c1"}],
        "document_sync_schedules": [
            {"company_id": "c1", "owner_user_id": "u1", "enabled": True, "last_run_at": "2026-01-01T00:00:00Z"}
        ],
    })
    apta, ultima = svc.empresa_apta(client, "c1", "u1")
    assert apta is True
    assert ultima == "2026-01-01T00:00:00Z"


def test_empresa_apta_ignora_pause_reason_e_usa_enabled():
    # schedule desabilitado não conta, mesmo que exista; pause_reason não é critério
    client = FakeTableClient({
        "company_certificates": [{"company_id": "c1"}],
        "document_sync_schedules": [
            {"company_id": "c1", "owner_user_id": "u1", "enabled": False, "pause_reason": "manual", "last_run_at": "2026-01-01T00:00:00Z"}
        ],
    })
    apta, _ = svc.empresa_apta(client, "c1", "u1")
    assert apta is False


def test_empresa_apta_um_ativo_entre_inativos():
    # query filtra enabled=True, então só ativos retornam
    client = FakeTableClient({
        "company_certificates": [{"company_id": "c1"}, {"company_id": "c1"}],
        "document_sync_schedules": [
            {"company_id": "c1", "owner_user_id": "u1", "enabled": True, "last_run_at": "2026-02-01T00:00:00Z"}
        ],
    })
    apta, _ = svc.empresa_apta(client, "c1", "u1")
    assert apta is True


def test_categoria_nfe_recebidas_vs_transportadas(monkeypatch):
    monkeypatch.setattr(svc, "tem_colunas_papeis", lambda: True)
    row_rec = {"document_type": "nfe_recebida", "aba": "recebida", "emitente_cnpj": "", "destinatario_cnpj": ""}
    row_transp = {"document_type": "nfe_recebida", "aba": "transporte", "emitente_cnpj": "", "destinatario_cnpj": ""}
    assert svc._categoria_bate("nfe", "recebidas", row_rec, "11111111000111") is True
    assert svc._categoria_bate("nfe", "transportadas", row_rec, "11111111000111") is False
    assert svc._categoria_bate("nfe", "transportadas", row_transp, "11111111000111") is True
    assert svc._categoria_bate("nfe", "recebidas", row_transp, "11111111000111") is False


def test_categoria_nfse_emitidas_recebidas():
    emit = {"document_type": "nfse", "emitente_cnpj": "11.111.111/0001-11", "destinatario_cnpj": "22.222.222/0001-22"}
    rec = {"document_type": "nfse", "emitente_cnpj": "22.222.222/0001-22", "destinatario_cnpj": "11.111.111/0001-11"}
    assert svc._categoria_bate("nfse", "emitidas", emit, "11111111000111") is True
    assert svc._categoria_bate("nfse", "recebidas", emit, "11111111000111") is False
    assert svc._categoria_bate("nfse", "recebidas", rec, "11111111000111") is True
    assert svc._categoria_bate("nfse", "emitidas", rec, "11111111000111") is False


def test_iter_documentos_filtra_mes_empresa_e_categoria(monkeypatch):
    monkeypatch.setattr(svc, "tem_colunas_papeis", lambda: True)
    rows = [
        {"id": "1", "company_id": "c1", "document_type": "nfe_emitida", "document_key": "K1", "emitida_em": "2026-03-10T10:00:00+00:00", "storage_path": "a.xml", "xml_disponivel": True, "aba": None, "emitente_cnpj": "11111111000111", "destinatario_cnpj": ""},
        {"id": "2", "company_id": "c1", "document_type": "nfe_emitida", "document_key": "K2", "emitida_em": "2026-04-01T10:00:00+00:00", "storage_path": "b.xml", "xml_disponivel": True, "aba": None, "emitente_cnpj": "11111111000111", "destinatario_cnpj": ""},
        {"id": "3", "company_id": "c2", "document_type": "nfe_emitida", "document_key": "K3", "emitida_em": "2026-03-10T10:00:00+00:00", "storage_path": "c.xml", "xml_disponivel": True, "aba": None, "emitente_cnpj": "22222222000122", "destinatario_cnpj": ""},
    ]
    client = FakeTableClient({"document_index": rows})
    inicio = datetime(2026, 3, 1, tzinfo=TZ)
    fim = datetime(2026, 4, 1, tzinfo=TZ)
    got = list(svc.iter_documentos(client, "c1", "11111111000111", inicio, fim, "nfe", "emitidas"))
    assert [r["id"] for r in got] == ["1"]


def test_excel_escape_formula():
    assert svc._safe_excel("=1+1") == "'=1+1"
    assert svc._safe_excel("+cmd") == "'+cmd"
    assert svc._safe_excel("-2") == "'-2"
    assert svc._safe_excel("@sum") == "'@sum"
    assert svc._safe_excel("normal") == "normal"


def test_montar_relatorio_xlsx_gera_abas_e_colunas_por_tipo():
    grupos = [
        {"tipo": "nfe", "categoria": "emitidas", "empresa": "Empresa 1", "cnpj_empresa": "11111111000111", "arquivo": "XML disponível", "pdf": "Não solicitado",
         "row": {"document_key": "CHAVE1", "numero": "1", "serie": "1", "emitente_nome": "Empresa 1", "emitente_cnpj": "11111111000111", "destinatario_nome": "Cliente", "destinatario_cnpj": "22222222000122", "emitida_em": "2026-03-10T12:00:00-03:00", "valor": 10, "situacao": "autorizada", "origem": "nfe", "cfops": ["5102"], "finalidade": "1", "documento_nivel": "completo"}},
        {"tipo": "nfce", "categoria": "emitidas", "empresa": "Empresa 1", "cnpj_empresa": "11111111000111", "arquivo": "XML disponível", "pdf": "Não solicitado",
         "row": {"document_key": "CHAVE2", "numero": "2", "serie": "1", "emitente_nome": "Empresa 1", "emitente_cnpj": "11111111000111", "destinatario_nome": "", "destinatario_cnpj": "", "emitida_em": "2026-03-10T12:00:00-03:00", "valor": 20, "situacao": "autorizada", "origem": "sefaz"}},
    ]
    b = svc.montar_relatorio_xlsx(grupos)
    import io
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(b))
    assert "NFe" in wb.sheetnames
    assert "NFCe" in wb.sheetnames
    ws_nfe = wb["NFe"]
    headers = [c.value for c in next(ws_nfe.iter_rows(min_row=1, max_row=1))]
    assert "Chave de acesso" in headers
    assert "CFOP" in headers  # específico NF-e
    assert "Arquivo" in headers
    ws_nfce = wb["NFCe"]
    headers_nfce = [c.value for c in next(ws_nfce.iter_rows(min_row=1, max_row=1))]
    assert "CFOP" not in headers_nfce  # NFC-e não tem CFOP no relatório



def test_montar_nome_zip_sanitiza():
    nome = svc.montar_nome_zip(2026, 3, [{"nome_exibicao": "ACME / BRASIL:LTDA", "cnpj": "11"}])
    assert nome.startswith("fechamento_2026-03_")
    assert "/" not in nome and "\\" not in nome
    assert nome.endswith(".zip")
