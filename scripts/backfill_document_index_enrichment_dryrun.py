#!/usr/bin/env python
"""Dry-run por padrao: calcula enriquecimento do document_index a partir do XML no Storage.

Uso:
  set SUPABASE_URL=...
  set SUPABASE_SERVICE_ROLE_KEY=...
  python scripts/backfill_document_index_enrichment_dryrun.py --company-id <uuid> [--document-type nfe_recebida] [--limit 100] [--apply]

Sem --apply, NAO grava nada (apenas relatorio).
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))

from app.services.nfe_distribuicao import interpretar_documento as interpretar_nfe  # noqa: E402
from app.services.supabase_client import get_supabase_admin  # noqa: E402


def _enriquecer_nfe(xml: bytes) -> dict:
    d = interpretar_nfe(xml)
    patch = {
        "emitente_nome": d.emitente_nome or None,
        "destinatario_nome": d.destinatario_nome or None,
        "cfops": d.cfops or [],
        "finalidade": d.finalidade or None,
        "documento_nivel": d.documento_nivel or "completo",
    }
    if not patch.get("cfops"):
        patch.pop("cfops", None)
    return {k: v for k, v in patch.items() if v is not None}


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
    q = (
        client.from_("document_index")
        .select("company_id,document_type,document_key,storage_path,xml_disponivel,emitente_nome,destinatario_nome,cfops,finalidade,origem")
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
        tipo = row.get("document_type")
        path = row.get("storage_path")
        key = row.get("document_key")
        falta = (
            not (row.get("emitente_nome") or "").strip()
            or not (row.get("destinatario_nome") or "").strip()
            or not (row.get("cfops") or [])
            or not (row.get("finalidade") or "").strip()
        )
        if not falta or not path:
            continue
        candidatos += 1
        try:
            xml = client.storage.from_(os.getenv("STORAGE_BUCKET", "documentos")).download(str(path))
            patch = {}
            if tipo in {"nfce", "nfe_recebida", "nfe_emitida"}:
                patch = _enriquecer_nfe(xml)
            # NFSe: parser dedicado pendente (dry-run informativo)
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
