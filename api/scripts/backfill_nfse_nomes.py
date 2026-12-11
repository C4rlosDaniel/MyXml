"""Backfill de nomes NFS-e no document_index a partir do XML armazenado."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import settings
from app.services import document_enrichment
from app.services.supabase_client import get_supabase_admin


def main() -> None:
    client = get_supabase_admin()
    bucket = settings.storage_bucket
    offset = 0
    total = 0
    atualizados = 0
    while True:
        rows = (
            client.from_("document_index")
            .select("id,company_id,document_key,storage_path,emitente_nome,destinatario_nome,prestador_nome,tomador_nome")
            .eq("document_type", "nfse")
            .order("id")
            .range(offset, offset + 199)
            .execute()
            .data
            or []
        )
        if not rows:
            break
        for row in rows:
            total += 1
            emit = str(row.get("emitente_nome") or row.get("prestador_nome") or "").strip()
            dest = str(row.get("destinatario_nome") or row.get("tomador_nome") or "").strip()
            if emit and dest:
                continue
            path = str(row.get("storage_path") or "").strip()
            if not path:
                continue
            try:
                xml = bytes(client.storage.from_(bucket).download(path))
            except Exception:
                continue
            patch = document_enrichment.enriquecer_nfse(xml)
            if not patch:
                continue
            update = {}
            for key in ("emitente_nome", "destinatario_nome", "prestador_nome", "tomador_nome"):
                val = str(patch.get(key) or "").strip()
                if val and not str(row.get(key) or "").strip():
                    update[key] = val
            if update:
                client.from_("document_index").update(update).eq("id", row["id"]).execute()
                atualizados += 1
                print(f"ok {row['document_key']}: {update}")
        offset += len(rows)
        if len(rows) < 200:
            break
    print(f"total={total} atualizados={atualizados}")


if __name__ == "__main__":
    main()
