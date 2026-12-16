from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.services import cnpj as cnpj_service


class ProfileCreateIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=6, max_length=128)
    cnpj_responsavel: str = Field(min_length=14, max_length=18)
    role: Literal["gestor", "contador"]
    days: int = Field(default=30, ge=0, le=3650)
    max_contadores: int | None = Field(default=None, ge=0, le=999)
    max_certificados_empresas: int | None = Field(default=None, ge=0, le=999)
    certificate_company_ids: list[str] = Field(default_factory=list)
    permissions: dict[str, bool] | None = None

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        value = value.strip().lower()
        if "@" not in value or "." not in value.split("@")[-1]:
            raise ValueError("E-mail inválido.")
        return value

    @field_validator("cnpj_responsavel")
    @classmethod
    def validate_cnpj_responsavel(cls, value: str) -> str:
        normalized = cnpj_service.normalizar(value)
        if not cnpj_service.valido(normalized):
            raise ValueError("CNPJ inválido.")
        return normalized


class ProfileUpdateIn(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    cnpj_responsavel: str | None = Field(default=None, min_length=14, max_length=18)
    status: Literal["pendente", "ativo", "bloqueado", "expirado"] | None = None
    max_contadores: int | None = Field(default=None, ge=0, le=999)
    max_certificados_empresas: int | None = Field(default=None, ge=0, le=999)
    valid_until: datetime | None = None
    days: int | None = Field(default=None, ge=0, le=3650)
    certificate_company_ids: list[str] | None = None
    permissions: dict[str, bool] | None = None

    @field_validator("cnpj_responsavel")
    @classmethod
    def validate_cnpj_responsavel(cls, value: str | None) -> str | None:
        if value is None:
            return value
        normalized = cnpj_service.normalizar(value)
        if not cnpj_service.valido(normalized):
            raise ValueError("CNPJ inválido.")
        return normalized


class PasswordResetIn(BaseModel):
    password: str = Field(min_length=6, max_length=128)


class LicenseCodeOut(BaseModel):
    user_id: str
    role_scope: str
    code: str
    generated_at: datetime | None = None


class MachineOut(BaseModel):
    id: str
    kind: str
    nickname: str | None = None
    status: str
    bound_at: datetime | None = None
    last_seen_at: datetime | None = None
    revoked_at: datetime | None = None


class ProfileOut(BaseModel):
    id: str
    full_name: str
    email: str
    cnpj_responsavel: str | None = None
    terms_accepted: bool = True
    role: str
    created_by: str | None = None
    max_contadores: int | None = None
    permissions: dict[str, bool] | None = None
    device_binding_required: bool = False
    created_at: datetime | None = None
    license_id: str | None = None
    license_status: str | None = None
    valid_until: datetime | None = None
    max_certificados_empresas: int | None = None
    certificate_company_ids: list[str] = Field(default_factory=list)
    machines: list[MachineOut] = Field(default_factory=list)


class ProfileListOut(BaseModel):
    items: list[ProfileOut]
    role: str
    limit: dict[str, int | None]


class ProfileCreatedOut(BaseModel):
    profile: ProfileOut
    license_code: str


class CertificateOut(BaseModel):
    company_id: str
    cnpj: str
    razao_social: str
    nome_exibicao: str
    valido_ate: datetime | None = None
    fingerprint_sha256: str | None = None


class MessageOut(BaseModel):
    message: str
