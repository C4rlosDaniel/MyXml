"""Configuração via variáveis de ambiente (api/.env)."""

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
    # Módulo NFS-e (ADN) — desligado até existir certificado credenciado.
    nfse_enabled: bool = False
    nfse_adn_env: str = "homologacao"  # homologacao | producao
    # Módulo SPED Fiscal (EFD ICMS/IPI) — geração manual no PVA.
    # O padrão é desligado para não alterar o comportamento atual da API.
    sped_enabled: bool = False
    # Captura automática via SEFAZ permanece desligada até autorização explícita.
    sped_capture_enabled: bool = False
    # Módulo NF-e recebida (Ambiente Nacional) — somente consulta/download.
    nfe_enabled: bool = False
    nfe_env: str = "homologacao"  # homologacao | producao
    nfe_cuf_autor: str = "35"  # UF do autor (35 = SP)
    # Consulta de NF-e emitida (autorizador da UF) — por chave de acesso.
    nfe_consulta_url_homologacao: str = (
        "https://homologacao.nfe.fazenda.sp.gov.br/ws/nfeconsultaprotocolo4.asmx"
    )
    nfe_consulta_url_producao: str = (
        "https://nfe.fazenda.sp.gov.br/ws/nfeconsultaprotocolo4.asmx"
    )

    # Fase 1: consulta unificada via document_index (read model). Desligado por padrao.
    document_index_enabled: bool = False
    # Automacao: throttle unico de SEFAZ e busca automatica. Desligados por padrao;
    # ligar somente em homologacao controlada (sem Ciencia automatica).
    sefaz_throttle_enabled: bool = False
    auto_sync_enabled: bool = False
    # Fase 6: Manifestacao do destinatario. NUNCA transmitir eventos quando desligado.
    manifestacao_enabled: bool = False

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
