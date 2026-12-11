from __future__ import annotations

from datetime import datetime
from pydantic import BaseModel, Field, field_validator

from app.services import cnpj as cnpj_service


class TermsStatusOut(BaseModel):
    required: bool
    accepted: bool
    current_version: str
    current_hash: str
    current_title: str
    profile_cnpj: str | None = None
    acceptance: dict | None = None


class TermsAcceptIn(BaseModel):
    accepted_name: str = Field(min_length=3, max_length=120)
    accepted_cnpj: str = Field(min_length=14, max_length=18)
    accepted: bool
    term_version: str
    term_hash: str

    @field_validator("accepted_name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        name = " ".join(value.strip().split())
        if len(name) < 3:
            raise ValueError("Informe o nome completo de quem está aceitando.")
        import re
        if not re.fullmatch(r"[A-Za-zÀ-ÖØ-öø-ÿ ]+", name):
            raise ValueError("O nome deve conter apenas letras e espaços.")
        # conta letras
        letters = [c for c in name if c.isalpha()]
        if len(letters) < 3:
            raise ValueError("O nome deve conter pelo menos 3 letras.")
        return name

    @field_validator("accepted_cnpj")
    @classmethod
    def validate_cnpj(cls, value: str) -> str:
        normalized = cnpj_service.normalizar(value)
        if not cnpj_service.valido(normalized):
            raise ValueError("CNPJ inválido.")
        return normalized


class TermsAcceptanceOut(BaseModel):
    id: str
    created_at: datetime | None = None
    user_id: str | None = None
    user_email: str
    user_role: str
    user_name: str | None = None
    accepted_name: str
    accepted_cnpj: str
    profile_cnpj: str | None = None
    term_version: str
    term_hash: str
    term_title: str
    ip_address: str | None = None


class TermsDeleteIn(BaseModel):
    admin_password: str = Field(min_length=1)
