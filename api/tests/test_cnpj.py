"""Normalização, validação e mascaramento de CNPJ (valores mascarados nos testes)."""

from app.services import cnpj as cnpj_service

# 30.***.***/0001-** (DV válido)
VALIDO = "30720420000103"
# 12.***.***/0001-** (DV inválido)
DV_INVALIDO = "12345678000199"


def test_normalizar_preserva_zeros_e_remove_mascara():
    assert cnpj_service.normalizar("12.345.678/0001-90") == "12345678000190"
    assert cnpj_service.normalizar(" 0007204200000194 ") == "0007204200000194"
    assert cnpj_service.normalizar(None) == ""


def test_valido_com_mascara_e_com_zeros_a_esquerda():
    assert cnpj_service.valido("30.720.420/0001-03")
    assert cnpj_service.valido(VALIDO)
    assert cnpj_service.valido("0007204200000194") is False  # DV não confere


def test_invalidos():
    assert not cnpj_service.valido("")
    assert not cnpj_service.valido("1234567800019")  # 13 dígitos
    assert not cnpj_service.valido("00000000000000")  # zerado
    assert not cnpj_service.valido(DV_INVALIDO)


def test_motivo_invalido_nao_expõe_valor():
    for valor in ("123", "00000000000000", DV_INVALIDO):
        motivo = cnpj_service.motivo_invalido(valor)
        assert valor not in motivo


def test_mascarar():
    assert cnpj_service.mascarar(VALIDO) == "30.***.***/0001-**"
    assert cnpj_service.mascarar("123") == "***"
