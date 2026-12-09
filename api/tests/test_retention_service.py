from __future__ import annotations

from types import SimpleNamespace

from app.services import retention_service as svc


class FakeQuery:
    def __init__(self, rows):
        self._rows = list(rows)
        self._filters = []
        self._order = []
        self._range = None

    def select(self, *a, **k): return self
    @property
    def not_(self):
        self._not = True
        return self

    def is_(self, field, value):
        # usado como .not_.is_(field, 'null')
        if getattr(self, '_not', False) and value == 'null':
            self._filters.append(('notnull', field, None))
            self._not = False
        else:
            self._filters.append(('is', field, value))
        return self
    def eq(self, field, value): self._filters.append(('eq', field, value)); return self
    def lt(self, field, value): self._filters.append(('lt', field, value)); return self
    def order(self, field, desc=False): self._order.append((field, desc)); return self
    def range(self, start, end): self._range = (start, end); return self
    def update(self, payload):
        self._update = payload
        return self

    def execute(self):
        rows = list(self._rows)
        for op, field, value in self._filters:
            if op == 'eq':
                rows = [r for r in rows if str(r.get(field)) == str(value)]
            elif op == 'lt':
                rows = [r for r in rows if str(r.get(field) or '') < str(value)]
            elif op == 'notnull':
                rows = [r for r in rows if r.get(field) is not None]
            elif op == 'is':
                rows = [r for r in rows if r.get(field) == value]
        if hasattr(self, '_update'):
            for r in rows:
                r.update(self._update)
        for field, desc in reversed(self._order):
            rows.sort(key=lambda r: (r.get(field) is None, r.get(field)), reverse=desc)
        if self._range:
            start, end = self._range
            rows = rows[start:end+1]
        return SimpleNamespace(data=rows)


class FakeStorageBucket:
    def __init__(self):
        self.removed = []
    def remove(self, paths):
        self.removed.extend(paths)
        return {"ok": True}


class FakeStorage:
    def __init__(self):
        self.bucket = FakeStorageBucket()
    def from_(self, name):
        return self.bucket


class FakeClient:
    def __init__(self, tables):
        self.tables = tables
        self.storage = FakeStorage()
    def from_(self, name):
        return FakeQuery(self.tables.setdefault(name, []))


def test_dry_run_nao_apaga_storage_nem_limpa_metadado(monkeypatch):
    tables = {
        'notes': [{'id': 'n1', 'emitida_em': '2020-01-01T00:00:00+00:00', 'storage_path': 'a/b.xml'}],
        'nfe_notes': [], 'nfe_emitidas_notes': [], 'nfse_notes': [],
    }
    fake = FakeClient(tables)
    monkeypatch.setattr(svc, 'get_supabase_admin', lambda: fake)
    monkeypatch.setattr(svc, 'settings', type('S', (), {'storage_bucket': 'docs'})())
    monkeypatch.setattr(svc, 'RETENCAO_ARQUIVOS_DIAS', 100)

    res = svc.executar_limpeza(apply=False)
    assert res['apply'] is False
    assert res['total_candidatos'] == 1
    assert res['total_removidos'] == 0
    assert fake.storage.bucket.removed == []
    # metadado preservado
    assert tables['notes'][0]['storage_path'] == 'a/b.xml'


def test_apply_remove_storage_e_limpa_storage_path(monkeypatch):
    tables = {
        'notes': [{'id': 'n1', 'emitida_em': '2020-01-01T00:00:00+00:00', 'storage_path': 'a/b.xml'}],
        'nfe_notes': [], 'nfe_emitidas_notes': [], 'nfse_notes': [],
    }
    fake = FakeClient(tables)
    monkeypatch.setattr(svc, 'get_supabase_admin', lambda: fake)
    monkeypatch.setattr(svc, 'settings', type('S', (), {'storage_bucket': 'docs'})())
    monkeypatch.setattr(svc, 'RETENCAO_ARQUIVOS_DIAS', 100)

    res = svc.executar_limpeza(apply=True)
    assert res['apply'] is True
    assert res['total_removidos'] == 1
    assert fake.storage.bucket.removed == ['a/b.xml']
    assert tables['notes'][0]['storage_path'] is None
