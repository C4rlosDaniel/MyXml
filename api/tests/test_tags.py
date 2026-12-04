from __future__ import annotations

from types import SimpleNamespace

from fastapi import HTTPException

from app.routers import documents, tags


class FakeResponse:
    def __init__(self, data):
        self.data = data


class FakeQuery:
    def __init__(self, store, table):
        self.store = store
        self.table = table
        self._op = "select"
        self._payload = None
        self._filters = []
        self._in = None
        self._order = None

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, field, value):
        self._filters.append((field, value))
        return self

    def in_(self, field, values):
        self._in = (field, set(values))
        return self

    def order(self, *args, **kwargs):
        self._order = args
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = payload
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = payload
        return self

    def upsert(self, payload, **_kwargs):
        self._op = "upsert"
        self._payload = payload
        return self

    def delete(self):
        self._op = "delete"
        return self

    def maybe_single(self):
        self._maybe_single = True
        return self

    def execute(self):
        rows = list(self.store.setdefault(self.table, []))
        for field, value in self._filters:
            rows = [r for r in rows if str(r.get(field)) == str(value)]
        if self._in:
            field, values = self._in
            values = {str(v) for v in values}
            rows = [r for r in rows if str(r.get(field)) in values]

        if self._op == "select":
            data = rows[0] if getattr(self, "_maybe_single", False) else rows
            return FakeResponse(data)

        if self._op == "insert":
            payloads = self._payload if isinstance(self._payload, list) else [self._payload]
            inserted = []
            for payload in payloads:
                row = dict(payload)
                row.setdefault("id", f"{self.table}-{len(self.store[self.table]) + 1}")
                # unique (company_id,name_normalized) for tags
                if self.table == "tags":
                    for existing in self.store[self.table]:
                        if (
                            existing.get("company_id") == row.get("company_id")
                            and existing.get("name_normalized") == row.get("name_normalized")
                        ):
                            from postgrest.exceptions import APIError
                            err = APIError({"message": "duplicate", "code": "23505", "details": "", "hint": ""})
                            err.code = "23505"
                            raise err
                # primary key for document_tags
                if self.table == "document_tags":
                    exists = any(
                        existing.get("company_id") == row.get("company_id")
                        and existing.get("document_type") == row.get("document_type")
                        and existing.get("document_key") == row.get("document_key")
                        and existing.get("tag_id") == row.get("tag_id")
                        for existing in self.store[self.table]
                    )
                    if exists:
                        continue
                self.store[self.table].append(row)
                inserted.append(row)
            return FakeResponse(inserted)

        if self._op == "update":
            updated = []
            for row in self.store[self.table]:
                match = all(str(row.get(f)) == str(v) for f, v in self._filters)
                if match:
                    row.update(self._payload)
                    updated.append(dict(row))
            # unique check for tags
            if self.table == "tags":
                seen = set()
                for row in self.store[self.table]:
                    key = (row.get("company_id"), row.get("name_normalized"))
                    if key in seen:
                        from postgrest.exceptions import APIError
                        err = APIError({"message": "duplicate", "code": "23505", "details": "", "hint": ""})
                        err.code = "23505"
                        raise err
                    seen.add(key)
            return FakeResponse(updated)

        if self._op == "upsert":
            # naive: treat as insert with PK conflict ignore for document_tags
            self._op = "insert"
            return self.execute()

        if self._op == "delete":
            kept = []
            deleted = []
            for row in self.store[self.table]:
                match = all(str(row.get(f)) == str(v) for f, v in self._filters)
                if self._in:
                    field, values = self._in
                    values = {str(v) for v in values}
                    match = match and str(row.get(field)) in values
                if match:
                    deleted.append(dict(row))
                else:
                    kept.append(row)
            self.store[self.table] = kept
            return FakeResponse(deleted)

        return FakeResponse([])


class FakeClient:
    def __init__(self, store=None):
        self.store = store or {}

    def from_(self, table):
        return FakeQuery(self.store, table)


def _user():
    return {"id": "u-1", "role": "admin", "email": "admin@x.com"}


def test_normalizar_nome_e_cor():
    assert tags._normalizar_nome("  Bar   ") == "Bar"
    assert tags._normalizar_cor("#ff8800") == "#FF8800"
    assert tags._normalizar_cor("") is None


def test_document_key_normaliza_chave_44():
    assert documents._normalizar_chave("3526 1130 7204 2000 0103 6500 1000 0012 3100 0000 010") == "3526113072042000010365001000001231000000010"


def test_crud_tag_e_isolamento(monkeypatch):
    store = {
        "tags": [
            {"id": "t1", "company_id": "co-a", "name": "Bar", "name_normalized": "bar", "color": None},
        ],
        "document_tags": [],
        "document_tag_events": [],
    }
    fake = FakeClient(store)
    monkeypatch.setattr(tags, "get_supabase_admin", lambda: fake)
    monkeypatch.setattr(tags, "_guard", lambda: None)
    monkeypatch.setattr(tags, "allowed_company_ids", lambda user, client: None)

    # listar
    resp = tags.listar_tags(company_id="co-a", user=_user())
    assert resp["items"][0]["name"] == "Bar"

    # criar
    created = tags.criar_tag({"company_id": "co-a", "name": "Mercado", "color": "#00aa00"}, user=_user())
    assert created["name_normalized"] == "mercado"

    # duplicada case-insensitive
    try:
        tags.criar_tag({"company_id": "co-a", "name": "  bar "}, user=_user())
    except HTTPException as exc:
        assert exc.status_code == 409
    else:
        raise AssertionError("deveria bloquear duplicata")

    # atualizar
    updated = tags.atualizar_tag("t1", {"name": "Barzinho"}, user=_user())
    assert updated["name"] == "Barzinho"

    # excluir
    msg = tags.excluir_tag("t1", user=_user())
    assert msg["message"] == "Etiqueta excluída."


def test_aplicar_remover_e_lote(monkeypatch):
    store = {
        "tags": [
            {"id": "t1", "company_id": "co-a", "name": "Bar", "name_normalized": "bar"},
            {"id": "t2", "company_id": "co-a", "name": "Loja", "name_normalized": "loja"},
        ],
        "document_tags": [],
        "document_tag_events": [],
    }
    fake = FakeClient(store)
    monkeypatch.setattr(documents, "get_supabase_admin", lambda: fake)
    monkeypatch.setattr(documents, "_guard", lambda: None)
    monkeypatch.setattr(documents, "allowed_company_ids", lambda user, client: None)

    payload = {
        "company_id": "co-a",
        "document_type": "nfe_emitida",
        "document_key": "35261130720420000103650010000001231000000010",
        "tag_ids": ["t1", "t2"],
    }
    r1 = documents.aplicar_etiquetas(payload, user=_user())
    assert r1["affected"] == 2
    assert len(store["document_tags"]) == 2
    assert len(store["document_tag_events"]) == 2

    # idempotente
    r2 = documents.aplicar_etiquetas(payload, user=_user())
    assert len(store["document_tags"]) == 2

    # remover
    r3 = documents.remover_etiquetas({**payload, "tag_ids": ["t1"]}, user=_user())
    assert len(store["document_tags"]) == 1
    assert store["document_tags"][0]["tag_id"] == "t2"

    # bulk
    r4 = documents.etiquetar_em_lote({
        "company_id": "co-a",
        "action": "apply",
        "tag_ids": ["t1"],
        "items": [
            {"document_type": "nfe_emitida", "document_key": "11111111111111111111111111111111111111111111"},
            {"document_type": "nfce", "document_key": "22222222222222222222222222222222222222222222"},
        ],
    }, user=_user())
    assert r4["affected"] == 2


def test_isolamento_empresa(monkeypatch):
    store = {"tags": [{"id": "t1", "company_id": "co-a", "name": "Bar", "name_normalized": "bar"}], "document_tags": [], "document_tag_events": []}
    fake = FakeClient(store)
    monkeypatch.setattr(tags, "get_supabase_admin", lambda: fake)
    monkeypatch.setattr(tags, "_guard", lambda: None)
    monkeypatch.setattr(tags, "allowed_company_ids", lambda user, client: ["co-b"])

    try:
        tags.listar_tags(company_id="co-a", user={"id": "u", "role": "contador"})
    except HTTPException as exc:
        assert exc.status_code == 403
    else:
        raise AssertionError("deveria bloquear empresa alheia")
