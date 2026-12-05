"""Backfill de fingerprint_sha256 para certificados já cadastrados.

Roda no ambiente da API (Render/Fly) onde CERT_VAULT_SECRET existe.
Não imprime segredo nem conteúdo do certificado.
"""

from __future__ import annotations

from app.services import certificate_vault
from app.services.supabase_client import get_supabase_admin


def main() -> None:
    client = get_supabase_admin()
    rows = (
        client.from_("company_certificates")
        .select("company_id, pfx_enc, fingerprint_sha256")
        .execute()
        .data
        or []
    )
    atualizados = 0
    for row in rows:
        if row.get("fingerprint_sha256"):
            continue
        pfx = certificate_vault.decrypt(row["pfx_enc"])
        fp = certificate_vault.fingerprint(pfx)
        client.from_("company_certificates").update({"fingerprint_sha256": fp}).eq(
            "company_id", row["company_id"]
        ).execute()
        atualizados += 1
        print(f"ok company_id={row['company_id']} fingerprint_prefix={fp[:12]}")
    print(f"concluido atualizados={atualizados} total={len(rows)}")


if __name__ == "__main__":
    main()
