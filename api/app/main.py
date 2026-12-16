"""Ponto de entrada da API MyXml."""

from __future__ import annotations

import logging
import os
import time

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import settings

# Carrega a raiz ICP-Brasil v10 antes de qualquer chamada à SEFAZ.
from app.services.sefaz_ssl import configure as configurar_ssl_sefaz

configurar_ssl_sefaz()

from app.routers import (
    auth,
    device,
    documents,
    download,
    history,
    empresas,
    health,
    jobs,
    licenses,
    notes,
    nfe,
    nfe_emitidas,
    nfse,
    profiles,
    tags,
)
from app.routers import sync
from app.routers import terms
from app.routers import fechamento
from app.routers import retention
from app.sped import router as sped_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("myxml")

if not settings.mock_mode and not (
    settings.cert_encryption_key or settings.cert_encryption_key_file
):
    raise RuntimeError(
        "CERT_ENCRYPTION_KEY é obrigatório quando MOCK_MODE=false. "
        "Use uma chave gerenciada (KMS/Vault) em produção."
    )

app = FastAPI(
    title="MyXml API",
    version="0.1.0",
    description="Camada de serviços da versão web — regras fiscais permanecem no backend.",
)


class _ErrorBoundaryMiddleware:
    """Devolve JSON 500 em vez de derrubar a conexão sem cabeçalhos CORS.

    Sem isso, uma exceção não tratada faz o navegador bloquear a resposta por
    falta de CORS e o frontend mostrar "Não foi possível conectar ao servidor".
    """

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        started = False

        async def send_wrapper(message) -> None:
            nonlocal started
            if message.get("type") == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            if started:
                raise
            logger.exception("Erro não tratado em %s %s", scope.get("method"), scope.get("path"))
            response = JSONResponse(
                status_code=500,
                content={"detail": "Erro interno do servidor. Tente novamente em instantes."},
            )
            await response(scope, receive, send)


# Registrado antes do CORS para ficar por dentro dele e herdar os cabeçalhos
# de acesso no navegador.
app.add_middleware(_ErrorBoundaryMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)

@app.middleware("http")
async def log_requests(request: Request, call_next):
    started = time.perf_counter()
    response = await call_next(request)
    elapsed = (time.perf_counter() - started) * 1000
    logger.info(
        "%s %s -> %s (%.0fms)",
        request.method,
        request.url.path,
        response.status_code,
        elapsed,
    )
    return response


app.include_router(health.router)
app.include_router(auth.router)
app.include_router(device.router)
app.include_router(licenses.router)
app.include_router(profiles.router)
app.include_router(notes.router)
app.include_router(download.router)
app.include_router(history.router)
app.include_router(empresas.router)
app.include_router(nfe.router)
app.include_router(nfe_emitidas.router)
app.include_router(nfse.router)
app.include_router(tags.router)
app.include_router(jobs.router)
app.include_router(sync.router)
app.include_router(documents.router)
app.include_router(fechamento.router)
app.include_router(retention.router)
app.include_router(sped_router.router)
app.include_router(terms.router)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Traduz erros de validação para mensagens amigáveis em pt-BR."""
    first = exc.errors()[0] if exc.errors() else None
    field = str(first.get("loc", ["campo"])[-1]) if first else "campo"
    message = f"O campo '{field}' está inválido. Confira e tente novamente."
    return JSONResponse(status_code=422, content={"detail": message})


import threading

_last_cert_alert = 0.0


@app.on_event("startup")
def _start_worker_thread() -> None:
    if settings.mock_mode:
        return

    def _loop() -> None:
        import time as _time
        from app.workers import sync_worker
        while True:
            try:
                sync_worker.executar_lote(incluir_agendamentos=True)
                from app.workers import tag_job_worker
                tag_job_worker.executar_lote()
                # alerta de vencimento de certificado (60/30/7 dias) - best effort
                global _last_cert_alert
                now = _time.time()
                if now - _last_cert_alert > 12 * 3600:
                    try:
                        from app.services import certificate_alert_service
                        certificate_alert_service.verificar_vencimentos()
                    except Exception:
                        logger.exception("alerta de vencimento de certificado falhou")
                    try:
                        from app.services import retention_service
                        retention_service.avisos_expurgo()
                    except Exception:
                        logger.exception("aviso de retencao falhou")
                    _last_cert_alert = now
                # reconciliacao NF-e pendencias (best effort)
                global _last_reconcile
                if now - getattr(_loop, '_last_reconcile', 0) > 30 * 60:
                    try:
                        from app.services import nfe_reconciliacao_service
                        nfe_reconciliacao_service.processar_pendencias(limit=10)
                    except Exception:
                        logger.exception("reconciliacao NF-e falhou")
                    try:
                        from app.services.supabase_client import get_supabase_admin
                        from app.services import action_history_service
                        sb = get_supabase_admin()
                        pend = sb.from_("nfe_pendencias").select("id", count="exact").eq("status","pendente").limit(1).execute()
                        pend_count = int(getattr(pend, 'count', 0) or 0)
                        if pend_count >= 10:
                            today = __import__('datetime').datetime.now(__import__('datetime').timezone.utc).date().isoformat()
                            ex = sb.from_("action_history").select("id").eq("action_code","NFE_PENDENCIAS_ACUMULADAS").gte("created_at", today+"T00:00:00+00:00").limit(1).execute().data or []
                            if not ex:
                                action_history_service.record_action(sb, actor={'role':'sistema','full_name':'Sistema'}, action_code='NFE_PENDENCIAS_ACUMULADAS', action_label=f'Pendencias NF-e acumuladas: {pend_count}', module='nfe', result='alerta', origin='automatica', details={'resumo': {'pendencias': pend_count}})
                        # bloqueio 656 ativo
                        blk = sb.from_("nfe_download_runs").select("id,mensagem,company_id").eq("status","bloqueado").limit(1).execute().data or []
                        if blk:
                            today = __import__('datetime').datetime.now(__import__('datetime').timezone.utc).date().isoformat()
                            ex2 = sb.from_("action_history").select("id").eq("action_code","NFE_BLOQUEIO_656").gte("created_at", today+"T00:00:00+00:00").limit(1).execute().data or []
                            if not ex2:
                                action_history_service.record_action(sb, actor={'role':'sistema','full_name':'Sistema'}, action_code='NFE_BLOQUEIO_656', action_label='NF-e bloqueada por consumo indevido (656)', module='nfe', result='alerta', origin='automatica', details={'resumo': {'company_id_masked': '***'+str((blk[0].get('company_id') or ''))[-4:]}})
                    except Exception:
                        logger.exception("alerta operacional NF-e falhou")
                    _loop._last_reconcile = now
            except Exception:
                logger.exception("worker automático falhou")
            _time.sleep(int(os.getenv("WORKER_POLL_SECONDS", "120")))

    threading.Thread(target=_loop, daemon=True, name="myxml-sync-worker").start()
