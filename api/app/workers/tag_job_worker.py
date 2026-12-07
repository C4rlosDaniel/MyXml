"""Worker da fila de etiquetagem em lote (chamado pelo loop da API)."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from app.config import settings
from app.services import tag_service
from app.services.supabase_client import get_supabase_admin

logger = logging.getLogger("myxml.tag_jobs")


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat()


def _atualizar(client: Any, job_id: str, dados: dict) -> None:
    client.from_("tag_jobs").update(dados).eq("id", job_id).execute()


def executar_lote(limite: int = 3) -> int:
    """Processa até `limite` jobs enfileirados. Retorna quantos foram concluídos."""
    if settings.mock_mode:
        return 0
    client = get_supabase_admin()
    try:
        linhas = (
            client.from_("tag_jobs")
            .select("*")
            .eq("status", "queued")
            .order("created_at")
            .limit(limite)
            .execute()
            .data
            or []
        )
    except Exception:  # noqa: BLE001 - job ainda não foi aplicado / banco indisponível
        return 0

    concluidos = 0
    for job in linhas:
        job_id = str(job.get("id") or "")
        if not job_id:
            continue
        _atualizar(client, job_id, {"status": "running", "started_at": _agora()})
        try:
            refs = tag_service.normalizar_refs(job.get("document_ids") or [])
            if not refs:
                refs = tag_service.resolver_filtro(
                    client,
                    str(job.get("company_id")),
                    job.get("filter") or {},
                    tag_service.normalizar_refs(job.get("exclude_ids") or []),
                )
            add = list(job.get("tag_ids_to_add") or [])
            remove = list(job.get("tag_ids_to_remove") or [])
            tag_service.validar_tags(client, str(job.get("company_id")), add, exigir_ativas=True)
            processados = 0
            afetados = 0
            for inicio in range(0, len(refs), tag_service.TAMANHO_LOTE):
                pedaco = refs[inicio:inicio + tag_service.TAMANHO_LOTE]
                resultado = tag_service.mutar_tags(
                    client, str(job.get("company_id")), pedaco, add, remove, job.get("requested_by")
                )
                processados += len(pedaco)
                afetados += resultado["affected"]
                _atualizar(client, job_id, {"processed": processados, "affected": afetados})
            _atualizar(client, job_id, {
                "status": "completed",
                "processed": processados,
                "affected": afetados,
                "total": max(int(job.get("total") or 0), processados),
                "finished_at": _agora(),
            })
            concluidos += 1
        except Exception as exc:  # noqa: BLE001 - registrado e exposto no GET /jobs/:id
            logger.exception("job de etiquetas %s falhou", job_id)
            _atualizar(client, job_id, {
                "status": "failed",
                "error_message": str(exc)[:500],
                "finished_at": _agora(),
            })
    return concluidos
