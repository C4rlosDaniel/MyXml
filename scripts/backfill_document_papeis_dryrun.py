#!/usr/bin/env python
"""Backfill de papeis/aba do document_index para NF-e (dry-run por padrao).

Uso:
  set SUPABASE_URL=...
  set SUPABASE_SERVICE_ROLE_KEY=...
  python scripts/backfill_document_papeis_dryrun.py --company-id <uuid> [--document-type nfe_recebida|nfe_emitida] [--limit 100] [--apply]

Sem --apply, NAO grava nada (apenas relatorio). Requer a migration 0030 aplicada.

Regras:
- Papeis so sao PROMOVIDOS (uniao), nunca rebaixados.
- resNFe/resumo nao classifica Transporte/Citada (classificador devolve vazio).
- Nenhum segredo e lido/logado alem do uso interno das credenciais do Supabase.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))

from app.services.document_index_schema import tem_colunas_papeis  # noqa: E402
from app.services.document_papeis import ORDEM_PAPEIS, classificar_papeis  # noqa: E402
from app.services.supabase_client import get_supabase_admin  # noqa: E402

TIPOS_NFE = ("nfe_recebida", "nfe_emitida")


def _aba_de(papeis: list[str]) -> str | None:
    return next((papel for papel in ORDEM_PAPEIS if papel in papeis), None)


def _unir(existentes: list[str], novos: list[str]) -> list[str]:
    uniao = [papel for papel in ORDEM_PAPEIS if papel in set(existentes) | set(novos)]
    return uniao


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--company-id", required=True)
    ap.add_argument("--document-type", choices=list(TIPOS_NFE))
    ap.add_argument("--limit", type=int, default=100)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    if not os.getenv("SUPABASE_URL") or not os.getenv("SUPABASE_SERVICE_ROLE_KEY"):
        print("Defina SUPABASE_URL e SUPABASE_SERVICE_ROLE_KEY no ambiente.", file=sys.stderr)
        return 2

    client = get_supabase_admin()
    tem_papeis = tem_colunas_papeis(client)
    colunas = (
        "company_id,document_type,document_key,storage_path,xml_disponivel,"
        "documento_nivel,emitente_cnpj,destinatario_cnpj"
    )
    if tem_papeis:
        colunas += ",aba,papeis"
    else:
        print("AVISO: colunas papeis/aba ausentes (migration 0030 pendente); dry-run segue sem estado atual.")
    if args.apply and not tem_papeis:
        print("ERRO: migration 0030 nao aplicada; --apply abortado.", file=sys.stderr)
        return 2
    q = (
        client.from_("document_index")
        .select(colunas)
        .eq("company_id", args.company_id)
        .eq("xml_disponivel", True)
        .limit(args.limit)
    )
    if args.document_type:
        q = q.eq("document_type", args.document_type)
    else:
        q = q.in_("document_type", list(TIPOS_NFE))
    rows = q.execute().data or []

    empresa = (
        client.from_("companies").select("cnpj").eq("id", args.company_id).maybe_single().execute()
    )
    cnpj_empresa = str(((empresa.data if empresa else None) or {}).get("cnpj") or "")

    total = candidatos = promovidos = aplicados = erros = 0
    for row in rows:
        total += 1
        tipo = row.get("document_type")
        key = row.get("document_key")
        path = row.get("storage_path")
        if tipo not in TIPOS_NFE or not path:
            continue
        candidatos += 1
        try:
            xml = client.storage.from_(os.getenv("STORAGE_BUCKET", "documentos")).download(str(path))
            info = classificar_papeis(xml, cnpj_empresa)
            novos = list(info.get("papeis") or [])
            if not novos:
                print(f"SKIP {tipo} {key}: sem papeis (resumo/invalido)")
                continue
            existentes = list(row.get("papeis") or [])
            uniao = _unir(existentes, novos)
            aba = _aba_de(uniao)
            if not aba:
                print(f"SKIP {tipo} {key}: sem aba derivada")
                continue
            mudou = sorted(uniao) != sorted(existentes) or row.get("aba") != aba
            if not mudou:
                continue
            promovidos += 1
            print(
                ("APPLY" if args.apply else "DRYRUN"),
                tipo,
                key,
                f"aba {row.get('aba') or '-'} -> {aba}",
                f"papeis {existentes or []} -> {uniao}",
            )
            if args.apply:
                client.from_("document_index").update({"papeis": uniao, "aba": aba}).eq(
                    "company_id", args.company_id
                ).eq("document_type", tipo).eq("document_key", key).execute()
                aplicados += 1
        except Exception as exc:  # noqa: BLE001 - relatorio por item
            erros += 1
            print(f"ERRO {tipo} {key}: {exc}")
    print(
        f"total={total} candidatos={candidatos} promovidos={promovidos} "
        f"aplicados={aplicados} erros={erros} apply={args.apply}"
    )
    return 0 if erros == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
