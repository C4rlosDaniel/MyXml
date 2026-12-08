#!/usr/bin/env python
"""Dry-run por padrao: calcula enriquecimento do document_index a partir do XML no Storage.

Uso:
  set SUPABASE_URL=...
  set SUPABASE_SERVICE_ROLE_KEY=...
  python scripts/backfill_document_index_enrichment_dryrun.py --company-id <uuid> [--document-type nfe_recebida] [--limit 100] [--apply]

Sem --apply, NAO grava nada (apenas relatorio).
Requer a migration 0031 aplicada para gravar os campos de filtro avançado.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))

from app.services import document_enrichment  # noqa: E402
from app.services.document_index_schema import tem_colunas_filtros  # noqa: E402
from app.services.nfe_distribuicao import interpretar_documento as interpretar_nfe  # noqa: E402
from app.services.supabase_client import get_supabase_admin, maybe_data  # noqa: E402

CAMPOS_NOVOS = (
    "autorizada_em",
    "formas_pagamento",
    "consumidor_documento",
    "tipo_operacao",
    "natureza_operacao",
    "modalidade_frete",
    "transportador_cnpj",
    "transportador_nome",
    "citada_como",
    "competencia",
    "municipio_incidencia",
    "codigo_servico",
    "iss_retido",
    "aliquota",
    "prestador_nome",
    "tomador_nome",
    "intermediario_cnpj",
    "intermediario_nome",
)


def _enriquecer(tipo: str, xml: bytes, cnpj_empresa: str | None) -> dict:
    patch = document_enrichment.enriquecer(tipo, xml, cnpj_empresa)
    patch.pop("situacao", None)  # situação é mantida pelas tabelas de origem/trigger
    if tipo in {"nfce", "nfe_recebida", "nfe_emitida"}:
        dados = interpretar_nfe(xml)
        patch.update(
            {
                "emitente_nome": dados.emitente_nome or None,
                "destinatario_nome": dados.destinatario_nome or None,
                "cfops": dados.cfops or [],
                "finalidade": dados.finalidade or None,
                "documento_nivel": dados.documento_nivel or "completo",
            }
        )
        if not patch.get("cfops"):
            patch.pop("cfops", None)
    return {k: v for k, v in patch.items() if v is not None}


def _falta_enriquecimento(row: dict, tipo: str) -> bool:
    if not (row.get("emitente_nome") or "").strip():
        return True
    if tipo in {"nfe_recebida", "nfe_emitida"}:
        if not (row.get("destinatario_nome") or "").strip():
            return True
        if not (row.get("cfops") or []):
            return True
        if not (row.get("finalidade") or "").strip():
            return True
    if tipo == "nfce":
        if not (row.get("formas_pagamento") or []):
            return True
        if not (row.get("autorizada_em") or ""):
            return True
    if tipo == "nfse":
        if not (row.get("competencia") or ""):
            return True
        if not (row.get("municipio_incidencia") or "").strip():
            return True
        if not (row.get("codigo_servico") or "").strip():
            return True
    return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--company-id", required=True)
    ap.add_argument("--document-type", choices=["nfce", "nfe_recebida", "nfe_emitida", "nfse"])
    ap.add_argument("--limit", type=int, default=100)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    if not os.getenv("SUPABASE_URL") or not os.getenv("SUPABASE_SERVICE_ROLE_KEY"):
        print("Defina SUPABASE_URL e SUPABASE_SERVICE_ROLE_KEY no ambiente.", file=sys.stderr)
        return 2

    client = get_supabase_admin()
    if not tem_colunas_filtros(client):
        print("Migration 0031 ainda não aplicada: aplique antes do backfill de filtros.", file=sys.stderr)
        return 3

    empresa = maybe_data(
        client.from_("companies").select("cnpj").eq("id", args.company_id).maybe_single().execute()
    ) or {}
    cnpj_empresa = str(empresa.get("cnpj") or "")

    campos = (
        "company_id,document_type,document_key,storage_path,xml_disponivel,"
        "emitente_nome,destinatario_nome,cfops,finalidade,origem,"
        + ",".join(CAMPOS_NOVOS)
    )
    q = (
        client.from_("document_index")
        .select(campos)
        .eq("company_id", args.company_id)
        .eq("xml_disponivel", True)
        .limit(args.limit)
    )
    if args.document_type:
        q = q.eq("document_type", args.document_type)
    rows = q.execute().data or []

    total = candidatos = aplicados = erros = 0
    for row in rows:
        total += 1
        tipo = str(row.get("document_type") or "")
        path = row.get("storage_path")
        key = row.get("document_key")
        if not path or not _falta_enriquecimento(row, tipo):
            continue
        candidatos += 1
        try:
            xml = client.storage.from_(os.getenv("STORAGE_BUCKET", "documentos")).download(str(path))
            patch = _enriquecer(tipo, xml, cnpj_empresa)
            if not patch:
                print(f"SKIP {tipo} {key}: sem patch gerado")
                continue
            print(("APPLY" if args.apply else "DRYRUN"), tipo, key, patch)
            if args.apply:
                client.from_("document_index").update(patch).eq("company_id", args.company_id).eq("document_type", tipo).eq("document_key", key).execute()
                aplicados += 1
        except Exception as exc:
            erros += 1
            print(f"ERRO {tipo} {key}: {exc}")
    print(f"total={total} candidatos={candidatos} aplicados={aplicados} erros={erros} apply={args.apply}")
    return 0 if erros == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
