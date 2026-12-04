"""Motor de auditoria do SPED Fiscal.

A auditoria não corrige o XML nem a nota original. Ela apenas produz achados
com severidade, campo afetado e sugestão de correção. Achados bloqueantes
impedem a geração do arquivo; alertas exigem confirmação humana.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Iterable

from app.sped.constants import (
    CSOSN_VALIDOS,
    TOLERANCIA_ALIQUOTA,
    TOLERANCIA_VALOR,
)
from app.sped.parser import ParsedDocument, ParsedItem


@dataclass
class AuditDocument:
    source: str
    document_id: str
    parsed: ParsedDocument
    source_situacao: str = ""
    situacao: str = ""
    has_xml: bool = True
    parse_error: str = ""
    storage_path: str = ""


@dataclass
class Finding:
    code: str
    severity: str
    title: str
    description: str
    field: str = ""
    suggestion: str = ""
    document_id: str | None = None
    document_chave: str = ""
    item_n: int | None = None
    item_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "title": self.title,
            "description": self.description,
            "field": self.field,
            "suggestion": self.suggestion,
            "document_id": self.document_id,
            "document_chave": self.document_chave,
            "item_n": self.item_n,
            "item_id": self.item_id,
        }


def _period_dates(period: dict[str, Any]) -> tuple[date | None, date | None]:
    def _date(value: Any) -> date | None:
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

    return _date(period.get("dt_ini")), _date(period.get("dt_fin"))


def _doc_date(document: ParsedDocument) -> date | None:
    if document.dh_emi is None:
        return None
    return document.dh_emi.date()


def _is_outgoing(source: str, document: ParsedDocument) -> bool:
    if source == "nfe_recebida":
        return False
    if source in {"nfce", "nfe_emitida"}:
        return True
    # Fallback pelo tipo de operação da NF-e: 0 = entrada, 1 = saída.
    return document.tipo_nf != "0"


def _is_incoming(source: str, document: ParsedDocument) -> bool:
    return not _is_outgoing(source, document)


def _fmt(value: Decimal) -> str:
    return f"{value:.2f}".replace(".", ",")


def _finding(
    code: str,
    severity: str,
    title: str,
    description: str,
    document: AuditDocument | None = None,
    item: ParsedItem | None = None,
    field_name: str = "",
    suggestion: str = "",
) -> Finding:
    return Finding(
        code=code,
        severity=severity,
        title=title,
        description=description,
        field=field_name,
        suggestion=suggestion,
        document_id=document.document_id if document else None,
        document_chave=document.parsed.chave if document else "",
        item_n=item.n_item if item else None,
    )


def _audit_item(
    document: AuditDocument,
    item: ParsedItem,
    regime: str,
    outgoing: bool,
) -> list[Finding]:
    achados: list[Finding] = []
    doc = document
    cfop = item.cfop

    if not item.ncm:
        achados.append(
            _finding(
                "NCM_AUSENTE",
                "bloqueante",
                "NCM não informado",
                f"O item {item.n_item} ({item.x_prod or 'sem descrição'}) está sem NCM.",
                doc,
                item,
                "NCM",
                "Corrigir o cadastro do produto e reemitir/importar o XML correto.",
            )
        )
    elif len(item.ncm) != 8 or not item.ncm.isdigit():
        achados.append(
            _finding(
                "NCM_INVALIDO",
                "bloqueante",
                "NCM inválido",
                f"O NCM '{item.ncm}' do item {item.n_item} não tem 8 dígitos.",
                doc,
                item,
                "NCM",
                "Informar um NCM válido de 8 dígitos.",
            )
        )

    if not cfop:
        achados.append(
            _finding(
                "CFOP_AUSENTE",
                "bloqueante",
                "CFOP não informado",
                f"O item {item.n_item} está sem CFOP.",
                doc,
                item,
                "CFOP",
                "Informar o CFOP correto para a operação.",
            )
        )
    else:
        if outgoing and document.source == "nfce" and not cfop.startswith("5"):
            achados.append(
                _finding(
                    "CFOP_INCOMPATIVEL",
                    "bloqueante",
                    "CFOP incompatível com NFC-e",
                    f"O CFOP {cfop} não é de operação interna de saída (5xxx) para NFC-e.",
                    doc,
                    item,
                    "CFOP",
                    "Revisar o CFOP da operação de venda ao consumidor.",
                )
            )
        elif outgoing and document.source == "nfe_emitida" and not cfop.startswith(("5", "6", "7")):
            achados.append(
                _finding(
                    "CFOP_INCOMPATIVEL",
                    "bloqueante",
                    "CFOP incompatível com NF-e de saída",
                    f"O CFOP {cfop} não é de saída (5xxx, 6xxx ou 7xxx).",
                    doc,
                    item,
                    "CFOP",
                    "Revisar o CFOP da operação de saída.",
                )
            )
        elif not outgoing and not cfop.startswith(("1", "2", "3")):
            achados.append(
                _finding(
                    "CFOP_INCOMPATIVEL",
                    "bloqueante",
                    "CFOP incompatível com entrada",
                    f"O CFOP {cfop} não é de entrada (1xxx, 2xxx ou 3xxx).",
                    doc,
                    item,
                    "CFOP",
                    "Revisar o CFOP da operação de entrada.",
                )
            )

    if not item.cst and not item.csosn:
        achados.append(
            _finding(
                "CST_CSOSN_AUSENTE",
                "bloqueante",
                "CST/CSOSN não informado",
                f"O item {item.n_item} está sem CST e sem CSOSN.",
                doc,
                item,
                "CST/CSOSN",
                "Informar o CST (regime normal) ou CSOSN (Simples Nacional).",
            )
        )

    if outgoing and regime == "simples":
        if item.csosn and item.csosn not in CSOSN_VALIDOS:
            achados.append(
                _finding(
                    "CSOSN_INCOMPATIVEL",
                    "alerta",
                    "CSOSN não reconhecido",
                    f"O CSOSN {item.csosn} do item {item.n_item} não está na lista usual do Simples Nacional.",
                    doc,
                    item,
                    "CSOSN",
                    "Confirmar o CSOSN com o contador.",
                )
            )
        if not item.csosn and item.cst:
            achados.append(
                _finding(
                    "CSOSN_AUSENTE",
                    "alerta",
                    "CSOSN ausente em operação do Simples",
                    f"O item {item.n_item} tem CST {item.cst}, mas a empresa é Simples Nacional e a saída deve usar CSOSN.",
                    doc,
                    item,
                    "CSOSN",
                    "Confirmar o CSOSN aplicável à operação.",
                )
            )

    if item.v_bc_icms > 0 and item.v_icms > 0 and item.p_icms > 0 and item.csosn != "500":
        calculado = (item.v_icms / item.v_bc_icms) * Decimal("100")
        if abs(calculado - item.p_icms) > TOLERANCIA_ALIQUOTA:
            achados.append(
                _finding(
                    "ALIQUOTA_DIVERGENTE",
                    "alerta",
                    "Alíquota de ICMS divergente",
                    (
                        f"O item {item.n_item} informa alíquota {_fmt(item.p_icms)}%, "
                        f"mas o ICMS calculado sobre a base é {_fmt(calculado)}%."
                    ),
                    doc,
                    item,
                    "pICMS",
                    "Revisar base de cálculo, alíquota e valor do ICMS.",
                )
            )

    if item.v_un_com > 0 and item.q_com > 0:
        calculado = item.q_com * item.v_un_com
        if abs(calculado - item.v_prod) > TOLERANCIA_VALOR:
            achados.append(
                _finding(
                    "VALOR_ITEM_DIVERGENTE",
                    "alerta",
                    "Valor do item divergente",
                    (
                        f"O item {item.n_item} tem quantidade x valor unitário "
                        f"= {_fmt(calculado)}, mas o valor do produto é {_fmt(item.v_prod)}."
                    ),
                    doc,
                    item,
                    "vProd",
                    "Conferir desconto, acréscimo e valor unitário do item.",
                )
            )

    if item.u_com and item.u_trib and (
        item.u_com != item.u_trib or abs(item.q_com - item.q_trib) > Decimal("0.0001")
    ):
        achados.append(
            _finding(
                "UNIDADE_CONVERSAO",
                "informativo",
                "Conversão de unidade",
                (
                    f"O item {item.n_item} usa {item.u_com} na compra/venda e "
                    f"{item.u_trib} na tributação."
                ),
                doc,
                item,
                "uCom/uTrib",
                "Confirmar se a conversão está correta para o estoque e para o SPED.",
            )
        )

    if outgoing and regime == "simples" and item.v_icms > 0:
        achados.append(
            _finding(
                "ICMS_EM_OPERACAO_SIMPLES",
                "alerta",
                "ICMS destacado em operação do Simples Nacional",
                (
                    f"O item {item.n_item} tem ICMS de {_fmt(item.v_icms)}. "
                    "Empresa do Simples Nacional normalmente não destaca ICMS na saída."
                ),
                doc,
                item,
                "vICMS",
                "Confirmar com o contador se há ICMS destacado indevidamente.",
            )
        )

    return achados


def _audit_document(
    document: AuditDocument,
    regime: str,
    period_start: date | None,
    period_end: date | None,
) -> list[Finding]:
    achados: list[Finding] = []
    parsed = document.parsed
    outgoing = _is_outgoing(document.source, parsed)

    if not document.has_xml or document.parse_error:
        achados.append(
            _finding(
                "XML_AUSENTE",
                "bloqueante",
                "XML não disponível",
                document.parse_error or "O XML original não foi encontrado no Storage.",
                document,
                field_name="XML",
                suggestion="Capturar/importar o XML completo antes de gerar o SPED.",
            )
        )
        return achados

    if len(parsed.chave) != 44 or not parsed.chave.isdigit():
        achados.append(
            _finding(
                "CHAVE_INVALIDA",
                "bloqueante",
                "Chave de acesso inválida",
                f"A chave '{parsed.chave}' não tem 44 dígitos.",
                document,
                field_name="chave",
                suggestion="Conferir o XML e a chave de acesso do documento.",
            )
        )

    if parsed.modelo not in {"55", "65"}:
        achados.append(
            _finding(
                "MODELO_NAO_SUPORTADO",
                "alerta",
                "Modelo de documento não suportado",
                f"O modelo {parsed.modelo} não é NF-e (55) nem NFC-e (65).",
                document,
                field_name="mod",
                suggestion="Avaliar se o documento deve ser escriturado em outro bloco.",
            )
        )

    doc_date = _doc_date(parsed)
    if doc_date is None:
        achados.append(
            _finding(
                "DATA_EMISSAO_AUSENTE",
                "bloqueante",
                "Data de emissão ausente",
                "Não foi possível identificar a data de emissão no XML.",
                document,
                field_name="dhEmi",
                suggestion="Conferir o XML original.",
            )
        )
    elif period_start and period_end and not (period_start <= doc_date <= period_end):
        achados.append(
            _finding(
                "PERIODO_DIVERGENTE",
                "alerta",
                "Documento fora do período",
                (
                    f"O documento foi emitido em {doc_date:%d/%m/%Y}, "
                    f"fora do período {period_start:%d/%m/%Y} a {period_end:%d/%m/%Y}."
                ),
                document,
                field_name="dhEmi",
                suggestion="Confirmar se o documento pertence ao período selecionado.",
            )
        )

    if document.source_situacao == "autorizada" and parsed.cancelada:
        achados.append(
            _finding(
                "CANCELAMENTO_NORMALIZADO",
                "alerta",
                "Cancelamento identificado no evento",
                (
                    "A nota estava como autorizada na base local, mas há evento de "
                    "cancelamento. O SPED usará COD_SIT 02."
                ),
                document,
                field_name="situacao",
                suggestion="Confirmar o cancelamento e manter o evento arquivado.",
            )
        )
    elif document.source_situacao == "cancelada" and not any(
        evento.cancelamento for evento in parsed.eventos
    ):
        achados.append(
            _finding(
                "CANCELAMENTO_SEM_EVENTO",
                "alerta",
                "Nota cancelada sem evento local",
                "A nota está cancelada na base, mas não foi encontrado evento de cancelamento.",
                document,
                field_name="situacao",
                suggestion="Capturar o evento 110111 ou confirmar a situação na SEFAZ.",
            )
        )

    if parsed.cancelada:
        achados.append(
            _finding(
                "DOCUMENTO_CANCELADO",
                "informativo",
                "Documento cancelado",
                "O documento será escriturado apenas com o C100 e COD_SIT 02, sem itens.",
                document,
                field_name="COD_SIT",
            )
        )
        return achados

    if not parsed.itens:
        achados.append(
            _finding(
                "SEM_ITENS",
                "bloqueante",
                "Documento sem itens",
                "Não há itens no XML para escriturar no C170/C190.",
                document,
                field_name="det",
                suggestion="Capturar o XML completo (não apenas o resumo).",
            )
        )

    total_prod = parsed.total.get("vProd")
    if total_prod is not None and parsed.itens:
        soma = parsed.valor_produtos
        if abs(soma - total_prod) > TOLERANCIA_VALOR:
            achados.append(
                _finding(
                    "TOTAL_XML_DIVERGENTE",
                    "alerta",
                    "Total de produtos divergente",
                    (
                        f"A soma dos itens é {_fmt(soma)}, mas o total de produtos "
                        f"do XML é {_fmt(total_prod)}."
                    ),
                    document,
                    field_name="vProd",
                    suggestion="Conferir os itens e os totais do XML.",
                )
            )

    if parsed.valor > 0 and parsed.itens:
        frete = parsed.total.get("vFrete", Decimal("0"))
        seguro = parsed.total.get("vSeg", Decimal("0"))
        outras = parsed.total.get("vOutro", Decimal("0"))
        desconto = parsed.total.get("vDesc", Decimal("0"))
        calculado = parsed.valor_produtos + frete + seguro + outras - desconto
        if abs(calculado - parsed.valor) > TOLERANCIA_VALOR:
            achados.append(
                _finding(
                    "VALOR_NF_DIVERGENTE",
                    "alerta",
                    "Valor total da NF divergente",
                    (
                        f"O valor calculado é {_fmt(calculado)}, mas o vNF do XML é "
                        f"{_fmt(parsed.valor)}."
                    ),
                    document,
                    field_name="vNF",
                    suggestion="Conferir frete, seguro, outras despesas e descontos.",
                )
            )

    if _is_incoming(document.source, parsed):
        faltando = [
            nome
            for nome, valor in (
                ("CNPJ/CPF", parsed.emitente_cnpj or parsed.emitente_cpf),
                ("razão social", parsed.emitente_nome),
                ("UF", parsed.emitente_uf),
                ("IE", parsed.emitente_ie),
            )
            if not valor
        ]
        if faltando:
            achados.append(
                _finding(
                    "PARTICIPANTE_INCOMPLETO",
                    "alerta",
                    "Participante incompleto",
                    "O emitente da NF-e recebida está sem: " + ", ".join(faltando) + ".",
                    document,
                    field_name="emit",
                    suggestion="Completar o cadastro do participante ou corrigir o XML.",
                )
            )
    elif parsed.modelo == "55":
        faltando = [
            nome
            for nome, valor in (
                ("CNPJ/CPF", parsed.destinatario_cnpj or parsed.destinatario_cpf),
                ("razão social", parsed.destinatario_nome),
                ("UF", parsed.destinatario_uf),
            )
            if not valor
        ]
        if faltando:
            achados.append(
                _finding(
                    "PARTICIPANTE_INCOMPLETO",
                    "alerta",
                    "Destinatário incompleto",
                    "O destinatário da NF-e de saída está sem: " + ", ".join(faltando) + ".",
                    document,
                    field_name="dest",
                    suggestion="Completar o cadastro do destinatário.",
                )
            )

    for item in parsed.itens:
        achados.extend(_audit_item(document, item, regime, outgoing))

    return achados


def audit_documents(
    documents: Iterable[AuditDocument],
    period: dict[str, Any],
    profile: dict[str, Any],
    *,
    inventory_available: bool = False,
) -> list[Finding]:
    """Executa todas as regras e devolve os achados ordenados por severidade."""
    docs = list(documents)
    regime = str(profile.get("regime") or "simples")
    period_start, period_end = _period_dates(period)
    achados: list[Finding] = []

    if not docs:
        achados.append(
            Finding(
                code="SEM_DOCUMENTOS",
                severity="alerta",
                title="Nenhum documento no período",
                description="Não há XMLs normalizados para o período selecionado.",
                suggestion="Normalizar os XMLs capturados antes de gerar o arquivo.",
            )
        )

    vistos: dict[str, AuditDocument] = {}
    for document in docs:
        chave = document.parsed.chave
        if chave and chave in vistos:
            achados.append(
                _finding(
                    "DUPLICIDADE_CHAVE",
                    "bloqueante",
                    "Chave duplicada",
                    f"A chave {chave} aparece mais de uma vez no período.",
                    document,
                    field_name="chave",
                    suggestion="Remover a duplicidade antes de gerar o SPED.",
                )
            )
        elif chave:
            vistos[chave] = document
        achados.extend(_audit_document(document, regime, period_start, period_end))

    # Sequência de numeração das NFC-e por série. Lacunas são alerta, não bloqueio:
    # pode haver inutilização ou emissão em outra série.
    nfce = [
        doc
        for doc in docs
        if doc.source == "nfce" and doc.parsed.modelo == "65" and doc.parsed.numero.isdigit()
    ]
    por_serie: dict[str, list[AuditDocument]] = {}
    for doc in nfce:
        por_serie.setdefault(doc.parsed.serie or "1", []).append(doc)
    for serie, lista in por_serie.items():
        numeros = sorted(int(doc.parsed.numero) for doc in lista)
        for anterior, atual in zip(numeros, numeros[1:]):
            if atual > anterior + 1:
                achados.append(
                    Finding(
                        code="SEQUENCIA_NOTAS",
                        severity="alerta",
                        title="Lacuna na numeração das NFC-e",
                        description=(
                            f"A série {serie} salta de {anterior} para {atual}. "
                            "Pode existir nota não capturada ou inutilização."
                        ),
                        field="nNF",
                        suggestion="Conferir a sequência e capturar as notas faltantes.",
                    )
                )

    if not inventory_available:
        achados.append(
            Finding(
                code="ESTOQUE_AUSENTE",
                severity="alerta",
                title="Inventário não informado",
                description=(
                    "Não há dados de inventário/estoque disponíveis para o período. "
                    "O bloco H não será gerado nesta versão."
                ),
                field="H",
                suggestion="Informar o inventário ou confirmar com o contador que o bloco H não se aplica.",
            )
        )

    ordem = {"bloqueante": 0, "alerta": 1, "informativo": 2}
    achados.sort(key=lambda achado: (ordem.get(achado.severity, 9), achado.code, achado.document_chave, achado.item_n or 0))
    return achados


def resumo(achados: Iterable[Finding]) -> dict[str, int]:
    total = bloqueantes = alertas = informativos = 0
    for achado in achados:
        total += 1
        if achado.severity == "bloqueante":
            bloqueantes += 1
        elif achado.severity == "alerta":
            alertas += 1
        else:
            informativos += 1
    return {
        "total": total,
        "bloqueantes": bloqueantes,
        "alertas": alertas,
        "informativos": informativos,
    }
