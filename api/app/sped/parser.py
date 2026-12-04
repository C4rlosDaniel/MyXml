"""Leitura dos XMLs de NF-e/NFC-e para o SPED Fiscal.

O parser não altera o XML original. Ele apenas extrai os campos usados na
escrituração, na auditoria e na geração do arquivo. O XML permanece no Storage
com o hash registrado em ``sped_documents``.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from lxml import etree

from app.sped.constants import UF_POR_CODIGO


class XmlInvalido(ValueError):
    """O conteúdo não é um XML de NF-e/NFC-e reconhecível."""


def _localname(element: etree._Element) -> str:
    return etree.QName(element).localname


def _first(element: etree._Element | None, name: str) -> etree._Element | None:
    if element is None:
        return None
    found = element.xpath(f".//*[local-name()='{name}']")
    return found[0] if found else None


def _children(element: etree._Element | None, name: str) -> list[etree._Element]:
    if element is None:
        return []
    return element.xpath(f"./*[local-name()='{name}']")


def _text(element: etree._Element | None, name: str, default: str = "") -> str:
    found = _first(element, name)
    if found is None or found.text is None:
        return default
    return found.text.strip()


def _child_text(element: etree._Element | None, name: str, default: str = "") -> str:
    if element is None:
        return default
    found = _children(element, name)
    if not found or found[0].text is None:
        return default
    return found[0].text.strip()


def _dec(value: Any, default: Decimal = Decimal("0")) -> Decimal:
    if value is None:
        return default
    text = str(value).strip().replace(" ", "")
    if not text:
        return default
    if "," in text and "." not in text:
        text = text.replace(",", ".")
    try:
        return Decimal(text)
    except (InvalidOperation, ValueError):
        return default


def _datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _digits(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")


def _situacao_from_cstat(c_stat: str) -> str:
    if c_stat in {"100", "150"}:
        return "autorizada"
    if c_stat in {"101", "135", "151", "155"}:
        return "cancelada"
    if c_stat in {"110", "301", "302"}:
        return "denegada"
    return "desconhecida"


def _endereco(node: etree._Element | None) -> dict[str, str]:
    if node is None:
        return {}
    return {
        "logradouro": _child_text(node, "xLgr"),
        "numero": _child_text(node, "nro"),
        "complemento": _child_text(node, "xCpl"),
        "bairro": _child_text(node, "xBairro"),
        "codigo_municipio": _child_text(node, "cMun"),
        "municipio": _child_text(node, "xMun"),
        "uf": _child_text(node, "UF"),
        "cep": _digits(_child_text(node, "CEP")),
        "telefone": _digits(_child_text(node, "fone")),
        "email": _child_text(node, "email"),
    }


@dataclass
class ParsedItem:
    n_item: int
    c_prod: str = ""
    x_prod: str = ""
    ncm: str = ""
    cfop: str = ""
    u_com: str = ""
    q_com: Decimal = Decimal("0")
    v_un_com: Decimal = Decimal("0")
    v_prod: Decimal = Decimal("0")
    v_desc: Decimal = Decimal("0")
    v_frete: Decimal = Decimal("0")
    v_seg: Decimal = Decimal("0")
    v_outro: Decimal = Decimal("0")
    ind_tot: str = ""
    c_ean: str = ""
    c_ean_trib: str = ""
    u_trib: str = ""
    q_trib: Decimal = Decimal("0")
    cst: str = ""
    csosn: str = ""
    orig: str = ""
    v_bc_icms: Decimal = Decimal("0")
    p_icms: Decimal = Decimal("0")
    v_icms: Decimal = Decimal("0")
    v_bc_st: Decimal = Decimal("0")
    p_icms_st: Decimal = Decimal("0")
    v_icms_st: Decimal = Decimal("0")
    v_bc_ipi: Decimal = Decimal("0")
    p_ipi: Decimal = Decimal("0")
    v_ipi: Decimal = Decimal("0")
    cst_ipi: str = ""
    v_bc_pis: Decimal = Decimal("0")
    p_pis: Decimal = Decimal("0")
    q_bc_pis: Decimal = Decimal("0")
    v_aliq_pis: Decimal = Decimal("0")
    v_pis: Decimal = Decimal("0")
    cst_pis: str = ""
    v_bc_cofins: Decimal = Decimal("0")
    p_cofins: Decimal = Decimal("0")
    q_bc_cofins: Decimal = Decimal("0")
    v_aliq_cofins: Decimal = Decimal("0")
    v_cofins: Decimal = Decimal("0")
    cst_cofins: str = ""
    v_tot_trib: Decimal = Decimal("0")
    inf_adic: str = ""
    raw: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "n_item": self.n_item,
            "c_prod": self.c_prod,
            "x_prod": self.x_prod,
            "ncm": self.ncm,
            "cfop": self.cfop,
            "u_com": self.u_com,
            "q_com": float(self.q_com),
            "v_un_com": float(self.v_un_com),
            "v_prod": float(self.v_prod),
            "v_desc": float(self.v_desc),
            "v_frete": float(self.v_frete),
            "v_seg": float(self.v_seg),
            "v_outro": float(self.v_outro),
            "ind_tot": self.ind_tot,
            "c_ean": self.c_ean,
            "c_ean_trib": self.c_ean_trib,
            "u_trib": self.u_trib,
            "q_trib": float(self.q_trib),
            "cst": self.cst,
            "csosn": self.csosn,
            "orig": self.orig,
            "v_bc_icms": float(self.v_bc_icms),
            "p_icms": float(self.p_icms),
            "v_icms": float(self.v_icms),
            "v_bc_st": float(self.v_bc_st),
            "p_icms_st": float(self.p_icms_st),
            "v_icms_st": float(self.v_icms_st),
            "v_bc_ipi": float(self.v_bc_ipi),
            "p_ipi": float(self.p_ipi),
            "v_ipi": float(self.v_ipi),
            "cst_ipi": self.cst_ipi,
            "v_bc_pis": float(self.v_bc_pis),
            "p_pis": float(self.p_pis),
            "q_bc_pis": float(self.q_bc_pis),
            "v_aliq_pis": float(self.v_aliq_pis),
            "v_pis": float(self.v_pis),
            "cst_pis": self.cst_pis,
            "v_bc_cofins": float(self.v_bc_cofins),
            "p_cofins": float(self.p_cofins),
            "q_bc_cofins": float(self.q_bc_cofins),
            "v_aliq_cofins": float(self.v_aliq_cofins),
            "v_cofins": float(self.v_cofins),
            "cst_cofins": self.cst_cofins,
            "v_tot_trib": float(self.v_tot_trib),
            "inf_adic": self.inf_adic,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ParsedItem":
        return cls(
            n_item=int(data.get("n_item") or 0),
            c_prod=str(data.get("c_prod") or ""),
            x_prod=str(data.get("x_prod") or ""),
            ncm=str(data.get("ncm") or ""),
            cfop=str(data.get("cfop") or ""),
            u_com=str(data.get("u_com") or ""),
            q_com=_dec(data.get("q_com")),
            v_un_com=_dec(data.get("v_un_com")),
            v_prod=_dec(data.get("v_prod")),
            v_desc=_dec(data.get("v_desc")),
            v_frete=_dec(data.get("v_frete")),
            v_seg=_dec(data.get("v_seg")),
            v_outro=_dec(data.get("v_outro")),
            ind_tot=str(data.get("ind_tot") or ""),
            c_ean=str(data.get("c_ean") or ""),
            c_ean_trib=str(data.get("c_ean_trib") or ""),
            u_trib=str(data.get("u_trib") or ""),
            q_trib=_dec(data.get("q_trib")),
            cst=str(data.get("cst") or ""),
            csosn=str(data.get("csosn") or ""),
            orig=str(data.get("orig") or ""),
            v_bc_icms=_dec(data.get("v_bc_icms")),
            p_icms=_dec(data.get("p_icms")),
            v_icms=_dec(data.get("v_icms")),
            v_bc_st=_dec(data.get("v_bc_st")),
            p_icms_st=_dec(data.get("p_icms_st")),
            v_icms_st=_dec(data.get("v_icms_st")),
            v_bc_ipi=_dec(data.get("v_bc_ipi")),
            p_ipi=_dec(data.get("p_ipi")),
            v_ipi=_dec(data.get("v_ipi")),
            cst_ipi=str(data.get("cst_ipi") or ""),
            v_bc_pis=_dec(data.get("v_bc_pis")),
            p_pis=_dec(data.get("p_pis")),
            q_bc_pis=_dec(data.get("q_bc_pis")),
            v_aliq_pis=_dec(data.get("v_aliq_pis")),
            v_pis=_dec(data.get("v_pis")),
            cst_pis=str(data.get("cst_pis") or ""),
            v_bc_cofins=_dec(data.get("v_bc_cofins")),
            p_cofins=_dec(data.get("p_cofins")),
            q_bc_cofins=_dec(data.get("q_bc_cofins")),
            v_aliq_cofins=_dec(data.get("v_aliq_cofins")),
            v_cofins=_dec(data.get("v_cofins")),
            cst_cofins=str(data.get("cst_cofins") or ""),
            v_tot_trib=_dec(data.get("v_tot_trib")),
            inf_adic=str(data.get("inf_adic") or ""),
        )


@dataclass
class ParsedEvent:
    chave: str = ""
    tp_evento: str = ""
    n_seq: int = 1
    dh_evento: datetime | None = None
    c_stat: str = ""
    x_motivo: str = ""
    justificativa: str = ""
    n_prot: str = ""
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def cancelamento(self) -> bool:
        return self.tp_evento == "110111"

    def to_dict(self) -> dict[str, Any]:
        return {
            "chave": self.chave,
            "tp_evento": self.tp_evento,
            "n_seq": self.n_seq,
            "dh_evento": self.dh_evento.isoformat() if self.dh_evento else None,
            "c_stat": self.c_stat,
            "x_motivo": self.x_motivo,
            "justificativa": self.justificativa,
            "n_prot": self.n_prot,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ParsedEvent":
        return cls(
            chave=str(data.get("chave") or ""),
            tp_evento=str(data.get("tp_evento") or ""),
            n_seq=int(data.get("n_seq") or 1),
            dh_evento=_datetime(data.get("dh_evento")),
            c_stat=str(data.get("c_stat") or ""),
            x_motivo=str(data.get("x_motivo") or ""),
            justificativa=str(data.get("justificativa") or ""),
            n_prot=str(data.get("n_prot") or ""),
        )


@dataclass
class ParsedDocument:
    chave: str = ""
    modelo: str = ""
    serie: str = ""
    numero: str = ""
    dh_emi: datetime | None = None
    situacao: str = "desconhecida"
    valor: Decimal = Decimal("0")
    nat_op: str = ""
    tipo_nf: str = ""
    finalidade: str = ""
    consumidor_final: str = ""
    presenca: str = ""
    c_uf: str = ""
    emitente_cnpj: str = ""
    emitente_cpf: str = ""
    emitente_nome: str = ""
    emitente_fantasia: str = ""
    emitente_ie: str = ""
    emitente_crt: str = ""
    emitente_uf: str = ""
    emitente_c_mun: str = ""
    emitente_endereco: dict[str, str] = field(default_factory=dict)
    destinatario_cnpj: str = ""
    destinatario_cpf: str = ""
    destinatario_nome: str = ""
    destinatario_ie: str = ""
    destinatario_uf: str = ""
    destinatario_c_mun: str = ""
    destinatario_endereco: dict[str, str] = field(default_factory=dict)
    total: dict[str, Decimal] = field(default_factory=dict)
    pagamentos: list[dict[str, Any]] = field(default_factory=list)
    mod_frete: str = ""
    inf_cpl: str = ""
    protocolo: dict[str, str] = field(default_factory=dict)
    itens: list[ParsedItem] = field(default_factory=list)
    eventos: list[ParsedEvent] = field(default_factory=list)
    xml_hash: str = ""

    @property
    def valor_produtos(self) -> Decimal:
        return sum((item.v_prod for item in self.itens), Decimal("0"))

    @property
    def cancelada(self) -> bool:
        return self.situacao == "cancelada" or any(e.cancelamento for e in self.eventos)

    def to_dict(self) -> dict[str, Any]:
        return {
            "chave": self.chave,
            "modelo": self.modelo,
            "serie": self.serie,
            "numero": self.numero,
            "dh_emi": self.dh_emi.isoformat() if self.dh_emi else None,
            "situacao": self.situacao,
            "valor": float(self.valor),
            "nat_op": self.nat_op,
            "tipo_nf": self.tipo_nf,
            "finalidade": self.finalidade,
            "consumidor_final": self.consumidor_final,
            "presenca": self.presenca,
            "c_uf": self.c_uf,
            "emitente_cnpj": self.emitente_cnpj,
            "emitente_cpf": self.emitente_cpf,
            "emitente_nome": self.emitente_nome,
            "emitente_fantasia": self.emitente_fantasia,
            "emitente_ie": self.emitente_ie,
            "emitente_crt": self.emitente_crt,
            "emitente_uf": self.emitente_uf,
            "emitente_c_mun": self.emitente_c_mun,
            "emitente_endereco": dict(self.emitente_endereco),
            "destinatario_cnpj": self.destinatario_cnpj,
            "destinatario_cpf": self.destinatario_cpf,
            "destinatario_nome": self.destinatario_nome,
            "destinatario_ie": self.destinatario_ie,
            "destinatario_uf": self.destinatario_uf,
            "destinatario_c_mun": self.destinatario_c_mun,
            "destinatario_endereco": dict(self.destinatario_endereco),
            "total": {key: float(value) for key, value in self.total.items()},
            "pagamentos": list(self.pagamentos),
            "mod_frete": self.mod_frete,
            "inf_cpl": self.inf_cpl,
            "protocolo": dict(self.protocolo),
            "itens": [item.to_dict() for item in self.itens],
            "eventos": [event.to_dict() for event in self.eventos],
            "xml_hash": self.xml_hash,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ParsedDocument":
        total = {str(k): _dec(v) for k, v in (data.get("total") or {}).items()}
        return cls(
            chave=str(data.get("chave") or ""),
            modelo=str(data.get("modelo") or ""),
            serie=str(data.get("serie") or ""),
            numero=str(data.get("numero") or ""),
            dh_emi=_datetime(data.get("dh_emi")),
            situacao=str(data.get("situacao") or "desconhecida"),
            valor=_dec(data.get("valor")),
            nat_op=str(data.get("nat_op") or ""),
            tipo_nf=str(data.get("tipo_nf") or ""),
            finalidade=str(data.get("finalidade") or ""),
            consumidor_final=str(data.get("consumidor_final") or ""),
            presenca=str(data.get("presenca") or ""),
            c_uf=str(data.get("c_uf") or ""),
            emitente_cnpj=str(data.get("emitente_cnpj") or ""),
            emitente_cpf=str(data.get("emitente_cpf") or ""),
            emitente_nome=str(data.get("emitente_nome") or ""),
            emitente_fantasia=str(data.get("emitente_fantasia") or ""),
            emitente_ie=str(data.get("emitente_ie") or ""),
            emitente_crt=str(data.get("emitente_crt") or ""),
            emitente_uf=str(data.get("emitente_uf") or ""),
            emitente_c_mun=str(data.get("emitente_c_mun") or ""),
            emitente_endereco=dict(data.get("emitente_endereco") or {}),
            destinatario_cnpj=str(data.get("destinatario_cnpj") or ""),
            destinatario_cpf=str(data.get("destinatario_cpf") or ""),
            destinatario_nome=str(data.get("destinatario_nome") or ""),
            destinatario_ie=str(data.get("destinatario_ie") or ""),
            destinatario_uf=str(data.get("destinatario_uf") or ""),
            destinatario_c_mun=str(data.get("destinatario_c_mun") or ""),
            destinatario_endereco=dict(data.get("destinatario_endereco") or {}),
            total=total,
            pagamentos=list(data.get("pagamentos") or []),
            mod_frete=str(data.get("mod_frete") or ""),
            inf_cpl=str(data.get("inf_cpl") or ""),
            protocolo=dict(data.get("protocolo") or {}),
            itens=[ParsedItem.from_dict(item) for item in (data.get("itens") or [])],
            eventos=[ParsedEvent.from_dict(event) for event in (data.get("eventos") or [])],
            xml_hash=str(data.get("xml_hash") or ""),
        )


def _parse_icms(det: etree._Element) -> dict[str, Any]:
    icms = _first(det, "ICMS")
    if icms is None:
        return {}
    # ``for child in icms`` também percorre comentários; só elementos têm tag str.
    grupos = [
        child
        for child in icms
        if isinstance(child.tag, str) and _localname(child) != "ICMS"
    ]
    grupo = grupos[0] if grupos else None
    if grupo is None:
        return {}
    return {
        "cst": _child_text(grupo, "CST"),
        "csosn": _child_text(grupo, "CSOSN"),
        "orig": _child_text(grupo, "orig"),
        "v_bc_icms": _dec(_child_text(grupo, "vBC")),
        "p_icms": _dec(_child_text(grupo, "pICMS")),
        "v_icms": _dec(_child_text(grupo, "vICMS")),
        "v_bc_st": _dec(_child_text(grupo, "vBCST")),
        "p_icms_st": _dec(_child_text(grupo, "pICMSST")),
        "v_icms_st": _dec(_child_text(grupo, "vICMSST")),
    }


def _parse_ipi(det: etree._Element) -> dict[str, Any]:
    ipi = _first(det, "IPI")
    if ipi is None:
        return {}
    trib = _first(ipi, "IPITrib")
    if trib is None:
        return {"cst_ipi": _child_text(ipi, "CST")}
    return {
        "cst_ipi": _child_text(trib, "CST"),
        "v_bc_ipi": _dec(_child_text(trib, "vBC")),
        "p_ipi": _dec(_child_text(trib, "pIPI")),
        "v_ipi": _dec(_child_text(trib, "vIPI")),
    }


def _parse_pis_cofins(det: etree._Element) -> dict[str, Any]:
    pis = _first(det, "PIS")
    cofins = _first(det, "COFINS")
    return {
        "v_bc_pis": _dec(_text(pis, "vBC")),
        "p_pis": _dec(_text(pis, "pPIS")),
        "q_bc_pis": _dec(_text(pis, "qBCProd")),
        "v_aliq_pis": _dec(_text(pis, "vAliqProd")),
        "v_pis": _dec(_text(pis, "vPIS")),
        "cst_pis": _text(pis, "CST"),
        "v_bc_cofins": _dec(_text(cofins, "vBC")),
        "p_cofins": _dec(_text(cofins, "pCOFINS")),
        "q_bc_cofins": _dec(_text(cofins, "qBCProd")),
        "v_aliq_cofins": _dec(_text(cofins, "vAliqProd")),
        "v_cofins": _dec(_text(cofins, "vCOFINS")),
        "cst_cofins": _text(cofins, "CST"),
    }


def parse_xml(xml_bytes: bytes) -> ParsedDocument:
    """Lê um ``nfeProc``/``NFe`` e devolve os dados normalizados."""
    if not xml_bytes:
        raise XmlInvalido("XML vazio.")
    try:
        root = etree.fromstring(xml_bytes)
    except etree.XMLSyntaxError as exc:
        raise XmlInvalido(f"XML inválido: {exc}") from exc

    inf = _first(root, "infNFe")
    if inf is None:
        raise XmlInvalido("O XML não contém o nó infNFe.")

    ide = _first(inf, "ide")
    emit = _first(inf, "emit")
    dest = _first(inf, "dest")
    total_node = _first(inf, "total")
    icms_tot = _first(total_node, "ICMSTot")
    prot = _first(root, "infProt")

    chave = (inf.get("Id") or "").removeprefix("NFe")
    chave = _digits(chave or _text(prot, "chNFe") or _text(root, "chNFe"))
    modelo = _child_text(ide, "mod") or (chave[20:22] if len(chave) == 44 else "")
    serie = _child_text(ide, "serie") or (str(int(chave[22:25])) if len(chave) == 44 else "")
    numero = _child_text(ide, "nNF") or (str(int(chave[25:34])) if len(chave) == 44 else "")
    dh_emi = _datetime(_child_text(ide, "dhEmi") or _child_text(ide, "dEmi"))
    c_stat = _text(prot, "cStat")
    situacao = _situacao_from_cstat(c_stat) if c_stat else "autorizada"

    emit_end = _endereco(_first(emit, "enderEmit"))
    dest_end = _endereco(_first(dest, "enderDest"))
    c_uf = _child_text(ide, "cUF")
    emitente_uf = emit_end.get("uf") or UF_POR_CODIGO.get(c_uf, "")
    destinatario_uf = dest_end.get("uf") or UF_POR_CODIGO.get(c_uf, "")

    total: dict[str, Decimal] = {}
    if icms_tot is not None:
        for child in icms_tot:
            if not isinstance(child.tag, str):
                continue
            total[_localname(child)] = _dec(child.text)

    itens: list[ParsedItem] = []
    for det in _children(inf, "det"):
        prod = _first(det, "prod")
        if prod is None:
            continue
        icms = _parse_icms(det)
        ipi = _parse_ipi(det)
        pis_cofins = _parse_pis_cofins(det)
        itens.append(
            ParsedItem(
                n_item=int(det.get("nItem") or len(itens) + 1),
                c_prod=_child_text(prod, "cProd"),
                x_prod=_child_text(prod, "xProd"),
                ncm=_digits(_child_text(prod, "NCM")),
                cfop=_digits(_child_text(prod, "CFOP")),
                u_com=_child_text(prod, "uCom").upper(),
                q_com=_dec(_child_text(prod, "qCom")),
                v_un_com=_dec(_child_text(prod, "vUnCom")),
                v_prod=_dec(_child_text(prod, "vProd")),
                v_desc=_dec(_child_text(prod, "vDesc")),
                v_frete=_dec(_child_text(prod, "vFrete")),
                v_seg=_dec(_child_text(prod, "vSeg")),
                v_outro=_dec(_child_text(prod, "vOutro")),
                ind_tot=_child_text(prod, "indTot"),
                c_ean=_child_text(prod, "cEAN"),
                c_ean_trib=_child_text(prod, "cEANTrib"),
                u_trib=_child_text(prod, "uTrib").upper(),
                q_trib=_dec(_child_text(prod, "qTrib")),
                cst=str(icms.get("cst") or ""),
                csosn=str(icms.get("csosn") or ""),
                orig=str(icms.get("orig") or ""),
                v_bc_icms=icms.get("v_bc_icms", Decimal("0")),
                p_icms=icms.get("p_icms", Decimal("0")),
                v_icms=icms.get("v_icms", Decimal("0")),
                v_bc_st=icms.get("v_bc_st", Decimal("0")),
                p_icms_st=icms.get("p_icms_st", Decimal("0")),
                v_icms_st=icms.get("v_icms_st", Decimal("0")),
                v_bc_ipi=ipi.get("v_bc_ipi", Decimal("0")),
                p_ipi=ipi.get("p_ipi", Decimal("0")),
                v_ipi=ipi.get("v_ipi", Decimal("0")),
                cst_ipi=str(ipi.get("cst_ipi") or ""),
                v_bc_pis=pis_cofins.get("v_bc_pis", Decimal("0")),
                p_pis=pis_cofins.get("p_pis", Decimal("0")),
                q_bc_pis=pis_cofins.get("q_bc_pis", Decimal("0")),
                v_aliq_pis=pis_cofins.get("v_aliq_pis", Decimal("0")),
                v_pis=pis_cofins.get("v_pis", Decimal("0")),
                cst_pis=str(pis_cofins.get("cst_pis") or ""),
                v_bc_cofins=pis_cofins.get("v_bc_cofins", Decimal("0")),
                p_cofins=pis_cofins.get("p_cofins", Decimal("0")),
                q_bc_cofins=pis_cofins.get("q_bc_cofins", Decimal("0")),
                v_aliq_cofins=pis_cofins.get("v_aliq_cofins", Decimal("0")),
                v_cofins=pis_cofins.get("v_cofins", Decimal("0")),
                cst_cofins=str(pis_cofins.get("cst_cofins") or ""),
                v_tot_trib=_dec(_text(det, "vTotTrib")),
                inf_adic=_child_text(det, "infAdProd"),
            )
        )

    pagamentos: list[dict[str, Any]] = []
    for det_pag in _children(_first(inf, "pag"), "detPag"):
        pagamentos.append({
            "ind_pag": _child_text(det_pag, "indPag"),
            "t_pag": _child_text(det_pag, "tPag"),
            "v_pag": float(_dec(_child_text(det_pag, "vPag"))),
        })

    protocolo = {
        "c_stat": c_stat,
        "x_motivo": _text(prot, "xMotivo"),
        "n_prot": _text(prot, "nProt"),
        "dh_recbto": _text(prot, "dhRecbto"),
    }

    return ParsedDocument(
        chave=chave,
        modelo=modelo,
        serie=serie,
        numero=numero,
        dh_emi=dh_emi,
        situacao=situacao,
        valor=_dec(total.get("vNF")),
        nat_op=_child_text(ide, "natOp"),
        tipo_nf=_child_text(ide, "tpNF"),
        finalidade=_child_text(ide, "finNFe"),
        consumidor_final=_child_text(ide, "indFinal"),
        presenca=_child_text(ide, "indPres"),
        c_uf=c_uf,
        emitente_cnpj=_digits(_child_text(emit, "CNPJ")),
        emitente_cpf=_digits(_child_text(emit, "CPF")),
        emitente_nome=_child_text(emit, "xNome"),
        emitente_fantasia=_child_text(emit, "xFant"),
        emitente_ie=_child_text(emit, "IE"),
        emitente_crt=_child_text(emit, "CRT"),
        emitente_uf=emitente_uf,
        emitente_c_mun=emit_end.get("codigo_municipio", ""),
        emitente_endereco=emit_end,
        destinatario_cnpj=_digits(_child_text(dest, "CNPJ")),
        destinatario_cpf=_digits(_child_text(dest, "CPF")),
        destinatario_nome=_child_text(dest, "xNome"),
        destinatario_ie=_child_text(dest, "IE"),
        destinatario_uf=destinatario_uf,
        destinatario_c_mun=dest_end.get("codigo_municipio", ""),
        destinatario_endereco=dest_end,
        total=total,
        pagamentos=pagamentos,
        mod_frete=_child_text(_first(inf, "transp"), "modFrete"),
        inf_cpl=_child_text(_first(inf, "infAdic"), "infCpl"),
        protocolo=protocolo,
        itens=itens,
        xml_hash=hashlib.sha256(xml_bytes).hexdigest(),
    )


def parse_event_xml(xml_bytes: bytes) -> ParsedEvent | None:
    """Lê um ``procEventoNFe``/``evento`` e devolve o evento normalizado."""
    if not xml_bytes:
        return None
    try:
        root = etree.fromstring(xml_bytes)
    except etree.XMLSyntaxError:
        return None
    inf = _first(root, "infEvento")
    if inf is None:
        return None
    ret = _first(root, "retEvento")
    ret_inf = _first(ret, "infEvento")
    det = _first(inf, "detEvento")
    return ParsedEvent(
        chave=_digits(_child_text(inf, "chNFe")),
        tp_evento=_digits(_child_text(inf, "tpEvento")),
        n_seq=int(_digits(_child_text(inf, "nSeqEvento")) or 1),
        dh_evento=_datetime(_child_text(inf, "dhEvento")),
        c_stat=_child_text(ret_inf, "cStat") or _child_text(inf, "cStat"),
        x_motivo=_child_text(ret_inf, "xMotivo") or _child_text(inf, "xMotivo"),
        justificativa=_child_text(det, "xJust"),
        n_prot=_child_text(det, "nProt") or _child_text(ret_inf, "nProt"),
    )


def extract_events_from_text(text: str | None) -> list[ParsedEvent]:
    """Extrai eventos de um texto que pode conter vários XMLs concatenados."""
    if not isinstance(text, str) or not text.strip():
        return []
    candidatos: list[bytes] = []
    bruto = text.encode("utf-8")
    # Só aceita o texto inteiro se ele for realmente um evento. Um XML de NF-e
    # (sem evento) precisa cair na extração por regex abaixo.
    if parse_event_xml(bruto) is not None:
        candidatos.append(bruto)

    if not candidatos:
        for pattern in (
            r"<(?:\w+:)?procEventoNFe\b.*?</(?:\w+:)?procEventoNFe>",
            r"<(?:\w+:)?evento\b.*?</(?:\w+:)?evento>",
        ):
            for match in re.findall(pattern, text, flags=re.IGNORECASE | re.DOTALL):
                candidatos.append(match.encode("utf-8"))

    eventos: list[ParsedEvent] = []
    vistos: set[tuple[str, str, int]] = set()
    for candidato in candidatos:
        evento = parse_event_xml(candidato)
        if evento is None:
            continue
        chave_evento = (evento.chave, evento.tp_evento, evento.n_seq)
        if chave_evento in vistos:
            continue
        vistos.add(chave_evento)
        eventos.append(evento)
    return eventos


def eventos_unicos(eventos: list[ParsedEvent]) -> list[ParsedEvent]:
    vistos: set[tuple[str, str, int]] = set()
    resultado: list[ParsedEvent] = []
    for evento in eventos:
        chave = (evento.chave, evento.tp_evento, evento.n_seq)
        if chave in vistos:
            continue
        vistos.add(chave)
        resultado.append(evento)
    return resultado


def evento_cancelamento(eventos: list[ParsedEvent]) -> ParsedEvent | None:
    cancelamentos = [evento for evento in eventos if evento.cancelamento]
    if not cancelamentos:
        return None
    return max(
        cancelamentos,
        key=lambda evento: evento.dh_evento or datetime.min,
    )
