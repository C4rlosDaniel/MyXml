"""Filtro por aba (papel NF-e) na consulta indexada."""

from __future__ import annotations

from app.routers import documents


class FakeQuery:
    def __init__(self) -> None:
        self.chamadas: list[tuple[str, str, object]] = []

    def in_(self, campo: str, valores):
        self.chamadas.append(("in_", campo, list(valores)))
        return self

    def eq(self, campo: str, valor):
        self.chamadas.append(("eq", campo, valor))
        return self

    def gte(self, campo: str, valor):
        self.chamadas.append(("gte", campo, valor))
        return self

    def lte(self, campo: str, valor):
        self.chamadas.append(("lte", campo, valor))
        return self

    def ilike(self, campo: str, valor):
        self.chamadas.append(("ilike", campo, valor))
        return self


def _filtrar(*, aba: str | None = None, status_norm: str | None = None):
    consulta = FakeQuery()
    resultado = documents._apply_index_filters(
        consulta,
        tipos=["nfe_recebida"],
        dt_from=None,
        dt_to=None,
        status_norm=status_norm,
        q_norm="",
        date_field_norm="emitida_em",
        aba=aba,
    )
    assert resultado is consulta
    return consulta.chamadas


def test_filtro_por_aba_aplica_eq() -> None:
    chamadas = _filtrar(aba="transporte")
    assert ("eq", "aba", "transporte") in chamadas


def test_sem_aba_nao_filtra_por_aba() -> None:
    chamadas = _filtrar()
    assert all(not (metodo == "eq" and campo == "aba") for metodo, campo, _ in chamadas)


def test_filtro_por_aba_combina_com_tipo_e_status() -> None:
    chamadas = _filtrar(aba="citada", status_norm="autorizada")
    assert ("in_", "document_type", ["nfe_recebida"]) in chamadas
    assert ("eq", "situacao", "autorizada") in chamadas
    assert ("eq", "aba", "citada") in chamadas


def test_map_index_row_expoe_aba_e_papeis() -> None:
    linha = documents._map_index_row(
        {
            "id": "1",
            "company_id": "co-1",
            "document_type": "nfe_recebida",
            "document_key": "3526" + "0" * 40,
            "aba": "transporte",
            "papeis": ["recebida", "transporte"],
        }
    )
    assert linha["aba"] == "transporte"
    assert linha["papeis"] == ["recebida", "transporte"]
