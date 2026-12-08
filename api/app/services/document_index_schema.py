"""Detecção de esquema do document_index (papeis/aba).

A migration 0030 adiciona `papeis`/`aba`. Ela é aplicada de forma controlada
(exige confirmação), então o código tolera bancos ainda sem as colunas:
- a consulta funciona sem o filtro por aba;
- os runners mantêm o enriquecimento original, sem enviar colunas inexistentes.

O resultado é memorizado por processo. Após aplicar a migration, reinicie/redeploy
a API para habilitar os novos campos.
"""

from __future__ import annotations

_TEM_COLUNAS: bool | None = None


def reiniciar_cache() -> None:
    global _TEM_COLUNAS
    _TEM_COLUNAS = None


def tem_colunas_papeis(client) -> bool:
    """True quando document_index já possui `papeis`/`aba` (migration 0030)."""

    global _TEM_COLUNAS
    if _TEM_COLUNAS is not None:
        return _TEM_COLUNAS
    try:
        client.from_("document_index").select("aba").limit(1).execute()
        _TEM_COLUNAS = True
    except Exception:
        _TEM_COLUNAS = False
    return _TEM_COLUNAS
