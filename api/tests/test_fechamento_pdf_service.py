from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from app.services import fechamento_pdf_service as pdf_svc

TZ = ZoneInfo("America/Sao_Paulo")


def _item(
    *,
    empresa: str = "Empresa A",
    cnpj: str = "11111111000111",
    tipo: str = "nfe",
    categoria: str = "emitidas",
    chave: str = "CHAVE1",
    valor: object = 100.0,
    xml_disponivel: bool = True,
    storage_path: str | None = "xml/chave1.xml",
    emitida_em: str = "2026-03-10T12:00:00-03:00",
    **extra,
) -> dict:
    row = {
        "document_key": chave,
        "numero": "1",
        "serie": "1",
        "emitida_em": emitida_em,
        "valor": valor,
        "situacao": "autorizada",
        "emitente_nome": empresa,
        "emitente_cnpj": cnpj,
        "destinatario_nome": "Cliente",
        "destinatario_cnpj": "22222222000122",
        "xml_disponivel": xml_disponivel,
        "storage_path": storage_path,
    }
    row.update(extra)
    return {
        "tipo": tipo,
        "categoria": categoria,
        "empresa": empresa,
        "cnpj_empresa": cnpj,
        "arquivo": "XML disponível" if xml_disponivel and storage_path else "Somente metadados (retenção)",
        "pdf": "Incluído" if xml_disponivel and storage_path else "Indisponível (sem XML)",
        "row": row,
    }


def test_agrupar_itens_calcula_totais_e_separa_grupos():
    itens = [
        _item(chave="K1", valor=10.5),
        _item(chave="K2", valor="20.25", xml_disponivel=False, storage_path=None),
        _item(chave="K3", valor=5, categoria="recebidas"),
        _item(chave="K4", valor=7, empresa="Empresa B", cnpj="33333333000133"),
    ]
    grupos = pdf_svc.agrupar_itens(itens)

    assert len(grupos) == 3
    emitidas = grupos[0]
    assert emitidas["empresa"] == "Empresa A"
    assert emitidas["tipo"] == "nfe"
    assert emitidas["categoria"] == "emitidas"
    assert emitidas["total"] == 2
    assert emitidas["com_arquivos"] == 1
    assert emitidas["somente_metadados"] == 1
    assert emitidas["valor_total"] == 30.75
    assert len(emitidas["itens"]) == 2
    assert grupos[1]["categoria"] == "recebidas"
    assert grupos[2]["empresa"] == "Empresa B"


def test_resumir_itens_remove_lista_detalhada():
    grupos = pdf_svc.resumir_itens([_item(), _item(chave="K2")])
    assert len(grupos) == 1
    assert "itens" not in grupos[0]
    assert grupos[0]["total"] == 2


def test_montar_relatorio_pdf_vazio_e_valido():
    pdf = pdf_svc.montar_relatorio_pdf(
        ano=2026,
        mes=3,
        itens=[],
        gerado_em=datetime(2026, 4, 1, 9, 30, tzinfo=TZ),
    )
    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 1000


def test_montar_relatorio_pdf_com_itens_textos_longos_e_fora_retencao():
    itens = [
        _item(
            chave="CHAVE-COMPRIDA-" + "X" * 120,
            empresa="Empresa com nome muito longo para validar quebra de linha " * 3,
            emitida_em="2024-01-10T12:00:00-03:00",
        ),
        _item(chave="K2", valor=None, xml_disponivel=False, storage_path=None, emitida_em="2024-01-11T12:00:00-03:00"),
    ]
    pdf = pdf_svc.montar_relatorio_pdf(
        ano=2024,
        mes=1,
        itens=itens,
        fora_retencao=True,
        limite_detalhe=1,
        gerado_em=datetime(2026, 4, 1, 9, 30, tzinfo=TZ),
    )
    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 1000


def test_formatadores_pdf():
    assert pdf_svc._fmt_moeda(1234.5) == "1.234,50"
    assert pdf_svc._fmt_moeda(None) == "0,00"
    assert pdf_svc._fmt_data("2026-03-10T12:00:00-03:00") == "10/03/2026"
    assert pdf_svc._fmt_data("2026-03-10T12:00:00-03:00", com_hora=True) == "10/03/2026 12:00"
    assert "\ufffd" not in pdf_svc._txt("ação")
