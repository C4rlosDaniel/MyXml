"""Constantes e tabelas pequenas usadas pelo SPED Fiscal.

As regras de leiaute ficam em ``generator.py``. Aqui ficam apenas valores
estáveis de domínio (versão, fontes, severidades e códigos de situação).
"""

from __future__ import annotations

from decimal import Decimal

# Leiaute vigente para períodos de 01/01/2026 a 31/12/2026.
# Fonte: Ato COTEPE/ICMS 79/2025 e Guia Prático EFD-ICMS/IPI 3.2.3.
LAYOUT_ATUAL = "020"
LAYOUTS_SUPORTADOS = {"020"}
LAYOUT_2025 = "019"

FONTES = {
    "nfce": "NFC-e (modelo 65)",
    "nfe_recebida": "NF-e recebida (modelo 55)",
    "nfe_emitida": "NF-e emitida (modelo 55)",
    "cte": "CT-e (modelo 57)",
}

FONTES_COM_ITEM = {"nfce", "nfe_recebida", "nfe_emitida"}

SEVERIDADES = ("bloqueante", "alerta", "informativo")
SEVERIDADE_LABEL = {
    "bloqueante": "Bloqueante",
    "alerta": "Alerta",
    "informativo": "Informativo",
}

SITUACOES_DOCUMENTO = ("autorizada", "cancelada", "denegada", "desconhecida")

STATUS_PERIODO = (
    "aberto",
    "normalizado",
    "auditado",
    "gerado",
    "validado",
    "transmitido",
)

STATUS_ARQUIVO = ("gerado", "validado", "transmitido", "rejeitado")

COD_SIT_REGULAR = "00"
COD_SIT_CANCELADO = "02"

COD_PAIS_BRASIL = "1058"
TIPO_ITEM_MERCADORIA_REVENDA = "00"

# Tabela 4.1.1 (documentos escriturados no bloco C).
COD_MOD = {
    "55": "55",
    "65": "65",
}

# UF a partir do código IBGE usado na chave/ide/cUF.
UF_POR_CODIGO = {
    "11": "RO",
    "12": "AC",
    "13": "AM",
    "14": "RR",
    "15": "PA",
    "16": "AP",
    "17": "TO",
    "21": "MA",
    "22": "PI",
    "23": "CE",
    "24": "RN",
    "25": "PB",
    "26": "PE",
    "27": "AL",
    "28": "SE",
    "29": "BA",
    "31": "MG",
    "32": "ES",
    "33": "RJ",
    "35": "SP",
    "41": "PR",
    "42": "SC",
    "43": "RS",
    "50": "MS",
    "51": "MT",
    "52": "GO",
    "53": "DF",
}

# Descrições usuais; o arquivo aceita qualquer unidade cadastrada no 0190.
UNIDADES = {
    "UN": "UNIDADE",
    "KG": "QUILOGRAMA",
    "G": "GRAMA",
    "L": "LITRO",
    "ML": "MILILITRO",
    "CX": "CAIXA",
    "PC": "PECA",
    "M": "METRO",
    "M2": "METRO QUADRADO",
    "M3": "METRO CUBICO",
}

TOLERANCIA_VALOR = Decimal("0.05")
TOLERANCIA_ALIQUOTA = Decimal("0.05")

CSOSN_VALIDOS = {
    "101",
    "102",
    "103",
    "201",
    "202",
    "203",
    "300",
    "400",
    "500",
    "900",
}

# Perfil sugerido por regime. O perfil efetivo é definido pelo Fisco estadual;
# o campo fica configurável por empresa e deve ser validado pelo contador.
PERFIL_POR_REGIME = {
    "simples": "C",
    "normal": "A",
}
