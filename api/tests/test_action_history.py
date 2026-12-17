"""Testes do histórico de ações (visibilidade, IP, export)."""

from __future__ import annotations

from types import SimpleNamespace

from app.services import action_history_service
from app.services.permissions import modules_for_request, required_modules_for_request


def _row(**kwargs):
    base = {
        "id": "a1",
        "created_at": "2026-01-01T12:00:00+00:00",
        "actor_user_id": "u1",
        "actor_name": "Ana",
        "actor_email": "ana@x.com",
        "actor_role": "contador",
        "gestor_responsavel_id": "g1",
        "action_code": "LOGIN",
        "action_label": "Entrou no sistema",
        "module": "acesso",
        "target_type": "perfil",
        "target_id": "u1",
        "target_name": "Ana",
        "company_id": None,
        "company_name": None,
        "result": "sucesso",
        "result_reason": None,
        "origin": "manual",
        "details": None,
        "ip_address": "1.2.3.4",
    }
    base.update(kwargs)
    return base


def test_admin_can_see_ip():
    actor = {"id": "adm1", "role": "admin"}
    out = action_history_service._redact_ip(actor, _row())
    assert out["ip_address"] == "1.2.3.4"
    assert out["ip_visible"] is True


def test_gestor_sees_own_and_own_contador_ip():
    gestor = {"id": "g1", "role": "gestor"}
    own = action_history_service._redact_ip(gestor, _row(actor_user_id="g1", actor_role="gestor"))
    contador = action_history_service._redact_ip(gestor, _row(actor_user_id="u1", gestor_responsavel_id="g1"))
    outro = action_history_service._redact_ip(gestor, _row(actor_user_id="u2", gestor_responsavel_id="g2"))
    assert own["ip_address"] == "1.2.3.4"
    assert contador["ip_address"] == "1.2.3.4"
    assert outro["ip_address"] is None
    assert outro["ip_visible"] is False


def test_contador_sees_only_own_ip():
    contador = {"id": "u1", "role": "contador"}
    own = action_history_service._redact_ip(contador, _row(actor_user_id="u1"))
    other = action_history_service._redact_ip(contador, _row(actor_user_id="u2", actor_role="contador"))
    assert own["ip_address"] == "1.2.3.4"
    assert other["ip_address"] is None


def test_visibility_filter_scopes():
    assert action_history_service._visibility_filter({"id": "a", "role": "admin"}) == {"type": "all"}
    assert action_history_service._visibility_filter({"id": "g1", "role": "gestor"}) == {"type": "gestor", "id": "g1"}
    assert action_history_service._visibility_filter({"id": "u1", "role": "contador"}) == {"type": "actor", "id": "u1"}


def test_history_route_requires_historico_permission_mapping():
    assert modules_for_request("/history/actions") == {"historico"}
    assert modules_for_request("/history/actions/123") == {"historico"}
    assert required_modules_for_request("/history/actions", []) == [{"historico"}]


def test_get_client_ip_respects_trust_proxy_headers(monkeypatch):
    req = SimpleNamespace(headers={"x-forwarded-for": "9.9.9.9, 10.0.0.1"}, client=SimpleNamespace(host="127.0.0.1"))
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "true")
    assert action_history_service.get_client_ip(req) == "9.9.9.9"
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "false")
    assert action_history_service.get_client_ip(req) == "127.0.0.1"


def test_export_xlsx_redacts_ip_and_neutralizes_formula(monkeypatch):
    rows = [
        _row(actor_name="=EVIL()", action_label="+SUM(A1)", result_reason="-bad", ip_address="1.2.3.4"),
    ]

    class _Q:
        def __init__(self):
            self.count = 1
        def select(self, *a, **k): return self
        def eq(self, *a, **k): return self
        def or_(self, *a, **k): return self
        def gte(self, *a, **k): return self
        def lte(self, *a, **k): return self
        def order(self, *a, **k): return self
        def range(self, *a, **k): return self
        def execute(self): return SimpleNamespace(data=rows, count=1)

    class _Client:
        def table(self, name): return _Q()

    content, total = action_history_service.export_actions_xlsx(_Client(), actor={"id": "u2", "role": "contador"}, filters={})
    assert total == 1
    # should be xlsx bytes
    assert content[:2] == b"PK"
    # IP must be redacted for other contador
    from openpyxl import load_workbook
    from io import BytesIO
    wb = load_workbook(BytesIO(content))
    ws = wb.active
    # row 2: actor_name neutralized, action neutralized, reason neutralized, ip empty
    assert ws["B2"].value == "'=EVIL()"
    assert ws["E2"].value == "'+SUM(A1)"
    assert ws["J2"].value == "'-bad"

    assert ws["L2"].value in (None, "")  # ip redacted


def test_notifications_separation_admin_only_errors(monkeypatch):
    # ADM receives only system error/alert
    action = _row(origin='automatica', actor_role='sistema', result='falha', company_id='c1', gestor_responsavel_id='g1', target_type='empresa', target_id='c1')
    monkeypatch.setattr(action_history_service, '_admin_user_ids', lambda c: ['adm1'])
    monkeypatch.setattr(action_history_service, '_member_ids_for_company', lambda c, cid, roles: ['g1'] if roles == ['gestor'] else [])
    monkeypatch.setattr(action_history_service, '_user_role', lambda c, uid: None)

    captured = {}
    class _T:
        def upsert(self, rows, on_conflict=None):
            captured['rows'] = rows
            return self
        def execute(self):
            return SimpleNamespace(data=captured.get('rows'))
    class _C:
        def table(self, name):
            assert name == 'action_notifications'
            return _T()
    action_history_service._create_notifications_for_action(_C(), action)
    ids = {r['user_id'] for r in captured['rows']}
    assert 'adm1' in ids
    assert 'g1' in ids


def test_notifications_contador_only_own_profile(monkeypatch):
    action = _row(origin='automatica', actor_role='sistema', actor_user_id=None, result='sucesso', company_id='c1', gestor_responsavel_id='g1', target_type='perfil', target_id='u1')
    monkeypatch.setattr(action_history_service, '_admin_user_ids', lambda c: ['adm1'])
    monkeypatch.setattr(action_history_service, '_member_ids_for_company', lambda c, cid, roles: ['g1'] if roles == ['gestor'] else ['u2'])
    monkeypatch.setattr(action_history_service, '_user_role', lambda c, uid: 'contador' if uid == 'u1' else 'gestor')

    captured = {}
    class _T:
        def upsert(self, rows, on_conflict=None):
            captured['rows'] = rows
            return self
        def execute(self):
            return SimpleNamespace(data=captured.get('rows'))
    class _C:
        def table(self, name): return _T()
    action_history_service._create_notifications_for_action(_C(), action)
    ids = {r['user_id'] for r in captured['rows']}
    assert 'u1' in ids  # contador alvo
    assert 'g1' in ids  # gestor escopo/empresa
    assert 'adm1' not in ids  # ADM não recebe sucesso
    assert 'u2' not in ids  # outro contador não recebe


def test_export_configuravel_formata_fuso_colunas_e_formatos(monkeypatch):
    import csv
    import io
    from openpyxl import load_workbook

    rows = [
        _row(
            created_at="2026-12-17T02:30:00+00:00",
            actor_name="=EVIL()",
            actor_role="admin",
            action_label="Baixou XML em lote",
            module="documentos",
            company_name="Empresa X",
            result="falha",
            origin="manual",
        ),
        _row(
            id="a2",
            created_at="2026-12-17T12:00:00+00:00",
            actor_name="Sistema",
            actor_role="sistema",
            action_label="Rotina automática",
            module="acesso",
            company_name=None,
            result="sucesso",
            origin="automatica",
        ),
    ]

    class _Q:
        def select(self, *a, **k): return self
        def eq(self, *a, **k): return self
        def in_(self, *a, **k): return self
        def or_(self, *a, **k): return self
        def gte(self, *a, **k): return self
        def lte(self, *a, **k): return self
        def order(self, *a, **k): return self
        def range(self, *a, **k): return self
        def execute(self):
            return SimpleNamespace(data=rows, count=len(rows))

    class _Client:
        def table(self, name): return _Q()

    client = _Client()
    actor = {"id": "u2", "role": "contador"}

    content, total = action_history_service.export_actions_file(
        client, actor=actor, filters={}, modules=["documentos", "acesso"], fmt="xlsx",
    )
    assert total == 2
    wb = load_workbook(io.BytesIO(content))
    ws = wb.active
    assert [ws.cell(row=1, column=i).value for i in range(1, 8)] == action_history_service.EXPORT_HEADERS
    # Fuso America/Sao_Paulo (UTC-3) e formato brasileiro.
    assert ws["A2"].value == "16/12/2026 23:30"
    assert ws["B2"].value == "Documentos"
    assert ws["C2"].value == "Baixou XML em lote"
    assert ws["D2"].value == "'=EVIL()"
    assert ws["E2"].value == "ADM"
    assert ws["F2"].value == "Empresa X"
    assert ws["G2"].value == "Falha"
    assert ws["A3"].value == "17/12/2026 09:00"
    assert ws["D3"].value == "Sistema"
    assert ws["E3"].value == "Sistema"
    assert ws["G3"].value == "Sucesso"

    csv_content, csv_total = action_history_service.export_actions_file(
        client, actor=actor, filters={}, modules=["documentos"], fmt="csv",
    )
    assert csv_total == 2
    assert csv_content.startswith(b"\xef\xbb\xbf")
    parsed = list(csv.reader(io.StringIO(csv_content.decode("utf-8-sig"))))
    assert parsed[0] == action_history_service.EXPORT_HEADERS
    assert parsed[1][0] == "16/12/2026 23:30"
    assert parsed[1][6] == "Falha"

    pdf_content, pdf_total = action_history_service.export_actions_file(
        client, actor=actor, filters={}, modules=["documentos"], fmt="pdf",
    )
    assert pdf_total == 2
    assert pdf_content.startswith(b"%PDF")
    assert len(pdf_content) > 500


def test_export_categorias_conta_por_modulo():
    counts = {"acesso": 2, "documentos": 5}

    class _Q:
        def __init__(self):
            self.module = None
        def select(self, *a, **k): return self
        def eq(self, key, value):
            if key == "module":
                self.module = value
            return self
        def or_(self, *a, **k): return self
        def gte(self, *a, **k): return self
        def lte(self, *a, **k): return self
        def limit(self, *a, **k): return self
        def execute(self):
            value = counts.get(self.module, 0) if self.module else sum(counts.values())
            return SimpleNamespace(count=value, data=[])

    class _Client:
        def table(self, name): return _Q()

    result = action_history_service.count_actions_by_module(
        _Client(), actor={"id": "adm", "role": "admin"}, filters={},
    )
    by_module = {c["module"]: c["count"] for c in result["categories"]}
    assert by_module["acesso"] == 2
    assert by_module["documentos"] == 5
    assert by_module["empresas"] == 0
    assert result["total"] == 7


def test_export_endpoint_valida_modulos_e_nome_do_arquivo(monkeypatch):
    from fastapi import HTTPException
    from app.routers import history as history_router

    monkeypatch.setattr(history_router, "get_supabase_admin", lambda: object())
    monkeypatch.setattr(
        history_router.action_history_service,
        "export_actions_file",
        lambda client, *, actor, filters, modules, fmt: (b"conteudo", 12),
    )
    monkeypatch.setattr(history_router.action_history_service, "record_action", lambda *a, **k: None)

    resp = history_router.export_actions_file(
        format="csv",
        modules="acesso,documentos",
        period="7d",
        date_from=None,
        date_to=None,
        q=None,
        result=None,
        module=None,
        actor_user_id=None,
        action_code=None,
        origin=None,
        user={"id": "u1", "role": "admin"},
    )
    start, end = history_router._export_range_dates("7d", None, None)
    assert resp.headers["content-disposition"] == f'attachment; filename="historico-acoes_{start}_a_{end}.csv"'
    assert resp.media_type.startswith("text/csv")

    import pytest
    with pytest.raises(HTTPException) as exc:
        history_router.export_actions_file(
            format="xlsx",
            modules="",
            period="today",
            date_from=None,
            date_to=None,
            q=None,
            result=None,
            module=None,
            actor_user_id=None,
            action_code=None,
            origin=None,
            user={"id": "u1", "role": "admin"},
        )
    assert exc.value.status_code == 422

    with pytest.raises(HTTPException) as exc:
        history_router.export_actions_file(
            format="docx",
            modules="acesso",
            period="today",
            date_from=None,
            date_to=None,
            q=None,
            result=None,
            module=None,
            actor_user_id=None,
            action_code=None,
            origin=None,
            user={"id": "u1", "role": "admin"},
        )
    assert exc.value.status_code == 422


def test_notifications_manual_action_does_not_notify(monkeypatch):
    action = _row(origin='manual', actor_role='gestor', result='sucesso')
    called = {'v': False}
    class _T:
        def upsert(self, *a, **k):
            called['v'] = True
            return self
        def execute(self):
            return SimpleNamespace(data=[])
    class _C:
        def table(self, name): return _T()
    action_history_service._create_notifications_for_action(_C(), action)
    assert called['v'] is False
