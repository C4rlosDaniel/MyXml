import datetime

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from core.certificado import CertificadoInvalido, carregar


def _pfx_teste(*, cnpj="12345678000199", issuer_cn="Autoridade Teste") -> bytes:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, f"EMPRESA TESTE:{cnpj}"),
    ])
    issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, issuer_cn)])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=30))
        .sign(key, hashes.SHA256())
    )
    return serialization.pkcs12.serialize_key_and_certificates(
        b"teste", key, cert, None, serialization.BestAvailableEncryption(b"senha")
    )


def test_carregar_rejeita_certificado_fora_icp_brasil():
    pfx = _pfx_teste()
    with pytest.raises(CertificadoInvalido) as e:
        carregar(pfx, "senha")
    assert "ICP-Brasil" in str(e.value)


def test_carregar_aceita_quando_validacao_icp_desativada():
    pfx = _pfx_teste()
    dados = carregar(pfx, "senha", validar_cadeia_icp=False)
    assert dados.cnpj == "12345678000199"
