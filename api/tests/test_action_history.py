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
