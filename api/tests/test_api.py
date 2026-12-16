from fastapi import HTTPException

from app.config import settings
from app.services import admin_password, certificate_vault


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_licenses_mock(client):
    response = client.get("/licenses")
    assert response.status_code == 200
    assert len(response.json()) >= 1


def test_download_requires_supabase(client):
    response = client.post("/downloads", json={"company_id": "x", "period": "2026-11"})
    assert response.status_code == 501


def test_validation_does_not_crash(client):
    response = client.post("/downloads", json={})
    assert response.status_code in (422, 501)


def test_vault_roundtrip():
    token = certificate_vault.encrypt(b"pfx-de-teste")
    assert certificate_vault.decrypt(token) == b"pfx-de-teste"


class _FakeResponse:
    def __init__(self, status_code: int, user_id: str = "admin-id") -> None:
        self.status_code = status_code
        self._user_id = user_id

    def json(self) -> dict:
        return {"user": {"id": self._user_id}}


def test_admin_password_uses_direct_http(monkeypatch):
    """Não pode chamar sign_in_with_password no cliente admin compartilhado:
    isso troca o header para o token do usuário e quebra o RLS nas limpezas."""
    chamados: list[dict] = []

    def fake_post(url, **kwargs):
        chamados.append(kwargs)
        return _FakeResponse(200)

    monkeypatch.setattr(settings, "mock_mode", False)
    monkeypatch.setattr(admin_password.httpx, "post", fake_post)
    admin_password.verify({"id": "admin-id", "email": "admin@myxml.com.br"}, "admin123")

    assert len(chamados) == 1
    assert chamados[0]["json"]["password"] == "admin123"


def test_acesso_empresa_contador(monkeypatch):
    """Contador só edita empresa da qual é membro; admin pode todas."""
    from fastapi import HTTPException

    from app.routers import empresas

    monkeypatch.setattr(
        empresas,
        "allowed_company_ids",
        lambda user, client: None if user.get("role") == "admin" else ["co-1"],
    )
    empresas._acesso_empresa("co-1", {"role": "contador", "id": "u"}, object())
    try:
        empresas._acesso_empresa("co-2", {"role": "contador", "id": "u"}, object())
    except HTTPException as exc:
        assert exc.status_code == 403
    else:
        raise AssertionError("contador não deveria acessar empresa alheia")
    empresas._acesso_empresa("co-2", {"role": "admin", "id": "u"}, object())


def test_maybe_data_none():
    """maybe_single().execute() devolve None quando não há linha (sem .data)."""
    from app.services.supabase_client import maybe_data

    assert maybe_data(None) is None


class _FakeDeleteResponse:
    def __init__(self, data):
        self.data = data


class _FakeDeleteQuery:
    def __init__(self, client, operacao: str) -> None:
        self.client = client
        self.operacao = operacao

    def eq(self, *_args, **_kwargs):
        return self

    def maybe_single(self):
        return self

    def execute(self):
        if self.operacao == "select":
            return _FakeDeleteResponse({"id": "co-1"} if self.client.existe else None)
        if self.client.falhar_delete:
            raise RuntimeError("action_history is immutable")
        self.client.apagou = True
        # O PostgREST real pode devolver data vazio mesmo apagando a linha.
        return _FakeDeleteResponse(None)


class _FakeDeleteTable:
    def __init__(self, client) -> None:
        self.client = client

    def select(self, *_args, **_kwargs):
        return _FakeDeleteQuery(self.client, "select")

    def delete(self):
        return _FakeDeleteQuery(self.client, "delete")


class _FakeDeleteClient:
    def __init__(self, existe: bool, falhar_delete: bool = False) -> None:
        self.existe = existe
        self.falhar_delete = falhar_delete
        self.apagou = False

    def from_(self, _tabela: str):
        return _FakeDeleteTable(self)


def test_excluir_empresa_nao_retorna_404_depois_de_apagar(monkeypatch):
    """O DELETE do PostgREST pode vir sem data; a empresa já foi confirmada."""
    from app.routers import empresas

    fake = _FakeDeleteClient(existe=True)
    monkeypatch.setattr(empresas, "get_supabase_admin", lambda: fake)
    monkeypatch.setattr(empresas, "_guard", lambda: None)
    monkeypatch.setattr(empresas, "_acesso_empresa", lambda *_a, **_k: None)

    assert empresas.excluir_empresa("co-1", {"id": "u", "role": "admin"}) == {
        "message": "Empresa removida."
    }
    assert fake.apagou is True


def test_excluir_empresa_erro_no_banco_retorna_503(monkeypatch):
    """Falha do banco vira erro tratado, sem derrubar a conexão sem CORS."""
    from app.routers import empresas

    fake = _FakeDeleteClient(existe=True, falhar_delete=True)
    monkeypatch.setattr(empresas, "get_supabase_admin", lambda: fake)
    monkeypatch.setattr(empresas, "_guard", lambda: None)
    monkeypatch.setattr(empresas, "_acesso_empresa", lambda *_a, **_k: None)

    try:
        empresas.excluir_empresa("co-1", {"id": "u", "role": "admin"})
    except HTTPException as exc:
        assert exc.status_code == 503
        assert "excluir a empresa" in str(exc.detail)
    else:
        raise AssertionError("falha do banco deveria retornar erro tratado")


def test_erro_nao_tratado_mantem_cors_para_o_frontend():
    from fastapi import FastAPI
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.testclient import TestClient

    from app.main import _ErrorBoundaryMiddleware

    app_teste = FastAPI()
    app_teste.add_middleware(_ErrorBoundaryMiddleware)
    app_teste.add_middleware(
        CORSMiddleware,
        allow_origins=["https://app.myfly.store"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app_teste.get("/boom")
    def boom():
        raise RuntimeError("falha inesperada")

    resposta = TestClient(app_teste).get("/boom", headers={"Origin": "https://app.myfly.store"})
    assert resposta.status_code == 500
    assert resposta.headers.get("access-control-allow-origin") == "https://app.myfly.store"
    assert "detail" in resposta.json()


def test_excluir_empresa_inexistente_retorna_404(monkeypatch):
    from app.routers import empresas

    fake = _FakeDeleteClient(existe=False)
    monkeypatch.setattr(empresas, "get_supabase_admin", lambda: fake)
    monkeypatch.setattr(empresas, "_guard", lambda: None)
    monkeypatch.setattr(empresas, "_acesso_empresa", lambda *_a, **_k: None)

    try:
        empresas.excluir_empresa("co-1", {"id": "u", "role": "admin"})
    except HTTPException as exc:
        assert exc.status_code == 404
    else:
        raise AssertionError("empresa inexistente deveria retornar 404")
    assert fake.apagou is False


def test_admin_password_wrong(monkeypatch):
    monkeypatch.setattr(settings, "mock_mode", False)
    monkeypatch.setattr(
        admin_password.httpx, "post", lambda *a, **k: _FakeResponse(401)
    )
    try:
        admin_password.verify({"id": "admin-id", "email": "admin@myxml.com.br"}, "errada")
    except HTTPException as exc:
        assert exc.status_code == 403
    else:
        raise AssertionError("senha errada deveria ser rejeitada")
