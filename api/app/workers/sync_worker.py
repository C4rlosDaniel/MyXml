"""Consumidor da fila de sincronização (Fase 5).

Roda como processo separado dentro do mesmo app Fly (sem serviço pago novo).
Respeita ``auto_sync_enabled``: desligado por padrão, inclusive em produção.
Nenhuma execução acontece sem passar pela camada única de throttle.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

from app.config import settings
from app.services import nfe_runner, sefaz_throttle, system_settings
from app.services.supabase_client import get_supabase_admin, maybe_data

logger = logging.getLogger("myxml.sync_worker")

STATUS_TERMINAIS = {"completed", "failed", "cancelled"}
INTERVALO_POLL_SEGUNDOS = 15
MAX_JOBS_POR_CICLO = 10


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat()


def claim_job(client=None):
    """Pega o primeiro job 'queued' com update condicional (lock otimista)."""
    client = client or get_supabase_admin()
    candidatos = (
        client.from_("document_sync_jobs")
        .select("*")
        .eq("status", "queued")
        .order("created_at", desc=False)
        .limit(MAX_JOBS_POR_CICLO)
        .execute()
        .data
        or []
    )
    for job in candidatos:
        try:
            sefaz_throttle.check(str(job["company_id"]), str(job["document_type"]))
        except sefaz_throttle.ThrottleBlocked:
            continue
        liberado = (
            client.from_("document_sync_jobs")
            .update({
                "status": "running",
                "started_at": _agora(),
                "attempts": int(job.get("attempts") or 0) + 1,
                "reason": "worker",
            })
            .eq("id", job["id"])
            .eq("status", "queued")
            .execute()
            .data
        )
        if liberado:
            return liberado[0]
    return None


def _executar_job(job: dict, client=None) -> dict:
    """Executa um job. Hoje apenas NF-e recebida é suportada pelo worker."""
    client = client or get_supabase_admin()
    tipo = str(job.get("document_type") or "")
    empresa = str(job.get("company_id") or "")
    if tipo != "nfe_recebida":
        return {
            "status": "failed",
            "error_message": f"Worker ainda não executa o tipo {tipo}.",
        }

    sefaz_throttle.reserve(empresa, "nfe_recebida")
    run = client.from_("nfe_download_runs").insert({
        "company_id": empresa,
        "user_id": job.get("requested_by") or job.get("owner_user_id"),
        "status": "executando",
        "nsu_ini": 0,
        "nsu_fim": 0,
        "log": "Execução agendada pelo worker.",
    }).execute().data
    if not run:
        return {"status": "failed", "error_message": "Não foi possível criar a execução NF-e."}

    nfe_runner.executar(str(run[0]["id"]))
    return {"status": "completed", "result": {"run_id": str(run[0]["id"])}}


def _auto_sync_enabled() -> bool:
    if settings.auto_sync_enabled:
        return True
    try:
        return bool(system_settings.get_automation().get("auto_sync_enabled"))
    except Exception:
        return False


def executar_lote(max_jobs: int = MAX_JOBS_POR_CICLO, client=None) -> int:
    """Executa até ``max_jobs`` jobs; retorna quantos foram processados."""
    if not _auto_sync_enabled():
        return 0
    client = client or get_supabase_admin()
    processados = 0
    for _ in range(max_jobs):
        job = claim_job(client)
        if not job:
            break
        try:
            desfecho = _executar_job(job, client)
        except Exception as exc:  # noqa: BLE001 - registrar e seguir
            logger.exception("job %s falhou", job.get("id"))
            desfecho = {"status": "failed", "error_message": str(exc)}
        client.from_("document_sync_jobs").update({
            **desfecho,
            "finished_at": _agora(),
        }).eq("id", job["id"]).execute()
        processados += 1
    return processados


def loop(intervalo: int = INTERVALO_POLL_SEGUNDOS) -> None:
    """Loop contínuo; chamado pelo entrypoint do processo worker no Fly."""
    while True:
        try:
            executar_lote()
        except Exception:  # noqa: BLE001
            logger.exception("ciclo do worker falhou")
        time.sleep(intervalo)


if __name__ == "__main__":  # pragma: no cover - entrypoint manual
    logging.basicConfig(level=logging.INFO)
    loop()
