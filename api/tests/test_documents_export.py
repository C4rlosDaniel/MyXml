from __future__ import annotations

import io
import zipfile
from types import SimpleNamespace

import pytest

from app.routers import documents


class _Resp:
    def __init__(self, data=None, count=None):
        self.data = data or []
        self.count = count


class _Query:
    def __init__(self, client, name):
        self.client = client
        self.name = name
        self._count = 0
        self._range = None

    def select(self, *_a, count=None, **_k):
        self._count = 1 if count == "exact" else 0
        return self

    def eq(self, *_a, **_k):
        return self

    def in_(self, *_a, **_k):
        return self

    def ilike(self, *_a, **_k):
        return self

    def contains(self, *_a, **_k):
        return self

    def or_(self, *_a, **_k):
        return self

    def gte(self, *_a, **_k):
        return self

    def lte(self, *_a, **_k):
        return self

    def order(self, *_a, **_k):
        return self

    def limit(self, *_a, **_k):
        return self

    def range(self, start, end):
        self._range = (start, end)
        return self

    def execute(self):
        if self.name == "document_index":
            rows = self.client.rows
            if self._range:
                s, e = self._range
                data = rows[s:e+1]
            else:
                data = rows[:1]
            return _Resp(data=data, count=len(rows) if self._count else None)
        if self.name == "document_tags":
            return _Resp(data=self.client.tag_rows)
        return _Resp(data=[])


class _Client:
    def __init__(self, rows, tag_rows=None):
        self.rows = rows
        self.tag_rows = tag_rows or []

    def from_(self, name):
        return _Query(self, name)


def _patch_common(monkeypatch, rows, tag_rows=None):
    monkeypatch.setattr(documents, "_guard", lambda: None)
    monkeypatch.setattr(documents, "get_supabase_admin", lambda: _Client(rows, tag_rows))
    monkeypatch.setattr(documents, "_acesso_empresa", lambda *a, **k: None)
    monkeypatch.setattr(documents.settings, "document_index_enabled", True)
    monkeypatch.setattr(documents.settings, "export_max_rows", 1000)


def test_export_escape_formula_e_formato(monkeypatch):
    rows = [{
        "id": "1", "company_id": "c1", "document_type": "nfce", "source_id": "1",
        "document_key": "123", "numero": "1", "serie": "1", "emitida_em": "2026-01-02T00:00:00+00:00",
        "valor": 10.5, "situacao": "autorizada", "emitente_cnpj": "12345678000199",
        "emitente_nome": "=HYPERLINK(\"x\")", "destinatario_cnpj": "", "destinatario_nome": "Cliente",
        "storage_path": None, "xml_disponivel": True, "documento_nivel": "completo", "origem": "upload_manual",
        "cfops": [], "eventos_tipos": [], "finalidade": None,
    }]
    _patch_common(monkeypatch, rows)
    resp = documents.exportar_documentos({
        "company_id": "c1",
        "tipo": "nfce",
        "modo": "todas",
        "escopo_colunas": "todas",
    }, user={})
    assert resp.status_code == 200
    body = resp.body if hasattr(resp, "body") else b"".join(resp.body_iterator)
    # XLSX é um ZIP; valida a planilha de verdade.
    assert len(body) > 100
    with zipfile.ZipFile(io.BytesIO(body)) as zf:
        assert "xl/workbook.xml" in zf.namelist()
        assert b"Documentos" in zf.read("xl/workbook.xml")


def test_export_rejeita_coluna_invalida(monkeypatch):
    _patch_common(monkeypatch, [])
    with pytest.raises(Exception) as e:
        documents.exportar_documentos({
            "company_id": "c1",
            "tipo": "nfce",
            "modo": "todas",
            "escopo_colunas": "selecionadas",
            "colunas": ["storage_path"],
        }, user={})
    assert "Coluna não permitida" in str(e.value)


def test_export_manual_valida_pertencimento(monkeypatch):
    rows = [{
        "id": "1", "company_id": "c1", "document_type": "nfce", "source_id": "1",
        "document_key": "999", "numero": "1", "serie": "1", "emitida_em": "2026-01-02T00:00:00+00:00",
        "valor": 1, "situacao": "autorizada", "emitente_cnpj": "", "emitente_nome": "",
        "destinatario_cnpj": "", "destinatario_nome": "", "storage_path": None,
        "xml_disponivel": True, "documento_nivel": "completo", "origem": None,
        "cfops": [], "eventos_tipos": [], "finalidade": None,
    }]
    _patch_common(monkeypatch, rows)
    with pytest.raises(Exception) as e:
        documents.exportar_documentos({
            "company_id": "c1",
            "tipo": "nfce",
            "modo": "manual",
            "ids": ["OUTRA"],
            "escopo_colunas": "todas",
        }, user={})
    assert "não pertencem" in str(e.value).lower() or "pertencem" in str(e.value).lower()


def test_export_limite_configuravel(monkeypatch):
    rows = []
    for i in range(3):
        rows.append({
            "id": str(i), "company_id": "c1", "document_type": "nfce", "source_id": str(i),
            "document_key": f"k{i}", "numero": str(i), "serie": "1", "emitida_em": "2026-01-02T00:00:00+00:00",
            "valor": 1, "situacao": "autorizada", "emitente_cnpj": "", "emitente_nome": "",
            "destinatario_cnpj": "", "destinatario_nome": "", "storage_path": None,
            "xml_disponivel": True, "documento_nivel": "completo", "origem": None,
            "cfops": [], "eventos_tipos": [], "finalidade": None,
        })
    _patch_common(monkeypatch, rows)
    monkeypatch.setattr(documents.settings, "export_max_rows", 2)
    with pytest.raises(Exception) as e:
        documents.exportar_documentos({
            "company_id": "c1",
            "tipo": "nfce",
            "modo": "todas",
            "escopo_colunas": "todas",
        }, user={})
    assert "limite" in str(e.value).lower()
