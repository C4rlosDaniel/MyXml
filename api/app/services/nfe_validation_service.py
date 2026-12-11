from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lxml import etree

NS = {"nfe": "http://www.portalfiscal.inf.br/nfe"}
CHAVE_RE = re.compile(r"^\d{44}$")


class NfeValidationError(ValueError):
    pass


@dataclass
class ValidationResult:
    ok: bool
    motivo: str | None = None
    chave: str | None = None
    cstat: str | None = None
    nprot: str | None = None
    avisos: list[str] = field(default_factory=list)


def _t(node, xpath: str) -> str | None:
    if node is None:
        return None
    el = node.find(xpath, namespaces=NS)
    if el is None or el.text is None:
        return None
    v = el.text.strip()
    return v or None


def _dv_mod11(numero: str) -> str:
    pesos = [2, 3, 4, 5, 6, 7, 8, 9]
    soma = 0
    p = 0
    for d in reversed(numero):
        soma += int(d) * pesos[p]
        p = (p + 1) % len(pesos)
    resto = soma % 11
    dv = 11 - resto
    return "0" if dv in (0, 1) else str(dv)


def _localname(tag: str) -> str:
    return tag.split("}", 1)[-1].lower() if isinstance(tag, str) else ""


def _texto_local(node: etree._Element | None, nome: str) -> str | None:
    if node is None:
        return None
    for el in node.iter():
        if _localname(getattr(el, "tag", "")) == nome.lower() and el.text and el.text.strip():
            return el.text.strip()
    return None


def chave_coerente(chave: str, ide: etree._Element | None, inf_nfe: etree._Element | None = None) -> bool:
    """Valida DV e, quando houver dados suficientes, coerencia com ide/emit."""
    if not CHAVE_RE.match(chave or ""):
        return False
    if _dv_mod11(chave[:43]) != chave[43]:
        return False
    if ide is None:
        return True

    emit = None
    parent = ide.getparent()
    if parent is not None:
        for child in parent:
            if _localname(getattr(child, "tag", "")) == "emit":
                emit = child
                break
    if emit is None and inf_nfe is not None:
        for child in inf_nfe:
            if _localname(getattr(child, "tag", "")) == "emit":
                emit = child
                break

    cuf = _texto_local(ide, "cUF") or ""
    dhemi = _texto_local(ide, "dhEmi") or ""
    aamm = re.sub(r"\D", "", dhemi)
    # dhEmi pode ser AAAA-MM... ou AA-MM...
    if len(aamm) >= 6:
        aamm = aamm[2:6]
    else:
        aamm = ""
    cnpj = re.sub(r"\D", "", _texto_local(emit, "CNPJ") or "")
    mod = _texto_local(ide, "mod") or ""
    serie = _texto_local(ide, "serie") or ""
    nnf = _texto_local(ide, "nNF") or ""
    tpemis = _texto_local(ide, "tpEmis") or "1"
    cnf = _texto_local(ide, "cNF") or ""

    # So compara composicao quando todos os campos essenciais existem.
    if not (len(cuf) in (1, 2) and len(aamm) == 4 and len(cnpj) == 14 and mod and serie and nnf and cnf):
        return True

    base = (
        cuf.zfill(2)
        + aamm
        + cnpj.zfill(14)
        + mod.zfill(2)
        + serie.zfill(3)
        + nnf.zfill(9)
        + str(tpemis).strip()[:1]
        + cnf.zfill(8)
    )
    if len(base) != 43 or not base.isdigit():
        return True
    return base == chave[:43]


def _extrair_contexto(xml_bytes: bytes) -> dict[str, Any]:
    root = etree.fromstring(xml_bytes)
    # procura infNFe/ide/protNFe em procNFe ou NFe
    inf_nfe = root.find('.//nfe:infNFe', namespaces=NS)
    ide = root.find('.//nfe:ide', namespaces=NS)
    prot = root.find('.//nfe:protNFe/nfe:infProt', namespaces=NS)
    chave = None
    if inf_nfe is not None:
        chave = (inf_nfe.get('Id') or '').replace('NFe', '').strip()
    if not chave:
        chave = _t(prot, 'nfe:chNFe')
    cstat = _t(prot, 'nfe:cStat')
    nprot = _t(prot, 'nfe:nProt')
    return {"root": root, "ide": ide, "inf_nfe": inf_nfe, "prot": prot, "chave": chave, "cstat": cstat, "nprot": nprot}


def validar_xml_nfe(xml_bytes: bytes, *, esperado_cnpj: str | None = None) -> ValidationResult:
    try:
        ctx = _extrair_contexto(xml_bytes)
    except Exception as e:
        return ValidationResult(False, f"XML malformado: {e}")

    chave = ctx.get("chave")
    cstat = ctx.get("cstat")
    nprot = ctx.get("nprot")
    ide = ctx.get("ide")
    prot = ctx.get("prot")

    if chave and not CHAVE_RE.match(chave):
        return ValidationResult(False, "Chave NF-e inválida.", chave=chave, cstat=cstat, nprot=nprot)
    if chave and not chave_coerente(chave, ide, ctx.get('inf_nfe')):
        return ValidationResult(False, "Chave NF-e incoerente com o XML.", chave=chave, cstat=cstat, nprot=nprot)

    # procNFe autorizado deve ter protocolo e cStat de autorização
    root = ctx["root"]
    if root.tag.endswith('nfeProc') or root.find('.//nfe:protNFe', namespaces=NS) is not None:
        if prot is None:
            return ValidationResult(False, "procNFe sem protocolo (infProt).", chave=chave, cstat=cstat, nprot=nprot)
        if cstat not in {None, '100', '150', '110', '301', '302'}:
            # outros cStat podem existir; não bloquear cegamente, mas registrar se claramente inválido
            if cstat and cstat.startswith('2'):
                return ValidationResult(False, f"Protocolo com cStat de rejeição/denegação inválida para uso: {cstat}.", chave=chave, cstat=cstat, nprot=nprot)
        if not nprot:
            return ValidationResult(False, "Protocolo sem número (nProt).", chave=chave, cstat=cstat, nprot=nprot)

    # assinatura (quando existir)
    avisos: list[str] = []
    sig = root.find('.//{http://www.w3.org/2000/09/xmldsig#}Signature')
    if sig is not None:
        try:
            from signxml import XMLVerifier
            from signxml.exceptions import InvalidSignature
        except ImportError:
            avisos.append("Assinatura XML não verificada: biblioteca signxml indisponível.")
        else:
            try:
                # A cadeia ICP-Brasil pode não estar no trust store do servidor. Nesse caso,
                # a importação manual segue com aviso; assinatura criptograficamente inválida
                # (InvalidSignature) continua sendo rejeitada.
                XMLVerifier().verify(root)
            except InvalidSignature as e:
                return ValidationResult(
                    False,
                    f"Assinatura XML inválida: {str(e)[:200]}",
                    chave=chave,
                    cstat=cstat,
                    nprot=nprot,
                )
            except Exception as e:
                avisos.append(
                    f"Assinatura não validada pela cadeia de certificados: {str(e)[:180]}"
                )

    # XSD (se disponível)
    xsd_err = _validar_xsd(root)
    if xsd_err:
        return ValidationResult(False, xsd_err, chave=chave, cstat=cstat, nprot=nprot)

    return ValidationResult(True, None, chave=chave, cstat=cstat, nprot=nprot, avisos=avisos)


def _validar_xsd(root: etree._Element) -> str | None:
    """Valida com XSD local se disponível. Fonte oficial: Portal Nacional NF-e (schemas PL_NFe)."""
    base = Path(__file__).resolve().parents[1] / 'schemas_nfe'
    if not base.exists():
        return None
    # procura schema por tipo
    name = 'procNFe_v4.00.xsd' if root.tag.endswith('nfeProc') else 'nfe_v4.00.xsd'
    schema_path = base / name
    if not schema_path.exists():
        # fallback: qualquer xsd de procNFe/nfe
        candidates = list(base.glob('*procNFe*.xsd')) + list(base.glob('*nfe*.xsd'))
        schema_path = candidates[0] if candidates else None
    if not schema_path or not Path(schema_path).exists():
        return None
    try:
        schema = etree.XMLSchema(etree.parse(str(schema_path)))
        if not schema.validate(root):
            err = str(schema.error_log[:1])[:300]
            return f"XML inválido pelo XSD ({Path(schema_path).name}): {err}"
    except Exception as e:
        return f"Falha ao validar XSD ({Path(schema_path).name}): {str(e)[:200]}"
    return None


def registrar_quarentena(client, *, company_id: str, xml_bytes: bytes, motivo: str, origem: str | None = None, document_type: str = 'nfe_recebida', chave: str | None = None) -> None:
    xml_hash = hashlib.sha256(xml_bytes).hexdigest() if xml_bytes else None
    row = {
        'company_id': company_id,
        'document_type': document_type,
        'chave': chave,
        'origem': origem,
        'motivo': (motivo or '')[:500],
        'xml_hash': xml_hash,
        'detalhes': {'tamanho': len(xml_bytes or b'')},
    }
    try:
        client.from_('nfe_xml_quarentena').insert(row).execute()
    except Exception:
        pass
