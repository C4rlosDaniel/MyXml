"""Módulo SPED Fiscal (EFD ICMS/IPI).

Código isolado do restante da API para não alterar as regras fiscais já
existentes em ``core``. O módulo apenas lê XMLs já capturados, normaliza,
audita e gera o arquivo para validação/transmissão manual no PVA oficial.
"""

from __future__ import annotations

__all__ = ["constants", "parser", "audit", "generator", "service", "router"]
