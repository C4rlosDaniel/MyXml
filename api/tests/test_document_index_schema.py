"""Detecção de colunas papeis/aba (migration 0030) com degradação segura."""

from __future__ import annotations

from types import SimpleNamespace

from app.services import document_index_schema


class FakeClient:
    def __init__(self, falhar: bool = False) -> None:
        self.falhar = falhar
        self.chamadas = 0

    def from_(self, _tabela: str):
        return self

    def select(self, *_a, **_k):
        self.chamadas += 1
        if self.falhar:
            raise RuntimeError('column document_index.aba does not exist')
        return self

    def limit(self, *_a):
        return self

    def execute(self):
        return SimpleNamespace(data=[])


def test_sem_migration_detecta_colunas_ausentes() -> None:
    document_index_schema.reiniciar_cache()
    assert document_index_schema.tem_colunas_papeis(FakeClient(falhar=True)) is False


def test_com_migration_detecta_e_memoriza() -> None:
    document_index_schema.reiniciar_cache()
    cliente = FakeClient()
    assert document_index_schema.tem_colunas_papeis(cliente) is True
    assert document_index_schema.tem_colunas_papeis(cliente) is True
    assert cliente.chamadas == 1


def test_cache_pode_ser_reiniciado() -> None:
    document_index_schema.reiniciar_cache()
    assert document_index_schema.tem_colunas_papeis(FakeClient(falhar=True)) is False
    document_index_schema.reiniciar_cache()
    assert document_index_schema.tem_colunas_papeis(FakeClient()) is True
    document_index_schema.reiniciar_cache()
