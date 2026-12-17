"""ConfiguraÃ§Ã£o via variÃ¡veis de ambiente (api/.env)."""

from __future__ import annotations

from functools import cached_property

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    database_url: str = ""
    cors_origins: str = "http://localhost:5173"
    storage_bucket: str = "documentos"
    cert_encryption_key: str = ""
    cert_encryption_key_file: str = ""
    mock_mode: bool = True
    alert_webhook_url: str = ""
    # MÃ³dulo NFS-e (ADN) â€” ligado por padrÃ£o; requer certificado credenciado no ADN/gov.br.
    nfse_enabled: bool = True
    nfse_adn_env: str = "homologacao"  # homologacao | producao
    # MÃ³dulo SPED Fiscal (EFD ICMS/IPI) â€” geraÃ§Ã£o manual no PVA. Habilitado.
    sped_enabled: bool = False
    # Captura automÃ¡tica via SEFAZ permanece desligada atÃ© autorizaÃ§Ã£o explÃ­cita.
    sped_capture_enabled: bool = False
    # MÃ³dulo NF-e recebida (Ambiente Nacional) â€” somente consulta/download. Ligado por padrao.
    nfe_enabled: bool = True
    nfe_env: str = "producao"  # homologacao | producao
    nfe_cuf_autor: str = "35"  # UF do autor (35 = SP)
    # Janela de emissão (dias) para baixar o XML completo de NF-e recebida.
    # Documentos mais antigos continuam avançando o NSU, mas não baixam XML. 0 desativa.
    nfe_max_age_days: int = 30
    # Consulta de NF-e emitida (autorizador da UF) â€” por chave de acesso.
    nfe_consulta_url_homologacao: str = (
        "https://homologacao.nfe.fazenda.sp.gov.br/ws/nfeconsultaprotocolo4.asmx"
    )
    nfe_consulta_url_producao: str = (
        "https://nfe.fazenda.sp.gov.br/ws/nfeconsultaprotocolo4.asmx"
    )

    # Fase 1: consulta unificada via document_index (read model). Ligado por padrao.
    document_index_enabled: bool = True
    # Automacao: throttle unico de SEFAZ e busca automatica. Ligados por padrao;
    # o usuario comum ainda deve autorizar a busca automatica em seu perfil/consulta.
    sefaz_throttle_enabled: bool = True
    auto_sync_enabled: bool = True
    # Fase 6: Manifestacao do destinatario. Ativa globalmente por padrao.
    manifestacao_enabled: bool = True
    # Exportacao de documentos (relatorio). Limite conservador para Render free.
    export_max_rows: int = 1000

    # LicenÃ§as com vÃ­nculo Ã  mÃ¡quina (perfis novos: gestor/contador).
    license_code_pepper: str = ""
    device_cookie_name: str = "myxml_device"
    # Em produÃ§Ã£o o cookie sÃ³ pode ser enviado por HTTPS. Em dev local use false.
    device_cookie_secure: bool = True
    device_cookie_max_age: int = 60 * 60 * 24 * 365
    # WebAuthn/Passkey: rp_id Ã© o domÃ­nio do FRONT (sem protocolo/porta).
    webauthn_rp_id: str = "localhost"
    webauthn_rp_name: str = "MyXml"
    webauthn_origin: str = "http://localhost:5173"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    @cached_property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def supabase_configured(self) -> bool:
        return bool(self.supabase_url and self.supabase_service_role_key)


settings = Settings()
