"""Situação do aceite de termos nos perfis."""

from __future__ import annotations

from types import SimpleNamespace

from app.schemas.profile import ProfileOut
from app.services import profile_service


class FakeQuery:
    def __init__(self, rows: list[dict]):
        self.rows = rows
        self.single = False

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, *_args, **_kwargs):
        return self

    def in_(self, *_args, **_kwargs):
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, *_args, **_kwargs):
        return self

    def maybe_single(self):
        self.single = True
        return self

    def execute(self):
        if self.single:
            return SimpleNamespace(data=self.rows[0] if self.rows else None)
        return SimpleNamespace(data=self.rows)


class FakeClient:
    def __init__(self, tables: dict[str, list[dict]]):
        self.tables = tables

    def from_(self, table: str):
        return FakeQuery(self.tables.get(table, []))


def _profile_row() -> dict:
    return {
        "id": "f11c333e-3f10-4359-9be2-b82ce6c99cfb",
        "full_name": "Paulo Amaro de Lima",
        "email": "informatica@clubepirassununga.com.br",
        "cnpj_responsavel": "54851191000124",
        "role": "gestor",
        "created_by": "admin-1",
        "permissions": None,
        "device_binding_required": False,
        "created_at": "2026-12-16T13:00:00+00:00",
    }


def test_profile_out_serializa_terms_accepted_assinado():
    client = FakeClient(
        {
            "licenses": [
                {
                    "id": "lic-1",
                    "status": "ativo",
                    "valid_until": "2027-01-15T13:20:55+00:00",
                    "max_certificados_empresas": None,
                }
            ],
            "terms_acceptances": [{"id": "term-1"}],
        }
    )

    out = profile_service._profile_out(client, _profile_row())
    serialized = ProfileOut.model_validate(out)

    assert serialized.terms_accepted is True


def test_profile_out_serializa_terms_accepted_pendente():
    client = FakeClient(
        {
            "licenses": [
                {
                    "id": "lic-1",
                    "status": "ativo",
                    "valid_until": None,
                    "max_certificados_empresas": None,
                }
            ],
            "terms_acceptances": [],
        }
    )

    out = profile_service._profile_out(client, _profile_row())
    serialized = ProfileOut.model_validate(out)

    assert serialized.terms_accepted is False
