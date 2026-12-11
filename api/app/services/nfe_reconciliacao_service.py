from __future__ import annotations

import logging
from datetime import datetime, timezone

from app.config import settings
from app.services import cnpj as cnpj_service, nfe_distribuicao
from app.services.supabase_client import get_supabase_admin

log = logging.getLogger("myxml.nfe_reconciliacao")


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat()


def processar_pendencias(*, limit: int = 20) -> dict:
    """Tenta resolver pendencias de NF-e recebida sem XML completo (best-effort)."""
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
            empresa = (
                client.from_("companies")
                .select("cnpj")
                .eq("id", company_id)
                .maybe_single()
                .execute()
                .data
                or {}
            )
            cnpj = cnpj_service.normalizar(empresa.get("cnpj"))
            if not cnpj_service.valido(cnpj):
                raise RuntimeError("CNPJ da empresa invalido para consulta por chave")

            cliente = nfe_distribuicao.DistribuicaoClient(company_id, cnpj)
            xml = cliente.consultar_chave(chave)
            if not xml:
                raise RuntimeError("SEFAZ nao retornou XML completo")
            dados = nfe_distribuicao.interpretar_documento(xml)
            caminho = f"{company_id}/nfe/chave/{chave}.xml"
            client.storage.from_(settings.storage_bucket).upload(
                caminho, xml, {"upsert": "true", "content-type": "application/xml"}
            )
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
                "valor": dados.valor,
                "numero": dados.numero,
                "serie": dados.serie,
                "emitida_em": dados.emitida_em,
                "emitente_cnpj": dados.emitente_cnpj,
                "destinatario_cnpj": dados.destinatario_cnpj,
                "updated_at": _agora(),
            }
            if nota:
                client.from_("nfe_notes").update(payload).eq("id", nota[0]["id"]).execute()
            else:
                payload.update({
                    "company_id": company_id,
                    "chave": chave,
                    "nsu": 0,
                    "origem": "reconciliacao_chave",
                    "created_at": _agora(),
                })
                client.from_("nfe_notes").insert(payload).execute()
            client.from_("nfe_pendencias").update(
                {"resolvido_at": _agora(), "updated_at": _agora(), "ultimo_erro": None}
            ).eq("id", row["id"]).execute()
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
