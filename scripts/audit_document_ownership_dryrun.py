#!/usr/bin/env python3
"""Auditoria read-only de documentos atribuídos à empresa errada (dry-run).

Nunca escreve banco/Storage. Não imprime segredos. `--demo` usa fixtures sintéticas.
Saída JSON: contagens por empresa+tipo+motivo, contagens por empresa+tipo,
reassign sugerido quando há empresa com CNPJ provável e `storage_paths`.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
API = ROOT / "api"
if str(API) not in sys.path:
    sys.path.insert(0, str(API))

from app.services.document_ownership import (  # noqa: E402
    cnpj_da_chave_nfce,
    digitos,
    nfce_xml_pertence,
    xml_campo,
    xml_cnpj_de,
    xml_subarvore,
    _xml_raiz,  # local helper reutilizado; read-only
)

TABELAS = {
    "nfce": "notes",
    "nfe_recebida": "nfe_notes",
    "nfe_emitida": "nfe_emitidas_notes",
    "nfse": "nfse_notes",
}


def _cnpj(value: object) -> str:
    return re.sub(r"\D", "", str(value or ""))


def _xml(row: dict, read_storage: Callable[[str], bytes]) -> tuple[bytes | None, str]:
    caminho = str(row.get("storage_path") or "")
    if not caminho:
        return None, "xml_path_missing"
    try:
        xml = read_storage(caminho)
    except Exception:
        return None, "xml_unavailable"
    if not xml:
        return None, "xml_empty"
    return xml, ""


def _root(xml: bytes | None):
    if not xml:
        return None
    return _xml_raiz(xml)


def verificar_documento(
    row: dict,
    document_type: str,
    cnpj_empresa: str,
    xml: bytes | None,
    erro_xml: str,
) -> dict[str, str]:
    """Classifica pertencimento; retorna reason + reassign_company_id sugerido (vazio se remoção)."""
    base = {"reason": "", "reassign_company_id": ""}
    cnpj = _cnpj(cnpj_empresa)
    if not cnpj:
        return {**base, "reason": "company_cnpj_missing"}
    if erro_xml:
        return {**base, "reason": erro_xml}
    if not xml:
        return {**base, "reason": "xml_empty"}
    raiz = _root(xml)
    if raiz is None:
        return {**base, "reason": "xml_invalid"}

    if document_type == "nfce":
        emit = xml_subarvore(raiz, {"emit"})
        emit_cnpj = xml_cnpj_de(emit, {"CNPJ"})
        chave = str(row.get("chave") or row.get("document_key") or "").strip()
        chave_xml = ""
        inf = xml_subarvore(raiz, {"infnfe", "infnfce"})
        if inf is not None:
            identificador = inf.get("Id") or inf.get("id") or ""
            chave_xml = identificador[3:] if identificador.startswith("NFe") else identificador
        chave = chave_xml or chave
        if not emit_cnpj:
            return {**base, "reason": "emit_cnpj_missing", "reassign_company_id": ""}
        if emit_cnpj != cnpj:
            return {**base, "reason": "emit_cnpj_mismatch", "reassign_company_id": emit_cnpj}
        if chave and len(digitos(chave)) == 44 and cnpj_da_chave_nfce(chave) != cnpj:
            return {**base, "reason": "key_cnpj_mismatch", "reassign_company_id": cnpj_da_chave_nfce(chave)}
        if not nfce_xml_pertence(xml, cnpj):
            return {**base, "reason": "nfce_not_owned", "reassign_company_id": emit_cnpj}
        return base

    if document_type == "nfe_emitida":
        emit = xml_subarvore(raiz, {"emit"})
        emit_cnpj = xml_cnpj_de(emit, {"CNPJ"})
        if not emit_cnpj:
            return {**base, "reason": "emit_cnpj_missing"}
        if emit_cnpj != cnpj:
            return {**base, "reason": "emit_cnpj_mismatch", "reassign_company_id": emit_cnpj}
        return base

    if document_type == "nfe_recebida":
        try:
            from app.services import document_papeis

            info = document_papeis.classificar_papeis(xml, cnpj)
            if info.get("papeis"):
                return base
        except Exception:
            pass
        # Candidatos simples para resumo/reassign; verificação real é `document_papeis`.
        candidatos = {
            _cnpj(xml_campo(raiz, {campo}))
            for campo in ("CNPJ", "CNPJDest", "CNPJDestinatario", "CNPJEmit", "CNPJEmitente")
        }
        emit = xml_subarvore(raiz, {"emit"})
        dest = xml_subarvore(raiz, {"dest", "destinatario"})
        candidatos.add(xml_cnpj_de(emit, {"CNPJ"}))
        candidatos.add(xml_cnpj_de(dest, {"CNPJ"}))
        candidatos.discard("")
        reassign = sorted(candidatos - {cnpj})
        return {**base, "reason": "no_company_role", "reassign_company_id": reassign[0] if reassign else ""}

    if document_type == "nfse":
        try:
            from app.services import nfse_adn

            documento = nfse_adn.interpretar_documento(xml, int(row.get("nsu") or 0))
            prestador = _cnpj(documento.prestador_cnpj)
            tomador = _cnpj(documento.tomador_cnpj)
            if cnpj in {prestador, tomador}:
                return base
            sugerido = prestador or tomador
            return {**base, "reason": "no_prestador_tomador", "reassign_company_id": sugerido}
        except Exception:
            return {**base, "reason": "nfse_cnpj_unverified"}

    return {**base, "reason": "document_type_unknown"}


def auditar(
    rows: list[dict],
    document_type: str,
    company_cnpj: dict[str, str],
    read_storage: Callable[[str], bytes],
    company_ids_by_cnpj: dict[str, str] | None = None,
) -> dict[str, Any]:
    contagens_empresa_tipo: Counter[tuple[str, str]] = Counter()
    contagens_motivo: Counter[tuple[str, str, str]] = Counter()
    invalidos: list[dict[str, str]] = []
    storage_paths: list[str] = []
    company_ids_by_cnpj = company_ids_by_cnpj or {}

    if rows:
        with ThreadPoolExecutor(max_workers=12) as pool:
            conteudos = list(pool.map(lambda item: _xml(item, read_storage), rows))
    else:
        conteudos = []

    for row, (xml, erro_xml) in zip(rows, conteudos):
        empresa = str(row.get("company_id") or row.get("companyId") or "")
        cnpj = _cnpj(company_cnpj.get(empresa, ""))
        contagens_empresa_tipo[(empresa, document_type)] += 1
        resultado = verificar_documento(row, document_type, cnpj, xml, erro_xml)
        if not resultado.get("reason"):
            continue
        motivo = resultado["reason"]
        contagens_motivo[(empresa, document_type, motivo)] += 1
        reassign_cnpj = resultado.get("reassign_company_id", "")
        invalidos.append({
            "company_id": empresa,
            "document_type": document_type,
            "document_key": str(row.get("chave") or row.get("document_key") or ""),
            "reason": motivo,
            "suggested_reassign_company_id": company_ids_by_cnpj.get(reassign_cnpj, ""),
            "storage_path": str(row.get("storage_path") or ""),
            "action": "reassign" if resultado.get("reassign_company_id") and company_ids_by_cnpj.get(reassign_cnpj) else "remove_db_link_after_backup",
        })
        caminho = str(row.get("storage_path") or "")
        if caminho:
            storage_paths.append(caminho)

    return {
        "dry_run": True,
        "writes": False,
        "counts_by_company_type": [
            {"company_id": empresa, "document_type": tipo, "total": total, "invalid": sum(v for (e, t, _m), v in contagens_motivo.items() if e == empresa and t == tipo)}
            for (empresa, tipo), total in sorted(contagens_empresa_tipo.items())
        ],
        "counts_by_company_type_reason": [
            {"company_id": empresa, "document_type": tipo, "reason": motivo, "count": total}
            for (empresa, tipo, motivo), total in sorted(contagens_motivo.items())
        ],
        "affected_storage_paths": sorted(set(storage_paths)),
        "affected": invalidos,
    }


def _demo() -> dict[str, Any]:
    cnpj_a = "12345678000190"
    cnpj_b = "12345678000271"
    chave_b = "0" * 6 + cnpj_b + "0" * (44 - 6 - len(cnpj_b))
    xml_b = f"""<nfeProc><NFe><infNFe Id="NFe{chave_b}"><emit><CNPJ>{cnpj_b}</CNPJ></emit></infNFe></NFe></nfeProc>""".encode()
    rows = [{"company_id": "empresa-a", "chave": chave_b, "storage_path": "a/x.xml"}]
    return auditar(
        rows,
        "nfce",
        {"empresa-a": cnpj_a, "empresa-b": cnpj_b},
        lambda _p: xml_b,
        {"empresa-a": "empresa-a", "empresa-b": "empresa-b", cnpj_b: "empresa-b"},
    )


def _real() -> dict[str, Any]:
    from app.config import settings
    from app.services.supabase_client import get_supabase_admin

    client = get_supabase_admin()
    companies = client.from_("companies").select("id, cnpj").execute().data or []
    company_cnpj = {str(c.get("id")): _cnpj(c.get("cnpj")) for c in companies if c.get("id")}
    company_ids_by_cnpj = {_cnpj(c.get("cnpj")): str(c.get("id")) for c in companies if c.get("id") and c.get("cnpj")}
    bucket = client.storage.from_(settings.storage_bucket)

    def read_storage(caminho: str) -> bytes:
        conteudo = bucket.download(caminho)
        if isinstance(conteudo, str):
            return conteudo.encode("utf-8")
        return bytes(conteudo)

    saida = {"dry_run": True, "writes": False, "counts_by_company_type": [], "counts_by_company_type_reason": [], "affected_storage_paths": [], "affected": []}
    # Merge por tipo, preservando contagens por empresa+tipo.
    total_counts: Counter[tuple[str, str]] = Counter()
    invalid_counts: Counter[tuple[str, str]] = Counter()
    reason_counts: Counter[tuple[str, str, str]] = Counter()
    affected: list[dict[str, str]] = []
    storage_paths: list[str] = []

    for document_type, tabela in TABELAS.items():
        try:
            rows = client.from_(tabela).select("*").execute().data or []
        except Exception as exc:
            saida.setdefault("errors", []).append({"document_type": document_type, "error": type(exc).__name__})
            continue
        rel = auditar(rows, document_type, company_cnpj, read_storage, company_ids_by_cnpj)
        for item in rel["counts_by_company_type"]:
            key = (item["company_id"], item["document_type"])
            total_counts[key] += int(item["total"])
            invalid_counts[key] += int(item["invalid"])
        for item in rel["counts_by_company_type_reason"]:
            reason_counts[(item["company_id"], item["document_type"], item["reason"])] += int(item["count"])
        affected.extend(rel["affected"])
        storage_paths.extend(rel["affected_storage_paths"])

    saida["counts_by_company_type"] = [
        {"company_id": empresa, "document_type": tipo, "total": total_counts[(empresa, tipo)], "invalid": invalid_counts[(empresa, tipo)]}
        for empresa, tipo in sorted(total_counts)
    ]
    saida["counts_by_company_type_reason"] = [
        {"company_id": empresa, "document_type": tipo, "reason": motivo, "count": total}
        for (empresa, tipo, motivo), total in sorted(reason_counts.items())
    ]
    saida["affected_storage_paths"] = sorted(set(storage_paths))
    saida["affected"] = affected
    return saida


def main() -> int:
    parser = argparse.ArgumentParser(description="Auditoria read-only de pertencimento por CNPJ (dry-run).")
    parser.add_argument("--demo", action="store_true", help="roda fixture sintética, sem Supabase/produção")
    parser.add_argument("--output", help="grava JSON local (nunca banco/Storage); sem segredos")
    args = parser.parse_args()
    relatorio = _demo() if args.demo else _real()
    texto = json.dumps(relatorio, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(texto, encoding="utf-8")
    else:
        print(texto)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
