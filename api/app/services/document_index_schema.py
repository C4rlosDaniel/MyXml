"""Detecção de esquema do document_index (papeis/aba e filtros avançados).

As migrations 0030/0031 são aplicadas de forma controlada (exigem confirmação),
então o código tolera bancos ainda sem as colunas:
- a consulta funciona sem os filtros/aba;
- os runners mantêm o enriquecimento original, sem enviar colunas inexistentes;
- o endpoint de facets informa `capabilities` para a UI desabilitar o filtro.

O resultado é memorizado por processo. Após aplicar a migration, reinicie/redeploy
a API para habilitar os novos campos.
"""

from __future__ import annotations

_TEM_COLUNAS_PAPEIS: bool | None = None
_TEM_COLUNAS_FILTROS: bool | None = None

# Todas as colunas da migration 0031 são criadas juntas; uma sonda basta.
_PROBE_FILTROS = "autorizada_em"


def reiniciar_cache() -> None:
    global _TEM_COLUNAS_PAPEIS, _TEM_COLUNAS_FILTROS
    _TEM_COLUNAS_PAPEIS = None
    _TEM_COLUNAS_FILTROS = None


def tem_colunas_papeis(client) -> bool:
    """True quando document_index já possui `papeis`/`aba` (migration 0030)."""

    global _TEM_COLUNAS_PAPEIS
    if _TEM_COLUNAS_PAPEIS is not None:
        return _TEM_COLUNAS_PAPEIS
    try:
        client.from_("document_index").select("aba").limit(1).execute()
        _TEM_COLUNAS_PAPEIS = True
    except Exception:
        _TEM_COLUNAS_PAPEIS = False
    return _TEM_COLUNAS_PAPEIS


def tem_colunas_filtros(client) -> bool:
    """True quando document_index já possui as colunas da migration 0031."""

    global _TEM_COLUNAS_FILTROS
    if _TEM_COLUNAS_FILTROS is not None:
        return _TEM_COLUNAS_FILTROS
    try:
        client.from_("document_index").select(_PROBE_FILTROS).limit(1).execute()
        _TEM_COLUNAS_FILTROS = True
    except Exception:
        _TEM_COLUNAS_FILTROS = False
    return _TEM_COLUNAS_FILTROS
