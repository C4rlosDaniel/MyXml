"""Normalização compartilhada da identidade de um documento fiscal."""

from __future__ import annotations

import re

from fastapi import HTTPException

TIPOS_VALIDOS = {"nfce", "nfe_recebida", "nfe_emitida", "nfse"}


def normalizar_tipo(valor: object) -> str:
    tipo = str(valor or "").strip().lower()
    if tipo not in TIPOS_VALIDOS:
        raise HTTPException(status_code=422, detail="Tipo de documento inválido.")
    return tipo


def normalizar_chave(valor: object) -> str:
    bruto = str(valor or "").strip()
    if not bruto:
        raise HTTPException(status_code=422, detail="Chave do documento não informada.")
    somente_digitos = re.sub(r"\D", "", bruto)
    if len(somente_digitos) == 44:
        return somente_digitos
    chave = re.sub(r"\s+", "", bruto)
    if len(chave) > 120:
        raise HTTPException(status_code=422, detail="Identificador do documento inválido.")
    return chave
