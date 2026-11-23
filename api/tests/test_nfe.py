from app.config import settings


def test_modulo_nfe_desabilitado_por_padrao(client, monkeypatch):
    monkeypatch.setattr(settings, "nfe_enabled", False)
    resposta = client.get("/nfe/config")
    assert resposta.status_code == 200
    assert resposta.json()["habilitado"] is False
    assert resposta.json()["ambiente"] == settings.nfe_env

    busca = client.post("/nfe/downloads", json={"company_id": "x"})
    assert busca.status_code == 501


def test_config_nfe_habilitado(client, monkeypatch):
    monkeypatch.setattr(settings, "nfe_enabled", True)
    monkeypatch.setattr(settings, "nfe_env", "homologacao")
    resposta = client.get("/nfe/config")
    assert resposta.status_code == 200
    assert resposta.json() == {"habilitado": True, "ambiente": "homologacao"}
