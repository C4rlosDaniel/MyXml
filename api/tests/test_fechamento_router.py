from __future__ import annotations

import io
import zipfile
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from app.main import app
from app.routers import fechamento as router
from app.services import fechamento_service as svc
import pytest


TZ = ZoneInfo("America/Sao_Paulo")


class _FakeStorage:
    def __init__(self, files):
        self.files = files
    def download(self, path):
        if path not in self.files:
            raise FileNotFoundError(path)
        return self.files[path]


class _FakeStorageBucket:
    def __init__(self, files):
        self.files = files
    def from_(self, bucket):
        return _FakeStorage(self.files)


class _FakeClient:
    def __init__(self, tables, files=None):
        self._tables = tables
        self.storage = _FakeStorageBucket(files or {})

    def from_(self, name):
        from tests.test_fechamento_service import FakeQuery
        return FakeQuery(self._tables.get(name, []))


def _base_tables():
    return {
        "company_certificates": [{"company_id": "c1"}],
        "document_sync_schedules": [
            {"company_id": "c1", "owner_user_id": "u1", "enabled": True, "last_run_at": "2026-03-01T00:00:00Z", "pause_reason": "ignored"}
        ],
        "companies": [{"id": "c1", "cnpj": "11111111000111", "razao_social": "Empresa 1", "nome_exibicao": "Empresa 1"}],
        "document_index": [
            {
                "id": "d1", "company_id": "c1", "document_type": "nfe_emitida", "document_key": "CHAVE1", "numero": "1",
                "serie": "1", "emitida_em": "2026-03-10T12:00:00-03:00", "valor": 100.0, "situacao": "autorizada",
                "emitente_cnpj": "11111111000111", "emitente_nome": "Empresa 1", "destinatario_cnpj": "22222222000122",
                "destinatario_nome": "Cliente", "storage_path": "xml/chave1.xml", "xml_disponivel": True,
                "documento_nivel": "completo", "origem": "nfe", "aba": None,
            },
            {
                "id": "d2", "company_id": "c1", "document_type": "nfe_emitida", "document_key": "CHAVE2", "numero": "2",
                "serie": "1", "emitida_em": "2026-03-11T12:00:00-03:00", "valor": 50.0, "situacao": "autorizada",
                "emitente_cnpj": "11111111000111", "emitente_nome": "Empresa 1", "destinatario_cnpj": "22222222000122",
                "destinatario_nome": "Cliente", "storage_path": None, "xml_disponivel": False,
                "documento_nivel": "resumo", "origem": "nfe", "aba": None,
            },
        ],
    }


def test_resumo_bloqueia_empresa_sem_busca_automatica(monkeypatch):
    tables = _base_tables()
    tables["document_sync_schedules"] = []  # sem ativo
    fake = _FakeClient(tables)
    monkeypatch.setattr(router, "get_supabase_admin", lambda: fake)
    monkeypatch.setattr(svc, "guard_mock", lambda: None)
    monkeypatch.setattr(router, "allowed_company_ids", lambda user, client: ["c1"])
    app.dependency_overrides[router.get_current_user] = lambda: {"id": "u1", "role": "user"}
    try:
        client = TestClient(app)
        resp = client.post("/fechamento/resumo", json={"ano": 2026, "mes": 3, "empresas": ["c1"], "tipos": [{"tipo": "nfe", "categoria": "emitidas"}], "incluir_pdf": False})
        assert resp.status_code == 403
        assert "Busca automática" in resp.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_resumo_empresa_com_um_certificado_ativo_e_outro_inativo(monkeypatch):
    tables = _base_tables()
    # 2 certificados na empresa; schedules: um enabled false/outro true (query retorna enabled=true)
    tables["company_certificates"] = [{"company_id": "c1"}, {"company_id": "c1"}]
    tables["document_sync_schedules"] = [
        {"company_id": "c1", "owner_user_id": "u1", "enabled": True, "last_run_at": "2026-03-01T00:00:00Z"},
    ]
    fake = _FakeClient(tables)
    monkeypatch.setattr(router, "get_supabase_admin", lambda: fake)
    monkeypatch.setattr(svc, "guard_mock", lambda: None)
    monkeypatch.setattr(router, "allowed_company_ids", lambda user, client: ["c1"])
    app.dependency_overrides[router.get_current_user] = lambda: {"id": "u1", "role": "user"}
    try:
        client = TestClient(app)
        resp = client.post("/fechamento/resumo", json={"ano": 2026, "mes": 3, "empresas": ["c1"], "tipos": [{"tipo": "nfe", "categoria": "emitidas"}], "incluir_pdf": False})
        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] == 2
        assert body["total_com_arquivos"] == 1
        assert body["total_somente_metadados"] == 1
    finally:
        app.dependency_overrides.clear()


def test_download_mes_misto_gera_xml_e_relatorio(monkeypatch):
    tables = _base_tables()
    # mês dentro da retenção (relativo a hoje) para validar geração de XML
    from datetime import datetime
    from zoneinfo import ZoneInfo
    agora = datetime.now(ZoneInfo('America/Sao_Paulo'))
    ano, mes = agora.year, agora.month
    for row in tables['document_index']:
        row['emitida_em'] = f"{ano:04d}-{mes:02d}-10T12:00:00-03:00"
    files = {"xml/chave1.xml": b"<nfe>ok</nfe>"}
    fake = _FakeClient(tables, files)
    monkeypatch.setattr(router, "get_supabase_admin", lambda: fake)
    monkeypatch.setattr(svc, "guard_mock", lambda: None)
    monkeypatch.setattr(svc, "settings", type("S", (), {"storage_bucket": "docs"})())
    monkeypatch.setattr(router, "allowed_company_ids", lambda user, client: ["c1"])
    app.dependency_overrides[router.get_current_user] = lambda: {"id": "u1", "role": "user"}
    try:
        client = TestClient(app)
        resp = client.post("/fechamento/download", json={"ano": ano, "mes": mes, "empresas": ["c1"], "tipos": [{"tipo": "nfe", "categoria": "emitidas"}], "incluir_pdf": False})
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("application/zip")
        z = zipfile.ZipFile(io.BytesIO(resp.content))
        names = z.namelist()
        assert any(name.endswith("/xml/CHAVE1.xml") for name in names)
        assert any(name.endswith("/_relatorio_fechamento.xlsx") for name in names)
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(z.read([n for n in names if n.endswith('_relatorio_fechamento.xlsx')][0])))
        ws = wb.active
        headers = [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))]
        assert "Chave de acesso" in headers
        assert "Arquivo" in headers
        assert "PDF" in headers
        vals = []
        for row in ws.iter_rows(min_row=2):
            vals.extend([c.value for c in row])
        assert "CHAVE1" in str(vals)
        assert "CHAVE2" in str(vals)
    finally:
        app.dependency_overrides.clear()


def test_download_fora_retencao_so_relatorio(monkeypatch):
    tables = _base_tables()
    # docs antigos
    tables["document_index"][0]["emitida_em"] = "2024-01-10T12:00:00-03:00"
    tables["document_index"][1]["emitida_em"] = "2024-01-11T12:00:00-03:00"
    fake = _FakeClient(tables, {"xml/chave1.xml": b"<nfe/>"})
    monkeypatch.setattr(router, "get_supabase_admin", lambda: fake)
    monkeypatch.setattr(svc, "guard_mock", lambda: None)
    monkeypatch.setattr(svc, "settings", type("S", (), {"storage_bucket": "docs"})())
    monkeypatch.setattr(router, "allowed_company_ids", lambda user, client: ["c1"])
    app.dependency_overrides[router.get_current_user] = lambda: {"id": "u1", "role": "user"}
    try:
        client = TestClient(app)
        resp = client.post("/fechamento/download", json={"ano": 2024, "mes": 1, "empresas": ["c1"], "tipos": [{"tipo": "nfe", "categoria": "emitidas"}], "incluir_pdf": True})
        assert resp.status_code == 200
        z = zipfile.ZipFile(io.BytesIO(resp.content))
        names = z.namelist()
        assert not any("/xml/" in n for n in names)
        assert not any("/pdf/" in n for n in names)
        assert any(n.endswith("_relatorio_fechamento.xlsx") for n in names)
    finally:
        app.dependency_overrides.clear()


def test_download_nao_chama_sefaz_nem_jobs(monkeypatch):
    tables = _base_tables()
    fake = _FakeClient(tables, {"xml/chave1.xml": b"<nfe/>"})
    monkeypatch.setattr(router, "get_supabase_admin", lambda: fake)
    monkeypatch.setattr(svc, "guard_mock", lambda: None)
    monkeypatch.setattr(svc, "settings", type("S", (), {"storage_bucket": "docs"})())
    monkeypatch.setattr(router, "allowed_company_ids", lambda user, client: ["c1"])
    app.dependency_overrides[router.get_current_user] = lambda: {"id": "u1", "role": "user"}

    # se algum módulo de sync/worker for usado, falha
    import sys
    mod = type(sys)("app.workers.sync_worker")
    def _boom(*a, **k): raise AssertionError("sync_worker não deveria ser chamado")
    mod.executar_lote = _boom
    monkeypatch.setitem(sys.modules, "app.workers.sync_worker", mod)

    try:
        client = TestClient(app)
        resp = client.post("/fechamento/download", json={"ano": 2026, "mes": 3, "empresas": ["c1"], "tipos": [{"tipo": "nfe", "categoria": "emitidas"}], "incluir_pdf": False})
        assert resp.status_code == 200
    finally:
        app.dependency_overrides.clear()


def _preparar_mes_atual(tables):
    agora = datetime.now(TZ)
    for row in tables["document_index"]:
        row["emitida_em"] = f"{agora.year:04d}-{agora.month:02d}-10T12:00:00-03:00"
    return agora.year, agora.month


def test_download_inclui_relatorio_pdf_no_zip_por_padrao(monkeypatch):
    tables = _base_tables()
    ano, mes = _preparar_mes_atual(tables)
    fake = _FakeClient(tables, {"xml/chave1.xml": b"<nfe>ok</nfe>"})
    monkeypatch.setattr(router, "get_supabase_admin", lambda: fake)
    monkeypatch.setattr(svc, "guard_mock", lambda: None)
    monkeypatch.setattr(svc, "settings", type("S", (), {"storage_bucket": "docs"})())
    monkeypatch.setattr(router, "allowed_company_ids", lambda user, client: ["c1"])
    app.dependency_overrides[router.get_current_user] = lambda: {"id": "u1", "role": "user"}
    try:
        client = TestClient(app)
        resp = client.post("/fechamento/download", json={
            "ano": ano, "mes": mes, "empresas": ["c1"],
            "tipos": [{"tipo": "nfe", "categoria": "emitidas"}],
            "incluir_pdf": False,
        })
        assert resp.status_code == 200
        z = zipfile.ZipFile(io.BytesIO(resp.content))
        pdf_names = [n for n in z.namelist() if n.endswith("/_relatorio_fechamento.pdf")]
        assert len(pdf_names) == 1
        assert z.read(pdf_names[0]).startswith(b"%PDF")
    finally:
        app.dependency_overrides.clear()


def test_download_omite_relatorio_pdf_quando_desmarcado(monkeypatch):
    tables = _base_tables()
    ano, mes = _preparar_mes_atual(tables)
    fake = _FakeClient(tables, {"xml/chave1.xml": b"<nfe>ok</nfe>"})
    monkeypatch.setattr(router, "get_supabase_admin", lambda: fake)
    monkeypatch.setattr(svc, "guard_mock", lambda: None)
    monkeypatch.setattr(svc, "settings", type("S", (), {"storage_bucket": "docs"})())
    monkeypatch.setattr(router, "allowed_company_ids", lambda user, client: ["c1"])
    app.dependency_overrides[router.get_current_user] = lambda: {"id": "u1", "role": "user"}
    try:
        client = TestClient(app)
        resp = client.post("/fechamento/download", json={
            "ano": ano, "mes": mes, "empresas": ["c1"],
            "tipos": [{"tipo": "nfe", "categoria": "emitidas"}],
            "incluir_pdf": False, "incluir_relatorio_pdf": False,
        })
        assert resp.status_code == 200
        z = zipfile.ZipFile(io.BytesIO(resp.content))
        names = z.namelist()
        assert any(n.endswith("/_relatorio_fechamento.xlsx") for n in names)
        assert not any(n.endswith("/_relatorio_fechamento.pdf") for n in names)
    finally:
        app.dependency_overrides.clear()


def test_download_continua_sem_pdf_se_gerador_falhar(monkeypatch):
    tables = _base_tables()
    ano, mes = _preparar_mes_atual(tables)
    fake = _FakeClient(tables, {"xml/chave1.xml": b"<nfe>ok</nfe>"})
    monkeypatch.setattr(router, "get_supabase_admin", lambda: fake)
    monkeypatch.setattr(svc, "guard_mock", lambda: None)
    monkeypatch.setattr(svc, "settings", type("S", (), {"storage_bucket": "docs"})())
    monkeypatch.setattr(router, "allowed_company_ids", lambda user, client: ["c1"])
    monkeypatch.setattr(router.fechamento_pdf_service, "montar_relatorio_pdf", lambda **kwargs: (_ for _ in ()).throw(RuntimeError("boom")))
    app.dependency_overrides[router.get_current_user] = lambda: {"id": "u1", "role": "user"}
    try:
        client = TestClient(app)
        resp = client.post("/fechamento/download", json={
            "ano": ano, "mes": mes, "empresas": ["c1"],
            "tipos": [{"tipo": "nfe", "categoria": "emitidas"}],
            "incluir_pdf": False,
        })
        assert resp.status_code == 200
        z = zipfile.ZipFile(io.BytesIO(resp.content))
        names = z.namelist()
        assert any(n.endswith("/_relatorio_fechamento.xlsx") for n in names)
        assert not any(n.endswith("/_relatorio_fechamento.pdf") for n in names)
    finally:
        app.dependency_overrides.clear()


def test_relatorio_pdf_endpoint_funciona_fora_da_retencao(monkeypatch):
    tables = _base_tables()
    tables["document_index"][0]["emitida_em"] = "2024-01-10T12:00:00-03:00"
    tables["document_index"][1]["emitida_em"] = "2024-01-11T12:00:00-03:00"
    fake = _FakeClient(tables)
    monkeypatch.setattr(router, "get_supabase_admin", lambda: fake)
    monkeypatch.setattr(svc, "guard_mock", lambda: None)
    monkeypatch.setattr(router, "allowed_company_ids", lambda user, client: ["c1"])
    app.dependency_overrides[router.get_current_user] = lambda: {"id": "u1", "role": "user"}
    try:
        client = TestClient(app)
        resp = client.post("/fechamento/relatorio-pdf", json={
            "ano": 2024, "mes": 1, "empresas": ["c1"],
            "tipos": [{"tipo": "nfe", "categoria": "emitidas"}],
            "incluir_pdf": True,
        })
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("application/pdf")
        assert "relatorio_fechamento_2024-01.pdf" in resp.headers["content-disposition"]
        assert resp.content.startswith(b"%PDF")
    finally:
        app.dependency_overrides.clear()


def test_relatorio_pdf_endpoint_limite_erros_500_amigavel(monkeypatch):
    tables = _base_tables()
    fake = _FakeClient(tables)
    monkeypatch.setattr(router, "get_supabase_admin", lambda: fake)
    monkeypatch.setattr(svc, "guard_mock", lambda: None)
    monkeypatch.setattr(router, "allowed_company_ids", lambda user, client: ["c1"])
    monkeypatch.setattr(router.fechamento_pdf_service, "montar_relatorio_pdf", lambda **kwargs: (_ for _ in ()).throw(RuntimeError("boom")))
    app.dependency_overrides[router.get_current_user] = lambda: {"id": "u1", "role": "user"}
    try:
        client = TestClient(app)
        resp = client.post("/fechamento/relatorio-pdf", json={
            "ano": 2024, "mes": 1, "empresas": ["c1"],
            "tipos": [{"tipo": "nfe", "categoria": "emitidas"}],
        })
        assert resp.status_code == 500
        assert "relatório PDF" in resp.json()["detail"]
    finally:
        app.dependency_overrides.clear()
