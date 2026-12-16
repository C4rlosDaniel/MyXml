"""Cliente do NFeDistribuicaoDFe (Ambiente Nacional) — somente consulta.

Baixa DF-e de interesse do CNPJ por NSU (``distNSU``). O Ambiente Nacional
entrega primeiro um *resumo* (``resNFe``) da NF-e recebida; o XML completo é
obtido aqui com ``consChNFe`` (consulta por chave), sem enviar manifestação do
destinatário nem qualquer outro evento à SEFAZ.

A autenticação é mTLS com o mesmo certificado A1 do cofre usado pela NFC-e.
A confiança TLS é a configurada em ``app.services.sefaz_ssl``.

Contrato: NT 2014.002 / leiaute distDFeInt 1.01.
  cStat 137 = nenhum documento localizado (fim de fila);
  cStat 589 = NSU informado acima do máximo (equivalente a fim de fila);
  cStat 138 = documento(s) localizado(s), até 50 por resposta.
"""

from __future__ import annotations

import base64
import gzip
import re
from dataclasses import dataclass, field

import requests_pkcs12
from lxml import etree

from app.config import settings
from app.services import certificate_vault

NS_NFE = "http://www.portalfiscal.inf.br/nfe"
NS_WSDL = "http://www.portalfiscal.inf.br/nfe/wsdl/NFeDistribuicaoDFe"
VERSAO = "1.01"

_URLS = {
    "homologacao": (
        "https://hom.nfe.fazenda.gov.br/NFeDistribuicaoDFe/NFeDistribuicaoDFe.asmx"
    ),
    "producao": (
        "https://www1.nfe.fazenda.gov.br/NFeDistribuicaoDFe/NFeDistribuicaoDFe.asmx"
    ),
}

# Não há documento a partir do NSU pedido. Não é falha e não avança o NSU.
SEM_DOCUMENTOS = {"137", "589"}
# Erros que não melhoram com nova tentativa imediata (inclui uso indevido 656).
PERMANENTES = {
    "215",
    "217",
    "236",
    "238",
    "239",
    "252",
    "280",
    "281",
    "589",
    "632",
    "640",
    "641",
    "653",
    "654",
    "656",
}


def base_url() -> str:
    return _URLS.get(settings.nfe_env, _URLS["homologacao"])


def ambiente() -> int:
    return 1 if settings.nfe_env == "producao" else 2


class DistribuicaoError(RuntimeError):
    """Falha de comunicação ou rejeição da SEFAZ."""

    def __init__(self, mensagem: str, cstat: str = "") -> None:
        super().__init__(mensagem)
        self.cstat = cstat


@dataclass
class DocZip:
    nsu: int
    schema: str
    xml: bytes

    @property
    def eh_resumo(self) -> bool:
        return self.schema.lower().startswith("resnfe")

    @property
    def eh_nfe(self) -> bool:
        nome = self.schema.lower()
        return nome.startswith("procnfe") or nome.startswith("nfe")

    @property
    def eh_evento(self) -> bool:
        return "evento" in self.schema.lower()


@dataclass
class RespostaDistDFe:
    cstat: str
    xmotivo: str
    ultimo_nsu: int
    max_nsu: int
    documentos: list[DocZip] = field(default_factory=list)

    @property
    def vazia(self) -> bool:
        return not self.documentos


@dataclass
class DocumentoNfe:
    chave: str
    numero: str
    serie: str
    emitida_em: str | None
    valor: float
    emitente_cnpj: str
    destinatario_cnpj: str
    situacao: str
    emitente_nome: str = ""
    destinatario_nome: str = ""
    cfops: list[str] = field(default_factory=list)
    finalidade: str = ""
    documento_nivel: str = "completo"
    status_sefaz: str = ""
    motivo_sefaz: str = ""
    protocolo_sefaz: str = ""
    contingencia_tipo: str = ""


def _texto(elemento: etree._Element, tag: str) -> str:
    achados = elemento.xpath(f".//*[local-name()='{tag}']")
    if not achados or achados[0].text is None:
        return ""
    return achados[0].text.strip()


def _subarvore(elemento: etree._Element, nomes: set[str]) -> etree._Element | None:
    for no in elemento.iter():
        if isinstance(no.tag, str) and etree.QName(no).localname.lower() in nomes:
            return no
    return None


def _campo(elemento: etree._Element | None, nomes: set[str]) -> str:
    if elemento is None:
        return ""
    for no in elemento.iter():
        if not isinstance(no.tag, str):
            continue
        if etree.QName(no).localname.lower() in nomes:
            valor = "".join(no.itertext()).strip()
            if valor:
                return valor
    return ""


def _cnpj(elemento: etree._Element | None) -> str:
    return re.sub(r"\D", "", _campo(elemento, {"cnpj", "cpf"}))


def _valor(texto: str) -> float:
    try:
        return float(texto.replace(",", "."))
    except ValueError:
        return 0.0


def _descompactar(conteudo: str) -> bytes:
    """docZip é base64 de XML, normalmente gzip."""
    limpo = re.sub(r"\s+", "", conteudo or "")
    if not limpo:
        return b""
    try:
        bruto = base64.b64decode(limpo)
    except (ValueError, TypeError) as exc:
        raise DistribuicaoError("A SEFAZ devolveu um docZip inválido.") from exc
    if bruto[:2] == b"\x1f\x8b":
        try:
            bruto = gzip.decompress(bruto)
        except OSError as exc:
            raise DistribuicaoError("Não foi possível descompactar o docZip.") from exc
    return bruto


def extrair_chave(xml: bytes) -> str:
    """Chave de 44 dígitos do resumo da NF-e."""
    try:
        raiz = etree.fromstring(xml)
    except etree.XMLSyntaxError:
        raiz = None
    if raiz is not None:
        candidatos = [
            valor
            for nome in ("chnfe", "id")
            for valor in (
                _campo(raiz, {nome}),
                *[str(no.get("Id") or "") for no in raiz.iter() if isinstance(no.tag, str)],
            )
        ]
        for candidato in candidatos:
            digitos = re.sub(r"\D", "", candidato)
            if len(digitos) == 44:
                return digitos
    encontrada = re.search(rb"\b\d{44}\b", xml or b"")
    return encontrada.group(0).decode("ascii") if encontrada else ""


def _extrair_cfops(inf) -> list[str]:
    if inf is None:
        return []
    cfops: list[str] = []
    for no in inf.iter():
        if not isinstance(no.tag, str):
            continue
        if etree.QName(no).localname.lower() == "cfop":
            valor = "".join(no.itertext()).strip()
            if valor and valor not in cfops:
                cfops.append(valor)
    return cfops


def _mapear_finalidade(tp_nf: str, fin_nfe: str) -> str:
    fin = (fin_nfe or "").strip()
    if fin == "1":
        return "nfe_normal"
    if fin == "2":
        return "nfe_complementar"
    if fin == "3":
        return "nfe_ajuste"
    if fin == "4":
        return "devolucao"
    tp = (tp_nf or "").strip()
    if tp == "0":
        return "entrada"
    if tp == "1":
        return "saida"
    return ""


def interpretar_documento(xml: bytes) -> DocumentoNfe:
    """Campos usados na listagem/indexacao, tolerantes a versoes do schema."""
    try:
        raiz = etree.fromstring(xml)
    except etree.XMLSyntaxError as exc:
        raise DistribuicaoError("A SEFAZ devolveu um XML de NF-e invalido.") from exc

    nome_raiz = etree.QName(raiz).localname.lower() if isinstance(raiz.tag, str) else ""
    eh_resumo = nome_raiz == "resnfe" or (
        _subarvore(raiz, {"resnfe"}) is not None and _subarvore(raiz, {"infnfe"}) is None
    )

    inf = _subarvore(raiz, {"infnfe"})
    if inf is None:
        inf = raiz
    ide = _subarvore(inf, {"ide"})
    total = _subarvore(inf, {"total"})
    prot = _subarvore(raiz, {"protnfe", "infprot"})
    emit = _subarvore(inf, {"emit"})
    if emit is None:
        emit = _subarvore(raiz, {"emit"})
    dest = _subarvore(inf, {"dest"})
    if dest is None:
        dest = _subarvore(raiz, {"dest"})

    chave = extrair_chave(xml)
    if not chave:
        chave = _campo(prot, {"chnfe"})

    cstat = _campo(prot, {"cstat"}) or _campo(raiz, {"cstatsitnfe", "cstat"})
    motivo = _campo(prot, {"xmotivo"}) or _campo(raiz, {"xmotivo"})
    protocolo = _campo(prot, {"nprot", "nprotocolo"}) or _campo(raiz, {"nprot", "nprotocolo"})
    if eh_resumo:
        c_sit = _campo(raiz, {"csitnfe"})
        cstat = {"1": "100", "2": "110", "3": "101"}.get(c_sit, cstat)
    if cstat in {"101", "102", "135", "151", "155"} or b"cancelamento" in xml.lower():
        situacao = "cancelada"
    elif cstat in {"110", "301", "302", "303"}:
        situacao = "denegada"
    else:
        situacao = "autorizada"
    status_sefaz = f"{cstat} - " if cstat else ""
    status_sefaz += {
        "100": "Autorizada",
        "101": "Cancelada",
        "102": "Cancelamento homologado",
        "110": "Denegada",
        "135": "Evento registrado",
        "137": "Nenhum documento localizado",
    }.get(cstat, "Resposta recebida" if cstat else "")
    tp_emis = _campo(ide, {"tpemis"}) or _campo(raiz, {"tpemis"})
    contingencia = {
        "2": "FS - Formulário de Segurança",
        "3": "SCAN",
        "4": "DPEC",
        "5": "FS-DA - Formulário de Segurança",
        "6": "SVC-AN",
        "7": "SVC-RS",
        "9": "Offline",
    }.get(tp_emis, "")

    emit_nome = _campo(emit, {"xnome"}) or _campo(raiz, {"xnome"})
    dest_nome = _campo(dest, {"xnome"})
    finalidade = _mapear_finalidade(_campo(ide, {"tpnf"}), _campo(ide, {"finnfe"}))
    cfops = _extrair_cfops(inf if _subarvore(raiz, {"infnfe"}) is not None else None)

    return DocumentoNfe(
        chave=chave,
        numero=_campo(ide, {"nnf"}) or _campo(raiz, {"nnf"}),
        serie=_campo(ide, {"serie"}) or _campo(raiz, {"serie"}),
        emitida_em=_campo(ide, {"dhemi", "demi"}) or _campo(raiz, {"dhemi", "demi"}) or None,
        valor=_valor(_campo(total, {"vnf"}) or _campo(inf, {"vnf"}) or _campo(raiz, {"vnf"})),
        emitente_cnpj=_cnpj(emit) or _cnpj(raiz),
        destinatario_cnpj=_cnpj(dest) or re.sub(r"\D", "", _campo(raiz, {"cnpjdest", "cnpjdestinatario"})),
        situacao=situacao,
        emitente_nome=emit_nome,
        destinatario_nome=dest_nome,
        cfops=cfops,
        finalidade=finalidade,
        documento_nivel="resumo" if eh_resumo else "completo",
        status_sefaz=status_sefaz,
        motivo_sefaz=motivo,
        protocolo_sefaz=protocolo,
        contingencia_tipo=contingencia,
    )

class DistribuicaoClient:
    """Sessão autenticada com o A1 de uma empresa no Ambiente Nacional."""

    def __init__(self, company_id: str, cnpj: str, cuf_autor: str | None = None) -> None:
        self.pfx, self.senha = certificate_vault.load(company_id)
        self.cnpj = re.sub(r"\D", "", cnpj or "")
        if len(self.cnpj) != 14:
            raise DistribuicaoError("CNPJ da empresa inválido para a Distribuição DFe.")
        self.cuf = re.sub(r"\D", "", str(cuf_autor or settings.nfe_cuf_autor or "35"))
        if len(self.cuf) != 2:
            raise DistribuicaoError("cUFAutor inválido (use o código da UF, ex.: 35).")
        self.url = base_url()

    def _envelope(self, corpo: str) -> str:
        return (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<soap12:Envelope xmlns:soap12="http://www.w3.org/2003/05/soap-envelope">'
            "<soap12:Body>"
            f'<nfeDistDFeInteresse xmlns="{NS_WSDL}">'
            f"<nfeDadosMsg>{corpo}</nfeDadosMsg>"
            "</nfeDistDFeInteresse>"
            "</soap12:Body>"
            "</soap12:Envelope>"
        )

    def _post(self, corpo: str) -> tuple[etree._Element, str]:
        try:
            resposta = requests_pkcs12.post(
                self.url,
                data=self._envelope(corpo).encode("utf-8"),
                headers={"Content-Type": "application/soap+xml; charset=utf-8"},
                pkcs12_data=self.pfx,
                pkcs12_password=self.senha,
                timeout=60,
            )
        except Exception as exc:  # noqa: BLE001 - erro de transporte
            raise DistribuicaoError(
                f"Não foi possível falar com a SEFAZ ({type(exc).__name__}): {exc}"
            ) from exc
        if resposta.status_code != 200:
            raise DistribuicaoError(f"A SEFAZ respondeu HTTP {resposta.status_code}.")
        try:
            raiz = etree.fromstring(resposta.content)
        except etree.XMLSyntaxError as exc:
            raise DistribuicaoError("A SEFAZ devolveu uma resposta inválida.") from exc

        ret = _subarvore(raiz, {"retdistdfeint"})
        if ret is None:
            ret = raiz
        cstat = _texto(ret, "cStat") or ""
        xmotivo = _texto(ret, "xMotivo") or ""
        if cstat in SEM_DOCUMENTOS:
            return ret, cstat
        if cstat != "138":
            raise DistribuicaoError(
                xmotivo or f"A SEFAZ recusou a consulta (cStat {cstat or '?'}).", cstat
            )
        return ret, cstat

    def _documentos(self, ret: etree._Element) -> list[DocZip]:
        itens: list[DocZip] = []
        for no in ret.iter():
            if not isinstance(no.tag, str) or etree.QName(no).localname.lower() != "doczip":
                continue
            schema = str(no.get("schema") or "")
            # O atributo oficial e "NSU", mas alguns autores usam caixa diferente.
            nsu_raw = ""
            for nome, valor in no.attrib.items():
                if etree.QName(nome).localname.lower() == "nsu":
                    nsu_raw = str(valor or "")
                    break
            nsu = int(re.sub(r"\D", "", nsu_raw) or 0)
            if nsu <= 0:
                # Nunca ignorar em silencio: um NSU 0 faria o runner repetir a consulta.
                raise DistribuicaoError(
                    f"A SEFAZ devolveu um docZip sem NSU valido (schema {schema or '?'})."
                )
            itens.append(
                DocZip(
                    nsu=nsu,
                    schema=schema,
                    xml=_descompactar("".join(no.itertext())),
                )
            )
        return itens

    def consultar(self, ultimo_nsu: int) -> RespostaDistDFe:
        """Distribui DF-e a partir do NSU informado (até 50 por resposta)."""
        corpo = (
            f'<distDFeInt xmlns="{NS_NFE}" versao="{VERSAO}">'
            f"<tpAmb>{ambiente()}</tpAmb>"
            f"<cUFAutor>{self.cuf}</cUFAutor>"
            f"<CNPJ>{self.cnpj}</CNPJ>"
            f"<distNSU><ultNSU>{max(int(ultimo_nsu or 0), 0):015d}</ultNSU></distNSU>"
            "</distDFeInt>"
        )
        ret, cstat = self._post(corpo)
        return RespostaDistDFe(
            cstat=cstat,
            xmotivo=_texto(ret, "xMotivo"),
            ultimo_nsu=int(re.sub(r"\D", "", _texto(ret, "ultNSU")) or 0),
            max_nsu=int(re.sub(r"\D", "", _texto(ret, "maxNSU")) or 0),
            documentos=[] if cstat in SEM_DOCUMENTOS else self._documentos(ret),
        )

    def consultar_chave(self, chave: str) -> bytes:
        """Busca o XML completo da NF-e por chave — consulta, sem manifestação."""
        digits = re.sub(r"\D", "", chave or "")
        if len(digits) != 44:
            raise DistribuicaoError("Chave de acesso inválida (esperados 44 dígitos).")
        corpo = (
            f'<distDFeInt xmlns="{NS_NFE}" versao="{VERSAO}">'
            f"<tpAmb>{ambiente()}</tpAmb>"
            f"<cUFAutor>{self.cuf}</cUFAutor>"
            f"<CNPJ>{self.cnpj}</CNPJ>"
            f"<consChNFe><chNFe>{digits}</chNFe></consChNFe>"
            "</distDFeInt>"
        )
        ret, cstat = self._post(corpo)
        if cstat in SEM_DOCUMENTOS:
            raise DistribuicaoError("A NF-e não está disponível para esta chave.", cstat)
        for doc in self._documentos(ret):
            if doc.eh_nfe:
                return doc.xml
        raise DistribuicaoError("A SEFAZ não devolveu o XML completo da NF-e.", "138")
