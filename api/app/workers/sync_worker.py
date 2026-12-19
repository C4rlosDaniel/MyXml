"""Consumidor da fila de sincroniza��ǜo.

Respeita ``auto_sync_enabled``. Nenhuma execu��ǜo acontece sem passar pela
camada ǧnica de throttle quando aplicǭvel.
"""

from __future__ import annotations

import logging
import os
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.config import settings
from app.services import download_runner, nfe_emitidas_runner, nfe_runner, nfse_runner, sefaz_throttle, sync_orchestration, system_settings
from app.services.supabase_client import get_supabase_admin

logger = logging.getLogger("myxml.sync_worker")

STATUS_TERMINAIS = {"completed", "failed", "cancelled"}
INTERVALO_POLL_SEGUNDOS = int(os.getenv('WORKER_POLL_SECONDS', '120'))
MAX_JOBS_POR_CICLO = 10
# Um job `running` sem conclusão após este tempo é tratado como órfão
# (processo reiniciado/deploy/queda). As etapas têm orçamento de 9 minutos.
JOB_ORFAO_MINUTOS = 30
# A consulta por chave tem orcamento de ~9 min. Limitamos o lote automatico
# para ele terminar dentro da janela; as chaves mais antigas (updated_at asc)
# sao atualizadas primeiro, entao o proximo ciclo continua de onde parou.
MAX_NFE_EMITIDA_AUTO = 100
SP_TZ = ZoneInfo("America/Sao_Paulo")


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat()


def _mes_atual_sp() -> tuple[str, str]:
    hoje = datetime.now(SP_TZ).date()
    inicio = hoje.replace(day=1)
    if inicio.month == 12:
        fim = inicio.replace(year=inicio.year + 1, month=1, day=1)
    else:
        fim = inicio.replace(month=inicio.month + 1, day=1)
    fim = fim.fromordinal(fim.toordinal() - 1)
    return inicio.isoformat(), fim.isoformat()


def _digitos(valor: object) -> str:
    import re
    return re.sub(r"\D", "", str(valor or ""))


def _certificados_por_empresa(client) -> dict[str, str]:
    try:
        rows = (
            client.from_("company_certificates")
            .select("company_id, fingerprint_sha256")
            .execute()
            .data
            or []
        )
    except Exception:
        return {}
    mapa = {
        str(r.get("company_id")): str(r.get("fingerprint_sha256") or "")
        for r in rows
        if r.get("company_id")
    }
    # Fallback: matriz/filial (mesma raiz CNPJ) compartilha o mesmo A1.
    # Garante serialização por fingerprint mesmo quando a filial não tem registro próprio.
    try:
        empresas = client.from_("companies").select("id, cnpj").execute().data or []
    except Exception:
        return mapa
    raiz_para_fp: dict[str, str] = {}
    for emp in empresas:
        cid = str(emp.get("id") or "")
        fp = mapa.get(cid, "")
        raiz = _digitos(emp.get("cnpj"))[:8]
        if fp and len(raiz) == 8 and raiz not in raiz_para_fp:
            raiz_para_fp[raiz] = fp
    for emp in empresas:
        cid = str(emp.get("id") or "")
        if not cid or mapa.get(cid):
            continue
        raiz = _digitos(emp.get("cnpj"))[:8]
        fp = raiz_para_fp.get(raiz, "")
        if fp:
            mapa[cid] = fp
    return mapa


def _jobs_em_andamento(client) -> list[dict]:
    try:
        return (
            client.from_("document_sync_jobs")
            .select("id,company_id,document_type,status")
            .eq("status", "running")
            .execute()
            .data
            or []
        )
    except Exception:
        return []


def _encerrar_jobs_orfaos(client, agora: datetime | None = None) -> int:
    """Libera jobs `running` abandonados por reinício/queda do worker."""
    agora = agora or datetime.now(timezone.utc)
    limite = agora - timedelta(minutes=JOB_ORFAO_MINUTOS)
    try:
        rows = (
            client.from_("document_sync_jobs")
            .select("id,started_at,created_at")
            .eq("status", "running")
            .execute()
            .data
            or []
        )
    except Exception:
        return 0
    encerrados = 0
    for row in rows:
        ref = row.get("started_at") or row.get("created_at")
        if not ref:
            continue
        try:
            dt = datetime.fromisoformat(str(ref).replace("Z", "+00:00"))
        except ValueError:
            continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        if dt >= limite:
            continue
        try:
            atualizados = (
                client.from_("document_sync_jobs")
                .update({
                    "status": "failed",
                    "error_message": "Execução interrompida (worker reiniciado ou sem sinal).",
                    "finished_at": _agora(),
                })
                .eq("id", row["id"])
                .eq("status", "running")
                .execute()
                .data
                or []
            )
            if atualizados:
                encerrados += 1
        except Exception:
            logger.exception("falha ao encerrar job orfao %s", row.get("id"))
    return encerrados


def _bloqueado_por_certificado_compartilhado(
    job: dict, em_andamento: list[dict], certificados: dict[str, str]
) -> bool:
    """Serializa empresas da mesma certificado/fingerprint para evitar 656."""
    empresa = str(job.get("company_id") or "")
    tipo = str(job.get("document_type") or "")
    fingerprint = certificados.get(empresa, "")
    if not fingerprint:
        return False
    for ativo in em_andamento:
        if str(ativo.get("id") or "") == str(job.get("id") or ""):
            continue
        if str(ativo.get("document_type") or "") != tipo:
            continue
        if str(ativo.get("company_id") or "") == empresa:
            return True
        if certificados.get(str(ativo.get("company_id") or ""), "") == fingerprint:
            return True
    return False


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
    certificados = _certificados_por_empresa(client) if candidatos else {}
    em_andamento = _jobs_em_andamento(client) if candidatos else []
    for job in candidatos:
        tipo = str(job.get("document_type") or "")
        if _bloqueado_por_certificado_compartilhado(job, em_andamento, certificados):
            continue
        if tipo in {"nfe_recebida", "nfe_emitida", "nfce", "nfse"}:
            try:
                sefaz_throttle.check(str(job["company_id"]), tipo)
            except sefaz_throttle.ThrottleBlocked as e:
                # Para ciclo automático, não fica preso no mesmo passo: reseta para 1º após a pausa do ciclo.
                if str(job.get("reason") or "").startswith("auto_cycle"):
                    try:
                        client.from_("document_sync_jobs").update({
                            "status": "failed",
                            "error_message": f"SEFAZ bloqueada por throttle: {str(e)[:300]}",
                            "finished_at": _agora(),
                        }).eq("id", job["id"]).eq("status", "queued").execute()
                        _avancar_orquestracao_apos_job(client, job, {"status": "failed", "error_message": str(e)})
                    except Exception:
                        logger.exception("falha ao tratar throttle no job %s", job.get("id"))
                continue
        liberado = (
            client.from_("document_sync_jobs")
            .update({
                "status": "running",
                "started_at": _agora(),
                "attempts": int(job.get("attempts") or 0) + 1,
                "reason": str(job.get("reason") or "worker"),
            })
            .eq("id", job["id"])
            .eq("status", "queued")
            .execute()
            .data
        )
        if liberado:
            return liberado[0]
    return None


def _executar_nfe_recebida(job: dict, client) -> dict:
    empresa = str(job.get("company_id") or "")
    sefaz_throttle.reserve(empresa, "nfe_recebida")
    run = client.from_("nfe_download_runs").insert({
        "company_id": empresa,
        "user_id": job.get("requested_by") or job.get("owner_user_id"),
        "status": "executando",
        "nsu_ini": 0,
        "nsu_fim": 0,
        "log": "Execucao automatica (worker/agendamento).",
    }).execute().data
    if not run:
        return {"status": "failed", "error_message": "Nao foi possivel criar a execucao NF-e."}
    run_id = str(run[0]["id"])
    # Na busca automática de NF-e recebida, mantém o fluxo sem o corte de idade
    # aplicado às buscas manuais.
    nfe_runner.executar(run_id, aplicar_janela_emissao=False)
    reconc = None
    try:
        from app.services import nfe_reconciliacao_service
        reconc = nfe_reconciliacao_service.processar_pendencias(limit=20)
    except Exception:
        reconc = {"error": "reconciliacao_falhou"}
    resultado = {"run_id": run_id, "kind": "nfe_recebida", "reconciliacao": reconc}
    try:
        final = client.from_("nfe_download_runs").select("status,mensagem").eq("id", run_id).maybe_single().execute().data or {}
    except Exception:
        final = {}
    if isinstance(final, list):
        final = final[0] if final else {}
    status_final = str((final or {}).get("status") or "").lower()
    mensagem_final = str((final or {}).get("mensagem") or "")
    texto = mensagem_final.lower()
    if status_final in {"falhou", "com_erros"} and (
        "656" in texto or "consumo indevido" in texto or "limite da sefaz" in texto
    ):
        return {
            "status": "failed",
            "error_message": mensagem_final or "SEFAZ bloqueou a consulta (656).",
            "result": resultado,
        }
    return {"status": "completed", "result": resultado}


def _executar_nfce(job: dict, client) -> dict:
    empresa = str(job.get("company_id") or "")
    download_runner.marcar_interrompidas(empresa)
    em_andamento = (
        client.from_("download_runs")
        .select("id")
        .eq("company_id", empresa)
        .eq("status", "executando")
        .limit(1)
        .execute()
        .data
        or []
    )
    if em_andamento:
        return {"status": "completed", "result": {"skipped": True, "reason": "jǭ_em_andamento", "run_id": str(em_andamento[0]["id"])}}

    periodo_ini, periodo_fim = _mes_atual_sp()
    run = client.from_("download_runs").insert({
        "company_id": empresa,
        "user_id": job.get("requested_by") or job.get("owner_user_id"),
        "status": "executando",
        "periodo_ini": periodo_ini,
        "periodo_fim": periodo_fim,
        "log": "Execu��ǜo automǭtica (worker/agendamento) - mǦs atual.",
    }).execute().data
    if not run:
        return {"status": "failed", "error_message": "Nǜo foi poss��vel criar a execu��ǜo NFC-e."}
    sefaz_throttle.reserve(empresa, "nfce")
    download_runner.executar(str(run[0]["id"]))
    return {"status": "completed", "result": {"run_id": str(run[0]["id"]), "kind": "nfce", "periodo_ini": periodo_ini, "periodo_fim": periodo_fim}}


def _executar_nfe_emitida(job: dict, client) -> dict:
    """Atualiza situação/XML de chaves emitidas já conhecidas (sem descoberta automática)."""
    empresa = str(job.get("company_id") or "")
    # Coleta chaves já importadas/conhecidas, priorizando as atualizadas há
    # mais tempo. O lote cabe no orçamento de tempo do runner e o próximo
    # ciclo continua com as chaves seguintes.
    rows = (
        client.from_("nfe_emitidas_notes")
        .select("chave")
        .eq("company_id", empresa)
        .not_.is_("chave", "null")
        .order("updated_at", desc=False)
        .limit(MAX_NFE_EMITIDA_AUTO)
        .execute()
        .data
        or []
    )
    chaves = [str(r.get("chave") or "").strip() for r in rows if str(r.get("chave") or "").strip()]

    # Semeadura local (sem SEFAZ): aproveita chaves já indexadas como emitidas.
    try:
        idx_rows = (
            client.from_("document_index")
            .select("document_key")
            .eq("company_id", empresa)
            .eq("document_type", "nfe_emitida")
            .not_.is_("document_key", "null")
            .order("updated_at", desc=False)
            .limit(MAX_NFE_EMITIDA_AUTO)
            .execute()
            .data
            or []
        )
        chaves.extend([str(r.get("document_key") or "").strip() for r in idx_rows if str(r.get("document_key") or "").strip()])
    except Exception:
        pass

    # Semeadura local: NF-e recebida cujo emitente seja a própria empresa.
    try:
        comp = client.from_("companies").select("cnpj").eq("id", empresa).maybe_single().execute().data or {}
        cnpj_empresa = "".join([c for c in str(comp.get("cnpj") or "") if c.isdigit()])
        if cnpj_empresa:
            rec_rows = (
                client.from_("nfe_notes")
                .select("chave")
                .eq("company_id", empresa)
                .eq("emitente_cnpj", cnpj_empresa)
                .not_.is_("chave", "null")
                .order("updated_at", desc=False)
                .limit(MAX_NFE_EMITIDA_AUTO)
                .execute()
                .data
                or []
            )
            chaves.extend([str(r.get("chave") or "").strip() for r in rec_rows if str(r.get("chave") or "").strip()])
    except Exception:
        pass

    chaves = list(dict.fromkeys([c for c in chaves if len(c) == 44]))[:MAX_NFE_EMITIDA_AUTO]
    if not chaves:
        return {
            "status": "completed",
            "result": {
                "kind": "nfe_emitida",
                "skipped": True,
                "reason": "sem_chaves_importadas",
                "message": "Nenhuma NF-e emitida encontrada ainda. Quando houver notas emitidas no sistema, a atualização automática passa a usar essas chaves.",
            },
        }

    nfe_emitidas_runner.marcar_interrompidas(empresa)
    em_andamento = (
        client.from_("nfe_emitidas_runs")
        .select("id")
        .eq("company_id", empresa)
        .eq("status", "executando")
        .limit(1)
        .execute()
        .data
        or []
    )
    if em_andamento:
        return {"status": "completed", "result": {"skipped": True, "reason": "jǭ_em_andamento", "run_id": str(em_andamento[0]["id"])}}

    run = client.from_("nfe_emitidas_runs").insert({
        "company_id": empresa,
        "user_id": job.get("requested_by") or job.get("owner_user_id"),
        "status": "executando",
        "modo": "automatico",
        "origem": "automatico",
        "chaves": chaves,
        "total": len(chaves),
        "log": "Execução automática (worker/agendamento) - atualização das chaves conhecidas há mais tempo.",
    }).execute().data
    if not run:
        return {"status": "failed", "error_message": "Nǜo foi poss��vel criar a consulta de NF-e emitida."}
    sefaz_throttle.reserve(empresa, "nfe_emitida")
    nfe_emitidas_runner.executar(str(run[0]["id"]))
    return {"status": "completed", "result": {"run_id": str(run[0]["id"]), "kind": "nfe_emitida", "chaves": len(chaves)}}


def _executar_nfse(job: dict, client) -> dict:
    if not settings.nfse_enabled:
        return {
            "status": "failed",
            "error_message": "NFS-e automatica desabilitada. Habilite NFSE_ENABLED e valide o provedor/certificado.",
        }
    empresa = str(job.get("company_id") or "")
    nfse_runner.marcar_interrompidas(empresa)
    em_andamento = (
        client.from_("nfse_download_runs")
        .select("id")
        .eq("company_id", empresa)
        .eq("status", "executando")
        .limit(1)
        .execute()
        .data
        or []
    )
    if em_andamento:
        return {"status": "completed", "result": {"skipped": True, "reason": "ja_em_andamento", "run_id": str(em_andamento[0]["id"])}}

    run = client.from_("nfse_download_runs").insert({
        "company_id": empresa,
        "user_id": job.get("requested_by") or job.get("owner_user_id"),
        "status": "executando",
        "nsu_ini": 0,
        "nsu_fim": 0,
        "log": "Execucao automatica (worker/agendamento).",
    }).execute().data
    if not run:
        return {"status": "failed", "error_message": "Nao foi possivel criar a execucao NFS-e."}
    sefaz_throttle.reserve(empresa, "nfse")
    nfse_runner.executar(str(run[0]["id"]))
    return {"status": "completed", "result": {"run_id": str(run[0]["id"]), "kind": "nfse"}}


def _executar_job(job: dict, client=None) -> dict:
    client = client or get_supabase_admin()
    tipo = str(job.get("document_type") or "")
    # Segurança extra: jobs automáticos só rodam para empresa/config ativa.
    if str(job.get("reason") or "").startswith("auto_cycle"):
        owner_user_id = str(job.get("requested_by") or job.get("owner_user_id") or "")
        company_id = str(job.get("company_id") or "")
        if not _tem_orquestracao_ativa(client, owner_user_id, company_id):
            return {"status": "cancelled", "error_message": "Busca automática desativada para esta empresa."}
    if tipo == "nfe_recebida":
        return _executar_nfe_recebida(job, client)
    if tipo == "nfce":
        return _executar_nfce(job, client)
    if tipo == "nfe_emitida":
        return _executar_nfe_emitida(job, client)
    if tipo == "nfse":
        return _executar_nfse(job, client)
    return {"status": "failed", "error_message": f"Worker nao executa o tipo {tipo}."}


def _auto_sync_enabled() -> bool:
    if settings.auto_sync_enabled:
        return True
    try:
        return bool(system_settings.get_automation().get("auto_sync_enabled"))
    except Exception:
        return False


def _tem_orquestracao_ativa(client, owner_user_id: str, company_id: str) -> bool:
    if not owner_user_id or not company_id:
        return False
    try:
        from app.services import sync_orchestration
        cfg = sync_orchestration.get_config(client, owner_user_id=owner_user_id, company_id=company_id)
        return bool(cfg and cfg.get("enabled"))
    except Exception:
        return False


def _enqueue_due_orchestrations(client=None) -> int:
    """Enfileira o proximo tipo da fila sequencial quando o ciclo estiver devido."""
    client = client or get_supabase_admin()
    try:
        from app.services import sync_orchestration
    except Exception:
        return 0
    try:
        configs = sync_orchestration.list_enabled_configs_due(client, limit=50)
    except Exception:
        return 0

    enfileirados = 0
    for cfg in configs:
        company_id = str(cfg.get("company_id") or "")
        owner_user_id = str(cfg.get("owner_user_id") or "")
        if not company_id or not owner_user_id:
            continue
        try:
            recentes = (
                client.from_("document_sync_jobs")
                .select("id,status")
                .eq("company_id", company_id)
                .in_("status", ["queued", "running"])
                .limit(1)
                .execute()
                .data
                or []
            )
            if recentes:
                continue
        except Exception:
            pass

        active_types = sync_orchestration.enabled_types(cfg.get("type_preferences"))
        order = [
            doc_type
            for doc_type in sync_orchestration.normalize_priority_order(cfg.get("priority_order"))
            if doc_type in active_types
        ]
        if not order:
            continue
        idx = int(cfg.get("next_type_index") or 0)
        if idx < 0 or idx >= len(order):
            idx = 0
        doc_type = order[idx]
        mode = "completa"
        try:
            srows = (
                client.from_("document_sync_schedules")
                .select("mode")
                .eq("company_id", company_id)
                .eq("document_type", doc_type)
                .eq("owner_user_id", owner_user_id)
                .limit(1)
                .execute()
                .data
                or []
            )
            if srows and srows[0].get("mode") in {"completa", "resumo"}:
                mode = str(srows[0]["mode"])
        except Exception:
            pass
        if doc_type in {"nfce", "nfse"}:
            mode = "completa"
        try:
            client.from_("document_sync_jobs").insert({
                "company_id": company_id,
                "document_type": doc_type,
                "mode": mode,
                "status": "queued",
                "requested_by": owner_user_id,
                "reason": "auto_cycle",
            }).execute()
            enfileirados += 1
        except Exception:
            logger.exception("falha ao enfileirar orquestracao %s/%s", company_id, doc_type)
    return enfileirados


def _enqueue_due_schedules(client=None) -> int:
    """Reenfileira agendamentos habilitados a cada pausa do ciclo (legado, sem orquestracao)."""
    client = client or get_supabase_admin()
    try:
        schedules = (
            client.from_("document_sync_schedules")
            .select("id,company_id,document_type,mode,enabled,owner_user_id")
            .eq("enabled", True)
            .execute()
            .data
            or []
        )
    except Exception:
        return 0

    enfileirados = 0
    agora = datetime.now(timezone.utc)
    for s in schedules:
        company_id = str(s.get("company_id") or "")
        doc_type = str(s.get("document_type") or "")
        mode = str(s.get("mode") or "completa")
        owner_user_id = str(s.get("owner_user_id") or "")
        if not company_id or not doc_type:
            continue
        # Novo modelo: fila sequencial por config (nao enfileira todos os tipos em paralelo).
        if _tem_orquestracao_ativa(client, owner_user_id, company_id):
            continue
        try:
            recentes = (
                client.from_("document_sync_jobs")
                .select("id,status,created_at,finished_at")
                .eq("company_id", company_id)
                .eq("document_type", doc_type)
                .order("created_at", desc=True)
                .limit(1)
                .execute()
                .data
                or []
            )
        except Exception:
            recentes = []
        if recentes:
            r = recentes[0]
            status = str(r.get("status") or "")
            if status in {"queued", "running"}:
                continue
            ref = r.get("finished_at") or r.get("created_at")
            try:
                dt = datetime.fromisoformat(str(ref).replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                if (agora - dt).total_seconds() < sync_orchestration.CYCLE_PAUSE_HOURS * 3600:
                    continue
            except Exception:
                # sem data confiavel: nao reenfileira agressivamente
                continue
        try:
            client.from_("document_sync_jobs").insert({
                "company_id": company_id,
                "document_type": doc_type,
                "mode": mode,
                "status": "queued",
                "requested_by": s.get("owner_user_id"),
                "reason": "schedule_3h",
            }).execute()
            enfileirados += 1
        except Exception:
            logger.exception("falha ao enfileirar agendamento de 3h %s/%s", company_id, doc_type)
    return enfileirados


def _resultado_bloqueado_ou_falha(client, job: dict, desfecho: dict) -> tuple[bool, str]:
    """Detecta falha/bloqueio (inclui 656) para controle do ciclo sequencial."""
    status = str(desfecho.get("status") or "")
    if status == "failed":
        return True, str(desfecho.get("error_message") or "falha")
    result = desfecho.get("result") if isinstance(desfecho.get("result"), dict) else {}
    run_id = str(result.get("run_id") or "")
    tipo = str(job.get("document_type") or "")
    if not run_id:
        return False, ""
    table = {
        "nfe_recebida": "nfe_download_runs",
        "nfe_emitida": "nfe_emitidas_runs",
        "nfce": "download_runs",
        "nfse": "nfse_download_runs",
    }.get(tipo)
    if not table:
        return False, ""
    try:
        # select("*") porque nfe_download_runs nao tem coluna "cstat"; pedir a coluna
        # inexistente derrubava a consulta e o bloqueio passava como sucesso.
        row = client.from_(table).select("*").eq("id", run_id).maybe_single().execute().data or {}
    except Exception:
        row = {}
    if isinstance(row, list):
        row = row[0] if row else {}
    run_status = str(row.get("status") or "").lower()
    msg = str(row.get("mensagem") or row.get("error_message") or row.get("log") or "")
    cstat = str(row.get("cstat") or "")
    if run_status in {"erro", "failed", "falhou", "cancelado"}:
        return True, msg or run_status
    # 656 = consumo indevido / bloqueio temporario SEFAZ
    texto = f"{msg} {cstat}".lower()
    if cstat == "656" or "656" in texto or "consumo indevido" in texto or "limite da sefaz" in texto:
        return True, msg or "SEFAZ 656"
    return False, ""


def _avancar_orquestracao_apos_job(client, job: dict, desfecho: dict) -> None:
    reason = str(job.get("reason") or "")
    if not reason.startswith("auto_cycle"):
        return
    company_id = str(job.get("company_id") or "")
    owner_user_id = str(job.get("requested_by") or job.get("owner_user_id") or "")
    if not company_id or not owner_user_id:
        return
    try:
        from app.services import sync_orchestration
        cfg = sync_orchestration.get_config(client, owner_user_id=owner_user_id, company_id=company_id)
    except Exception:
        cfg = None
    if not cfg or not cfg.get("enabled"):
        return

    bloqueado, motivo = _resultado_bloqueado_ou_falha(client, job, desfecho)
    try:
        from app.services import sync_orchestration
        if bloqueado:
            # Falha/656 é isolado por tipo: os demais tipos continuam o ciclo.
            # O tipo com falha volta a ser tentado no próximo ciclo após a pausa.
            cfg = dict(cfg)
            cfg["last_error"] = motivo or "falha/bloqueio"
            cfg["last_blocked_reason"] = motivo or "falha/bloqueio"
            atualizado = sync_orchestration.mark_cycle_step_success(client, cfg)
            if atualizado.get("id"):
                client.from_("document_sync_configs").update({
                    "last_error": cfg["last_error"],
                    "last_blocked_reason": cfg["last_blocked_reason"],
                }).eq("id", atualizado["id"]).execute()
        else:
            sync_orchestration.mark_cycle_step_success(client, cfg)
    except Exception:
        logger.exception("falha ao avancar orquestracao %s", company_id)


_ULTIMA_RETENCAO_EM: datetime | None = None


def _rodar_rotinas_diarias(client) -> None:
    """Rotinas best-effort (retenção/avisos) no máximo 1x por dia."""
    global _ULTIMA_RETENCAO_EM
    agora = datetime.now(timezone.utc)
    if _ULTIMA_RETENCAO_EM and (agora - _ULTIMA_RETENCAO_EM).total_seconds() < 24 * 3600:
        return
    _ULTIMA_RETENCAO_EM = agora
    try:
        from app.services import retention_service
        retention_service.executar_limpeza(apply=True)
    except Exception:
        logger.exception("falha na rotina de retencao de XML")
    try:
        from app.services import retention_service
        retention_service.avisos_expurgo()
    except Exception:
        logger.exception("falha na rotina de avisos de retencao")


def executar_lote(max_jobs: int = MAX_JOBS_POR_CICLO, client=None, *, incluir_agendamentos: bool = False) -> int:
    """Executa ate ``max_jobs`` jobs; retorna quantos foram processados."""
    client = client or get_supabase_admin()
    _encerrar_jobs_orfaos(client)
    # Jobs enfileirados representam autorizacao/solicitacao explicita.
    # O agendador automatico roda quando a automacao global estiver ativa
    # ou quando explicitamente solicitado (loop).
    if incluir_agendamentos or _auto_sync_enabled():
        try:
            _enqueue_due_orchestrations(client)
        except Exception:
            logger.exception("falha ao avaliar orquestracao de busca automatica")
        try:
            _enqueue_due_schedules(client)
        except Exception:
            logger.exception("falha ao avaliar agendamentos de 3h")
        try:
            _rodar_rotinas_diarias(client)
        except Exception:
            logger.exception("falha nas rotinas diarias do worker")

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
        try:
            _avancar_orquestracao_apos_job(client, job, desfecho)
        except Exception:
            logger.exception("falha ao avancar orquestracao apos job %s", job.get("id"))
        # histórico automático
        try:
            from app.services import action_history_service
            status = str(desfecho.get("status") or "")
            tipo = str(job.get("document_type") or job.get("job_type") or "")
            company_id = job.get("company_id")
            company_name = None
            if company_id:
                try:
                    cres = client.table("companies").select("nome,razao_social").eq("id", company_id).limit(1).execute()
                    crow = (cres.data or [None])[0] or {}
                    company_name = crow.get("nome") or crow.get("razao_social")
                except Exception:
                    company_name = None
            labels = {
                "nfce": "Busca automática de NFC-e",
                "nfe_recebida": "Busca automática de NF-e recebida",
                "nfe_emitida": "Busca automática de NF-e emitida",
                "nfse": "Busca automática de NFS-e",
            }
            label = labels.get(tipo) or "Busca automática ativada 🙂"
            if company_name:
                label = f"{label} - {company_name}"
            result = "sucesso" if status in {"completed", "success", "succeeded"} else ("falha" if status == "failed" else "alerta")
            reason = desfecho.get("error_message")
            resumo = {k: v for k, v in desfecho.items() if k in ("documents_found","documents_new","documents_updated","total","imported","skipped","errors","message","status")}
            action_history_service.record_action(
                client,
                actor={"role": "sistema", "full_name": "Sistema"},
                action_code="BUSCA_AUTO_EXECUTADA",
                action_label=label,
                module="documentos",
                result=result,
                result_reason=str(reason)[:300] if reason else None,
                origin="automatica",
                company_id=str(company_id) if company_id else None,
                company_name=company_name,
                details={"resumo": resumo} if resumo else None,
            )
        except Exception:
            pass
        processados += 1
    return processados


def loop(intervalo: int = INTERVALO_POLL_SEGUNDOS) -> None:
    """Loop continuo; chamado pelo entrypoint do processo worker no Fly."""
    while True:
        try:
            executar_lote(incluir_agendamentos=True)
        except Exception:  # noqa: BLE001
            logger.exception("ciclo do worker falhou")
        time.sleep(intervalo)


if __name__ == "__main__":  # pragma: no cover - entrypoint manual
    logging.basicConfig(level=logging.INFO)
    loop()
