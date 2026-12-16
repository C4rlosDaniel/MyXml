from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from app.config import settings
from app.services import cnpj as cnpj_service, nfe_distribuicao
from app.services.supabase_client import get_supabase_admin

log = logging.getLogger("myxml.nfe_reconciliacao")

MAX_TENTATIVAS = 3
INTERVALOS_RECONSULTA = (
    timedelta(hours=1),
    timedelta(hours=6),
    timedelta(hours=24),
)


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat()


def proxima_reconsulta(tentativa_atual: int, *, agora: datetime | None = None) -> str | None:
    """Calcula a próxima janela após uma falha de consulta por chave.

    ``tentativa_atual`` é o número de tentativas já realizadas. Depois da
    terceira falha a pendência fica encerrada e só pode ser reaberta
    explicitamente.
    """
    if tentativa_atual >= MAX_TENTATIVAS:
        return None
    base = agora or datetime.now(timezone.utc)
    return (base + INTERVALOS_RECONSULTA[tentativa_atual]).isoformat()


def processar_pendencias(*, limit: int = 20) -> dict:
    """Tenta resolver pendências respeitando agenda e limite de tentativas."""
    client = get_supabase_admin()
    agora = _agora()
    rows = (
        client.from_("nfe_pendencias")
        .select("id,company_id,chave,document_type,tentativas")
        .eq("document_type", "nfe_recebida")
        .eq("status", "pendente")
        .is_("resolvido_at", "null")
        .or_(f"next_retry_at.is.null,next_retry_at.lte.{agora}")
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

            from app.services import sefaz_throttle

            sefaz_throttle.check(company_id, "nfe_recebida", client=client)
            sefaz_throttle.reserve(company_id, "nfe_recebida", client=client)
            cliente = nfe_distribuicao.DistribuicaoClient(company_id, cnpj)
            xml = cliente.consultar_chave(chave)
            sefaz_throttle.registrar_resposta(company_id, "nfe_recebida", "200", client=client)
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
                "xml_disponivel": True,
                "xml_hash": __import__("hashlib").sha256(xml).hexdigest(),
                "status_sefaz": dados.status_sefaz,
                "motivo_sefaz": dados.motivo_sefaz,
                "protocolo_sefaz": dados.protocolo_sefaz,
                "contingencia_tipo": dados.contingencia_tipo,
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
                {
                    "status": "resolvida",
                    "resolvido_at": _agora(),
                    "next_retry_at": None,
                    "updated_at": _agora(),
                    "ultimo_erro": None,
                }
            ).eq("id", row["id"]).execute()
            resolvidas += 1
        except Exception as e:
            erros += 1
            try:
                tentativas = int(row.get("tentativas") or 0) + 1
                proxima = proxima_reconsulta(tentativas)
                payload = {
                    "tentativas": tentativas,
                    "next_retry_at": proxima,
                    "ultimo_erro": str(e)[:500],
                    "updated_at": _agora(),
                }
                if proxima is None:
                    payload.update({
                        "status": "encerrada",
                        "encerrada_at": _agora(),
                    })
                client.from_("nfe_pendencias").update({
                    **payload,
                }).eq("id", row["id"]).execute()
            except Exception:
                pass
    return {
        "checked": len(rows),
        "resolved": resolvidas,
        "errors": erros,
        "max_attempts": MAX_TENTATIVAS,
    }
