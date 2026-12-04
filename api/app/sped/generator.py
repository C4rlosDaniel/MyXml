"""Gerador do arquivo EFD ICMS/IPI (blocos 0, C, E e 9).

O gerador é modular: cada bloco é montado em uma função própria e o bloco 9 é
calculado a partir das linhas efetivamente geradas. Nenhuma regra fiscal é
inventada aqui; os campos seguem o Guia Prático EFD-ICMS/IPI 3.2.3 e o leiaute
020 (Ato COTEPE/ICMS 79/2025).
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Iterable

from app.sped.constants import (
    COD_PAIS_BRASIL,
    COD_SIT_CANCELADO,
    COD_SIT_REGULAR,
    LAYOUT_ATUAL,
    LAYOUTS_SUPORTADOS,
    TIPO_ITEM_MERCADORIA_REVENDA,
    UNIDADES,
)
from app.sped.parser import ParsedDocument, ParsedItem


class GeracaoInvalida(ValueError):
    """Faltam dados obrigatórios para gerar o arquivo."""


@dataclass
class CompanyInfo:
    cnpj: str
    nome: str
    fantasia: str = ""
    uf: str = ""
    ie: str = ""
    im: str = ""
    cod_mun: str = ""
    cep: str = ""
    endereco: str = ""
    numero: str = ""
    complemento: str = ""
    bairro: str = ""
    fone: str = ""
    email: str = ""
    perfil: str = "C"
    ind_ativ: str = "1"
    cod_fin: str = "0"
    layout: str = LAYOUT_ATUAL
    regime: str = "simples"


@dataclass
class EfdDocument:
    source: str
    parsed: ParsedDocument
    situacao: str = "autorizada"
    source_situacao: str = ""


@dataclass
class GeneratedFile:
    content: str
    filename: str
    sha256: str
    lines: int
    totals: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    record_counts: dict[str, int] = field(default_factory=dict)

    def to_bytes(self) -> bytes:
        return self.content.encode("iso-8859-1", errors="replace")


def _clean(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).replace("|", " ").replace("\r", " ").replace("\n", " ")
    return text.strip()


def _digits(value: Any) -> str:
    return re.sub(r"\D", "", str(value or ""))


def _money(value: Decimal | float | int | None) -> str:
    return f"{Decimal(str(value or 0)):.2f}"


def _qty(value: Decimal | float | int | None) -> str:
    return f"{Decimal(str(value or 0)):.5f}"


def _qty3(value: Decimal | float | int | None) -> str:
    return f"{Decimal(str(value or 0)):.3f}"


def _aliq(value: Decimal | float | int | None) -> str:
    return f"{Decimal(str(value or 0)):.2f}"


def _aliq4(value: Decimal | float | int | None) -> str:
    return f"{Decimal(str(value or 0)):.4f}"


def _date(value: Any) -> str:
    if isinstance(value, datetime):
        return value.strftime("%d%m%Y")
    if isinstance(value, date):
        return value.strftime("%d%m%Y")
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value[:10]).strftime("%d%m%Y")
        except ValueError:
            return ""
    return ""


def _period_dates(period: dict[str, Any]) -> tuple[date, date]:
    def parse(value: Any) -> date | None:
        if isinstance(value, date) and not isinstance(value, datetime):
            return value
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, str) and value:
            try:
                return date.fromisoformat(value[:10])
            except ValueError:
                return None
        return None

    ini = parse(period.get("dt_ini"))
    fim = parse(period.get("dt_fin"))
    if ini and fim:
        return ini, fim
    ano = int(period.get("ano") or 0)
    mes = int(period.get("mes") or 0)
    if ano and mes:
        ini = date(ano, mes, 1)
        fim = date(ano + (mes // 12), (mes % 12) + 1, 1)
        return ini, date.fromordinal(fim.toordinal() - 1)
    raise GeracaoInvalida("Período de apuração inválido.")


def _record(reg: str, *fields: Any) -> str:
    valores = [reg] + [_clean(valor) for valor in fields]
    return "|" + "|".join(valores) + "|"


def _is_incoming(document: EfdDocument) -> bool:
    if document.source == "nfe_recebida":
        return True
    if document.source in {"nfce", "nfe_emitida"}:
        return False
    return document.parsed.tipo_nf == "0"


def _is_canceled(document: EfdDocument) -> bool:
    return document.situacao == "cancelada" or document.parsed.cancelada


def _participant_code(party: dict[str, Any]) -> str:
    doc = _digits(party.get("cnpj") or party.get("cpf"))
    if doc:
        return f"P{doc}"[:60]
    nome = _clean(party.get("nome"))
    if nome:
        return "P" + hashlib.sha1(nome.encode("utf-8")).hexdigest()[:12]
    return ""


def _party_from_emit(document: ParsedDocument) -> dict[str, Any]:
    endereco = document.emitente_endereco or {}
    return {
        "nome": document.emitente_nome,
        "cnpj": document.emitente_cnpj,
        "cpf": document.emitente_cpf,
        "ie": document.emitente_ie,
        "codigo_municipio": document.emitente_c_mun or endereco.get("codigo_municipio", ""),
        "endereco": endereco.get("logradouro", ""),
        "numero": endereco.get("numero", ""),
        "complemento": endereco.get("complemento", ""),
        "bairro": endereco.get("bairro", ""),
    }


def _party_from_dest(document: ParsedDocument) -> dict[str, Any]:
    endereco = document.destinatario_endereco or {}
    return {
        "nome": document.destinatario_nome,
        "cnpj": document.destinatario_cnpj,
        "cpf": document.destinatario_cpf,
        "ie": document.destinatario_ie,
        "codigo_municipio": document.destinatario_c_mun or endereco.get("codigo_municipio", ""),
        "endereco": endereco.get("logradouro", ""),
        "numero": endereco.get("numero", ""),
        "complemento": endereco.get("complemento", ""),
        "bairro": endereco.get("bairro", ""),
    }


def _ind_pgto(document: ParsedDocument) -> str:
    if document.pagamentos:
        ind = str(document.pagamentos[0].get("ind_pag") or "")
        if ind in {"0", "1"}:
            return ind
        tipo = str(document.pagamentos[0].get("t_pag") or "")
        if tipo == "90":
            return "9"
    return "0"


def _ind_frt(document: ParsedDocument) -> str:
    modalidade = str(document.mod_frete or "9")
    return modalidade if modalidade in {"0", "1", "2", "3", "4", "9"} else "9"


def _serie(document: ParsedDocument) -> str:
    serie = _digits(document.serie)
    return (serie or "0").zfill(3)[-3:]


def _numero(document: ParsedDocument) -> str:
    numero = _digits(document.numero)
    return (numero or "0").zfill(9)[-9:]


def _cod_item(item: ParsedItem, usados: dict[str, str]) -> str:
    base = _digits(item.c_prod) or re.sub(r"[^A-Za-z0-9]", "", item.c_prod)
    if not base:
        base = hashlib.sha1(f"{item.n_item}-{item.x_prod}".encode("utf-8")).hexdigest()[:10]
    codigo = f"I{base}"[:60]
    existente = usados.get(codigo)
    if existente and existente != item.x_prod:
        sufixo = hashlib.sha1(f"{item.c_prod}-{item.x_prod}".encode("utf-8")).hexdigest()[:4]
        codigo = f"{codigo[:55]}{sufixo}"
    usados[codigo] = item.x_prod
    return codigo


def _build_0000(company: CompanyInfo, period: dict[str, Any], layout: str) -> list[str]:
    ini, fim = _period_dates(period)
    return [
        _record(
            "0000",
            layout,
            company.cod_fin or "0",
            _date(ini),
            _date(fim),
            company.nome,
            _digits(company.cnpj),
            "",
            company.uf,
            company.ie,
            _digits(company.cod_mun),
            company.im,
            "",
            company.perfil,
            company.ind_ativ,
        ),
        _record("0001", "0"),
    ]


def _build_0005(company: CompanyInfo) -> list[str]:
    cep = _digits(company.cep)
    return [
        _record(
            "0005",
            company.fantasia or company.nome,
            cep.zfill(8)[-8:] if cep else "00000000",
            company.endereco or "NAO INFORMADO",
            company.numero,
            company.complemento,
            company.bairro or "NAO INFORMADO",
            _digits(company.fone),
            "",
            company.email,
        )
    ]


def _build_0150(
    documents: list[EfdDocument],
    company: CompanyInfo,
) -> tuple[list[str], dict[str, str], list[str]]:
    participantes: dict[str, dict[str, Any]] = {}
    codigo_por_chave: dict[str, str] = {}
    warnings: list[str] = []

    for document in documents:
        if _is_canceled(document):
            continue
        parsed = document.parsed
        if parsed.modelo != "55":
            continue
        if _is_incoming(document):
            party = _party_from_emit(parsed)
        else:
            party = _party_from_dest(parsed)
        if not (party.get("cnpj") or party.get("cpf")):
            warnings.append(
                f"NF-e {parsed.chave} sem CNPJ/CPF de participante; o C100 ficará sem COD_PART."
            )
            continue
        code = _participant_code(party)
        if not code:
            continue
        participantes.setdefault(code, party)
        codigo_por_chave[parsed.chave] = code

    linhas: list[str] = []
    for code in sorted(participantes):
        party = participantes[code]
        linhas.append(
            _record(
                "0150",
                code,
                party.get("nome") or "NAO INFORMADO",
                COD_PAIS_BRASIL,
                _digits(party.get("cnpj")),
                _digits(party.get("cpf")),
                party.get("ie") or "",
                _digits(party.get("codigo_municipio")) or _digits(company.cod_mun),
                "",
                party.get("endereco") or "NAO INFORMADO",
                party.get("numero") or "",
                party.get("complemento") or "",
                party.get("bairro") or "NAO INFORMADO",
            )
        )
    return linhas, codigo_por_chave, warnings


def _build_0190(documents: list[EfdDocument]) -> list[str]:
    unidades: dict[str, str] = {}
    for document in documents:
        if _is_canceled(document):
            continue
        for item in document.parsed.itens:
            unidade = (item.u_com or item.u_trib or "UN").upper()[:6]
            unidades.setdefault(unidade, UNIDADES.get(unidade, unidade))
    return [_record("0190", unidade, descricao) for unidade, descricao in sorted(unidades.items())]


def _build_0200(
    documents: list[EfdDocument],
    codigos: dict[tuple[str, str], str],
) -> list[str]:
    itens: dict[str, ParsedItem] = {}
    for document in documents:
        if _is_canceled(document):
            continue
        for item in document.parsed.itens:
            codigo = codigos.get((document.parsed.chave, str(item.n_item)))
            if codigo:
                itens.setdefault(codigo, item)
    linhas: list[str] = []
    for codigo in sorted(itens):
        item = itens[codigo]
        barra = _clean(item.c_ean)
        if not barra.isdigit():
            barra = ""
        linhas.append(
            _record(
                "0200",
                codigo,
                item.x_prod or "ITEM SEM DESCRICAO",
                barra,
                "",
                (item.u_com or item.u_trib or "UN").upper()[:6],
                TIPO_ITEM_MERCADORIA_REVENDA,
                _digits(item.ncm),
                "",
                "",
                "",
                _aliq(item.p_icms),
                "",
            )
        )
    return linhas


def _c100_cancelado(
    document: EfdDocument,
    codigo_participante: str,
) -> str:
    parsed = document.parsed
    return _record(
        "C100",
        "0" if _is_incoming(document) else "1",
        "1" if _is_incoming(document) else "0",
        "" if parsed.modelo == "65" else codigo_participante,
        parsed.modelo,
        COD_SIT_CANCELADO,
        _serie(parsed),
        _numero(parsed),
        _digits(parsed.chave),
        "",
        "",
        "",
        "",
        "",
        "",
        "",
        "",
        "",
        "",
        "",
        "",
        "",
        "",
        "",
        "",
        "",
        "",
        "",
        "",
    )


def _c100_regular(
    document: EfdDocument,
    codigo_participante: str,
) -> str:
    parsed = document.parsed
    itens = parsed.itens
    # VL_MERC/VL_ITEM são valores brutos das mercadorias; o desconto vai em
    # VL_DESC (Guia Prático 3.2.3, C100 campo 16 e C170 campo 07).
    vl_merc = sum((item.v_prod for item in itens), Decimal("0"))
    vl_desc = sum((item.v_desc for item in itens), Decimal("0"))
    vl_bc = sum((item.v_bc_icms for item in itens), Decimal("0"))
    vl_icms = sum((item.v_icms for item in itens), Decimal("0"))
    vl_bc_st = sum((item.v_bc_st for item in itens), Decimal("0"))
    vl_icms_st = sum((item.v_icms_st for item in itens), Decimal("0"))
    vl_ipi = sum((item.v_ipi for item in itens), Decimal("0"))
    vl_pis = sum((item.v_pis for item in itens), Decimal("0"))
    vl_cofins = sum((item.v_cofins for item in itens), Decimal("0"))
    campos: list[Any] = [
        "0" if _is_incoming(document) else "1",  # IND_OPER
        "1" if _is_incoming(document) else "0",  # IND_EMIT
        "" if parsed.modelo == "65" else codigo_participante,  # COD_PART
        parsed.modelo,
        COD_SIT_REGULAR,
        _serie(parsed),
        _numero(parsed),
        _digits(parsed.chave),
        _date(parsed.dh_emi),
        _date(parsed.dh_emi),
        _money(parsed.valor),
        _ind_pgto(parsed),
        _money(vl_desc),
        "0.00",
        _money(vl_merc),
        _ind_frt(parsed),
        _money(parsed.total.get("vFrete")),
        _money(parsed.total.get("vSeg")),
        _money(parsed.total.get("vOutro")),
        _money(vl_bc),
        _money(vl_icms),
        _money(vl_bc_st),
        _money(vl_icms_st),
        _money(vl_ipi),
        _money(vl_pis),
        _money(vl_cofins),
        "0.00",
        "0.00",
    ]
    if parsed.modelo == "65":
        # Guia Prático 3.2.3, exceção 9: NFC-e não informa COD_PART,
        # VL_BC_ICMS_ST, VL_ICMS_ST, VL_IPI, VL_PIS, VL_COFINS,
        # VL_PIS_ST e VL_COFINS_ST.
        for indice in (2, 21, 22, 23, 24, 25, 26, 27):
            campos[indice] = ""
    return _record("C100", *campos)


def _cst_item(document: EfdDocument, item: ParsedItem, regime: str) -> str:
    if not _is_incoming(document) and regime == "simples":
        return item.csosn or item.cst
    return item.cst or item.csosn


def _c170_item(
    document: EfdDocument,
    item: ParsedItem,
    codigo_item: str,
    regime: str,
) -> str:
    cst = _cst_item(document, item, regime)
    ind_mov = "1" if item.ind_tot == "0" else "0"
    return _record(
        "C170",
        str(item.n_item),
        codigo_item,
        item.inf_adic or "",
        _qty(item.q_com),
        (item.u_com or item.u_trib or "UN").upper()[:6],
        _money(item.v_prod),
        _money(item.v_desc),
        ind_mov,
        cst,
        item.cfop,
        "",
        _money(item.v_bc_icms),
        _aliq(item.p_icms),
        _money(item.v_icms),
        _money(item.v_bc_st),
        _aliq(item.p_icms_st),
        _money(item.v_icms_st),
        "0",
        item.cst_ipi,
        "",
        _money(item.v_bc_ipi),
        _aliq4(item.p_ipi),
        _money(item.v_ipi),
        item.cst_pis,
        _money(item.v_bc_pis),
        _aliq4(item.p_pis),
        _qty3(item.q_bc_pis),
        _aliq4(item.v_aliq_pis),
        _money(item.v_pis),
        item.cst_cofins,
        _money(item.v_bc_cofins),
        _aliq4(item.p_cofins),
        _qty3(item.q_bc_cofins),
        _aliq4(item.v_aliq_cofins),
        _money(item.v_cofins),
        "",
        "0.00",
    )


def _c190_groups(
    document: EfdDocument,
    regime: str,
) -> list[str]:
    grupos: dict[tuple[str, str, str], dict[str, Decimal]] = {}
    for item in document.parsed.itens:
        cst = _cst_item(document, item, regime)
        chave = (cst, item.cfop, _aliq(item.p_icms))
        grupo = grupos.setdefault(
            chave,
            {
                "vl_opr": Decimal("0"),
                "vl_bc": Decimal("0"),
                "vl_icms": Decimal("0"),
                "vl_bc_st": Decimal("0"),
                "vl_icms_st": Decimal("0"),
                "vl_ipi": Decimal("0"),
            },
        )
        grupo["vl_opr"] += (
            item.v_prod
            - item.v_desc
            + item.v_frete
            + item.v_seg
            + item.v_outro
            + item.v_ipi
            + item.v_icms_st
        )
        grupo["vl_bc"] += item.v_bc_icms
        grupo["vl_icms"] += item.v_icms
        grupo["vl_bc_st"] += item.v_bc_st
        grupo["vl_icms_st"] += item.v_icms_st
        grupo["vl_ipi"] += item.v_ipi

    linhas: list[str] = []
    for (cst, cfop, aliq), valores in sorted(grupos.items()):
        linhas.append(
            _record(
                "C190",
                cst,
                cfop,
                aliq,
                _money(valores["vl_opr"]),
                _money(valores["vl_bc"]),
                _money(valores["vl_icms"]),
                _money(valores["vl_bc_st"]),
                _money(valores["vl_icms_st"]),
                "0.00",
                _money(valores["vl_ipi"]),
                "",
            )
        )
    return linhas


def _build_c(
    documents: list[EfdDocument],
    company: CompanyInfo,
    codigo_participante: dict[str, str],
    codigos_item: dict[tuple[str, str], str],
) -> list[str]:
    linhas: list[str] = [_record("C001", "0" if documents else "1")]
    for document in sorted(documents, key=lambda doc: (doc.parsed.dh_emi or datetime.min, doc.parsed.chave)):
        if _is_canceled(document):
            linhas.append(_c100_cancelado(document, codigo_participante.get(document.parsed.chave, "")))
            continue
        linhas.append(_c100_regular(document, codigo_participante.get(document.parsed.chave, "")))
        if company.perfil in {"A", "B"}:
            # NFC-e: somente C100 e C190 (Guia Prático, exceção 9).
            # NF-e de emissão própria: C170 só quando exigido por ajuste estadual;
            # nesta versão geramos apenas C190. NF-e recebida exige C170.
            if document.source == "nfe_recebida":
                for item in document.parsed.itens:
                    codigo = codigos_item.get((document.parsed.chave, str(item.n_item)), "")
                    if not codigo:
                        continue
                    linhas.append(_c170_item(document, item, codigo, company.regime))
            linhas.extend(_c190_groups(document, company.regime))
    linhas.append(_record("C990", str(len(linhas) + 1)))
    return linhas


def _e110_values(
    documents: list[EfdDocument],
    company: CompanyInfo,
) -> dict[str, Decimal]:
    if company.perfil == "C":
        return {
            "debitos": Decimal("0"),
            "creditos": Decimal("0"),
            "sld_apurado": Decimal("0"),
            "sld_credor": Decimal("0"),
            "icms_recolher": Decimal("0"),
        }
    debitos = Decimal("0")
    creditos = Decimal("0")
    for document in documents:
        if _is_canceled(document):
            continue
        total = sum((item.v_icms for item in document.parsed.itens), Decimal("0"))
        if _is_incoming(document):
            creditos += total
        else:
            debitos += total
    saldo = debitos - creditos
    if saldo >= 0:
        sld_apurado = saldo
        sld_credor = Decimal("0")
    else:
        sld_apurado = Decimal("0")
        sld_credor = abs(saldo)
    return {
        "debitos": debitos,
        "creditos": creditos,
        "sld_apurado": sld_apurado,
        "sld_credor": sld_credor,
        "icms_recolher": sld_apurado,
    }


def _build_e(
    documents: list[EfdDocument],
    company: CompanyInfo,
    period: dict[str, Any],
) -> list[str]:
    ini, fim = _period_dates(period)
    valores = _e110_values(documents, company)
    linhas = [
        _record("E001", "0"),
        _record("E100", _date(ini), _date(fim)),
        _record(
            "E110",
            _money(valores["debitos"]),
            "0.00",
            "0.00",
            "0.00",
            _money(valores["creditos"]),
            "0.00",
            "0.00",
            "0.00",
            "0.00",
            _money(valores["sld_apurado"]),
            "0.00",
            _money(valores["icms_recolher"]),
            _money(valores["sld_credor"]),
            "0.00",
        ),
    ]
    linhas.append(_record("E990", str(len(linhas) + 1)))
    return linhas


def _count_records(lines: Iterable[str]) -> dict[str, int]:
    contagem: dict[str, int] = {}
    for linha in lines:
        partes = linha.split("|")
        if len(partes) > 1 and partes[1]:
            contagem[partes[1]] = contagem.get(partes[1], 0) + 1
    return contagem


def _build_9(linhas_blocos: list[str]) -> list[str]:
    contagem = _count_records(linhas_blocos)
    # Tipos que só existem no bloco 9 também precisam de 9900.
    tipos = set(contagem) | {"9001", "9900", "9990", "9999"}
    qtd_9900 = len(tipos)
    bloco9 = [_record("9001", "0")]
    for reg in sorted(tipos):
        qtd = qtd_9900 if reg == "9900" else contagem.get(reg, 1)
        bloco9.append(_record("9900", reg, str(qtd)))
    qtd_lin_9 = len(bloco9) + 1
    bloco9.append(_record("9990", str(qtd_lin_9)))
    return bloco9


def generate_efd(
    company: CompanyInfo,
    period: dict[str, Any],
    documents: Iterable[EfdDocument],
    *,
    layout: str | None = None,
    version: int = 1,
) -> GeneratedFile:
    """Gera o conteúdo completo do arquivo e os totais usados na conferência."""
    layout_escolhido = layout or company.layout or LAYOUT_ATUAL
    if layout_escolhido not in LAYOUTS_SUPORTADOS:
        raise GeracaoInvalida(
            f"Leiaute {layout_escolhido} não suportado. Use um destes: {sorted(LAYOUTS_SUPORTADOS)}."
        )
    if len(_digits(company.cnpj)) != 14:
        raise GeracaoInvalida("CNPJ da empresa deve ter 14 dígitos para gerar o SPED.")
    if len(_digits(company.cod_mun)) != 7:
        raise GeracaoInvalida("Código IBGE do município deve ter 7 dígitos.")
    if not company.uf or len(company.uf) != 2:
        raise GeracaoInvalida("UF da empresa é obrigatória.")
    if not company.ie:
        raise GeracaoInvalida("Inscrição Estadual da empresa é obrigatória.")

    docs = sorted(
        list(documents),
        key=lambda doc: (doc.parsed.dh_emi or datetime.min, doc.parsed.chave),
    )
    warnings: list[str] = []

    bloco0 = _build_0000(company, period, layout_escolhido)
    bloco0.extend(_build_0005(company))
    participantes, codigo_participante, avisos_participantes = _build_0150(docs, company)
    warnings.extend(avisos_participantes)
    bloco0.extend(participantes)
    if company.perfil in {"A", "B"}:
        bloco0.extend(_build_0190(docs))

    codigos_item: dict[tuple[str, str], str] = {}
    usados: dict[str, str] = {}
    for document in docs:
        if _is_canceled(document):
            continue
        for item in document.parsed.itens:
            codigo = _cod_item(item, usados)
            codigos_item[(document.parsed.chave, str(item.n_item))] = codigo
    if company.perfil in {"A", "B"}:
        bloco0.extend(_build_0200(docs, codigos_item))
    bloco0.append(_record("0990", str(len(bloco0) + 1)))

    bloco_c = _build_c(docs, company, codigo_participante, codigos_item)
    bloco_e = _build_e(docs, company, period)

    linhas_sem_9 = bloco0 + bloco_c + bloco_e
    bloco9 = _build_9(linhas_sem_9)
    linhas = linhas_sem_9 + bloco9
    qtd_lin = len(linhas) + 1
    linhas.append(_record("9999", str(qtd_lin)))
    content = "\r\n".join(linhas) + "\r\n"

    if company.perfil == "C":
        warnings.append(
            "Perfil C: C170/C190 não foram gerados (perfil simplificado). "
            "A apuração do E110 foi zerada; valide com o contador."
        )
    if any(_is_canceled(doc) for doc in docs):
        warnings.append(
            "Há documentos cancelados. Eles foram escriturados somente com C100 e COD_SIT 02."
        )
    warnings.append(
        "Arquivo gerado em modo rascunho. A validação final e a transmissão são manuais no PVA oficial."
    )

    ini, fim = _period_dates(period)
    cnpj = _digits(company.cnpj)
    filename = f"EFD_ICMS_IPI_{cnpj}_{ini:%Y%m}_v{version:03d}.txt"
    encoded = content.encode("iso-8859-1", errors="replace")
    valores = _e110_values(docs, company)
    return GeneratedFile(
        content=content,
        filename=filename,
        sha256=hashlib.sha256(encoded).hexdigest(),
        lines=len(linhas),
        totals={
            "debitos": _money(valores["debitos"]),
            "creditos": _money(valores["creditos"]),
            "saldo_apurado": _money(valores["sld_apurado"]),
            "saldo_credor": _money(valores["sld_credor"]),
            "icms_recolher": _money(valores["icms_recolher"]),
            "documentos": str(len(docs)),
            "cancelados": str(sum(1 for doc in docs if _is_canceled(doc))),
        },
        warnings=warnings,
        record_counts=_count_records(linhas),
    )
