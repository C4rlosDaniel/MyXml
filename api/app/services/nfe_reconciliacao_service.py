from __future__ import annotations

import logging
from datetime import datetime, timezone

from app.services import nfe_distribuicao, nfe_runner, certificate_vault
from app.config import settings
from app.services.supabase_client import get_supabase_admin

log = logging.getLogger("myxml.nfe_reconciliacao")


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat()


def processar_pendencias(*, limit: int = 20) -> dict:
    """Tenta resolver pendências de NF-e recebida sem XML completo (best-effort)."""
    client = get_supabase_admin()
    rows = (
        client.from_("nfe_pendencias")
        .select("id,company_id,chave,document_type,tentativas")
        .eq("document_type", "nfe_recebida")
        .is_("resolvido_at", "null")
        .order("updated_at", desc=False)
        .limit(limit)
        .execute()
        .data
        or []
    )
    resolvidas = 0
    erros = 0
    for row in rows:
        company_id = str(row.get("company_id") or "")
        chave = str(row.get("chave") or "")
        if not company_id or len(chave) != 44:
            continue
        try:
            pfx_bytes, senha = certificate_vault.load(company_id)
            cliente = nfe_distribuicao.DistribuicaoClient(pfx_bytes, senha)
            xml = cliente.consultar_chave(chave)
            if not xml:
                raise RuntimeError("SEFAZ nao retornou XML completo")
            dados = nfe_distribuicao.interpretar_documento(xml)
            caminho = f"{company_id}/nfe/chave/{chave}.xml"
            client.storage.from_(settings.storage_bucket).upload(
                caminho, xml, {"upsert": "true", "content-type": "application/xml"}
            )
            # atualiza nota existente
            nota = (
                client.from_("nfe_notes")
                .select("id")
                .eq("company_id", company_id)
                .eq("chave", chave)
                .limit(1)
                .execute()
                .data
                or []
            )
            payload = {
                "storage_path": caminho,
                "documento_nivel": "completo",
                "situacao": dados.situacao,
                "updated_at": _agora(),
            }
            if nota:
                client.from_("nfe_notes").update(payload).eq("id", nota[0]["id"]).execute()
            client.from_("nfe_pendencias").update({"resolvido_at": _agora(), "updated_at": _agora(), "ultimo_erro": None}).eq("id", row["id"]).execute()
            resolvidas += 1
        except Exception as e:
            erros += 1
            try:
                client.from_("nfe_pendencias").update({
                    "tentativas": int(row.get("tentativas") or 0) + 1,
                    "ultimo_erro": str(e)[:500],
                    "updated_at": _agora(),
                }).eq("id", row["id"]).execute()
            except Exception:
                pass
    return {"checked": len(rows), "resolved": resolvidas, "errors": erros}
