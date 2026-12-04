"""API do SPED Fiscal (EFD ICMS/IPI).

O módulo é isolado por empresa, desligado por padrão e não transmite nada
automaticamente. A geração produz um rascunho para validação/transmissão
manual no PVA oficial.
"""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import Response

from app.config import settings
from app.security import get_current_user
from app.services.access import allowed_company_ids
from app.services.supabase_client import get_supabase_admin
from app.sped import service
from app.sped.constants import FONTES, LAYOUT_ATUAL

router = APIRouter(prefix="/sped", tags=["sped"])

_TIPOS_RUN = {
    "normalizacao": "sped_normalization_runs",
    "auditoria": "sped_audit_runs",
    "geracao": "sped_generation_runs",
}


def _guard() -> None:
    if not settings.sped_enabled:
        raise HTTPException(
            status_code=501,
            detail="Módulo SPED desabilitado. Defina SPED_ENABLED=true na API.",
        )


def _acesso(company_id: str, user: dict, client) -> None:
    if not company_id:
        raise HTTPException(status_code=422, detail="Empresa não informada.")
    ids = allowed_company_ids(user, client)
    if ids is not None and company_id not in ids:
        raise HTTPException(status_code=403, detail="Sem acesso a esta empresa.")


def _company_from_payload(payload: dict, user: dict) -> tuple[str, object]:
    client = get_supabase_admin()
    company_id = str(payload.get("company_id") or "")
    _acesso(company_id, user, client)
    return company_id, client


def _tratar(exc: Exception) -> None:
    if isinstance(exc, LookupError):
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if isinstance(exc, ValueError):
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/config")
def config_sped(_user: dict = Depends(get_current_user)) -> dict:
    return {
        "habilitado": settings.sped_enabled,
        "captura_habilitada": settings.sped_capture_enabled,
        "layout_atual": LAYOUT_ATUAL,
        "fontes": FONTES,
        "transmissao": "manual_pva",
        "aviso": (
            "A geração é um rascunho. Valide no PVA oficial e transmita manualmente. "
            "Nenhum XML original é alterado."
        ),
    }


@router.get("/status")
def status_sped(
    company_id: str = Query(...),
    period: str = Query(...),
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    client = get_supabase_admin()
    _acesso(company_id, user, client)
    try:
        return service.get_status(company_id, period)
    except Exception as exc:  # noqa: BLE001
        _tratar(exc)
        raise


@router.get("/profile")
def obter_perfil(
    company_id: str = Query(...),
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    client = get_supabase_admin()
    _acesso(company_id, user, client)
    try:
        return service.get_profile(company_id, user.get("id"))
    except Exception as exc:  # noqa: BLE001
        _tratar(exc)
        raise


@router.put("/profile")
def salvar_perfil(payload: dict, user: dict = Depends(get_current_user)) -> dict:
    _guard()
    company_id, _client = _company_from_payload(payload, user)
    try:
        return service.save_profile(company_id, payload, user.get("id"))
    except Exception as exc:  # noqa: BLE001
        _tratar(exc)
        raise


@router.get("/documents")
def listar_documentos(
    company_id: str = Query(...),
    period: str = Query(...),
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    client = get_supabase_admin()
    _acesso(company_id, user, client)
    try:
        return {"items": service.list_documents(company_id, period)}
    except Exception as exc:  # noqa: BLE001
        _tratar(exc)
        raise


@router.get("/documents/{document_id}")
def detalhar_documento(
    document_id: str,
    company_id: str = Query(...),
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    client = get_supabase_admin()
    _acesso(company_id, user, client)
    try:
        return service.get_document(company_id, document_id)
    except Exception as exc:  # noqa: BLE001
        _tratar(exc)
        raise


@router.post("/normalize", status_code=201)
def iniciar_normalizacao(
    payload: dict,
    background_tasks: BackgroundTasks,
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    company_id, _client = _company_from_payload(payload, user)
    period = str(payload.get("period") or "")
    if not period:
        raise HTTPException(status_code=422, detail="Período não informado.")
    try:
        run = service.create_normalization_run(company_id, period, user.get("id"))
    except Exception as exc:  # noqa: BLE001
        _tratar(exc)
        raise
    background_tasks.add_task(service.normalize_run, str(run["id"]))
    return run


@router.post("/audit", status_code=201)
def iniciar_auditoria(
    payload: dict,
    background_tasks: BackgroundTasks,
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    company_id, _client = _company_from_payload(payload, user)
    period = str(payload.get("period") or "")
    if not period:
        raise HTTPException(status_code=422, detail="Período não informado.")
    try:
        run = service.create_audit_run(company_id, period, user.get("id"))
    except Exception as exc:  # noqa: BLE001
        _tratar(exc)
        raise
    background_tasks.add_task(service.audit_run, str(run["id"]))
    return run


@router.get("/audit")
def consultar_auditoria(
    company_id: str = Query(...),
    period: str = Query(...),
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    client = get_supabase_admin()
    _acesso(company_id, user, client)
    try:
        return service.get_audit(company_id, period)
    except Exception as exc:  # noqa: BLE001
        _tratar(exc)
        raise


@router.post("/findings/{finding_id}/resolve")
def resolver_achado(
    finding_id: str,
    payload: dict,
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    company_id, _client = _company_from_payload(payload, user)
    status = str(payload.get("status") or "")
    try:
        return service.resolve_finding(company_id, finding_id, status, user.get("id"))
    except Exception as exc:  # noqa: BLE001
        _tratar(exc)
        raise


@router.post("/generate", status_code=201)
def iniciar_geracao(
    payload: dict,
    background_tasks: BackgroundTasks,
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    company_id, _client = _company_from_payload(payload, user)
    period = str(payload.get("period") or "")
    if not period:
        raise HTTPException(status_code=422, detail="Período não informado.")
    try:
        run = service.create_generation_run(company_id, period, user.get("id"))
    except Exception as exc:  # noqa: BLE001
        _tratar(exc)
        raise
    background_tasks.add_task(service.generate_run, str(run["id"]))
    return run


@router.get("/runs/{tipo}/{run_id}")
def consultar_execucao(
    tipo: str,
    run_id: str,
    company_id: str = Query(...),
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    table = _TIPOS_RUN.get(tipo)
    if not table:
        raise HTTPException(status_code=422, detail="Tipo de execução inválido.")
    client = get_supabase_admin()
    _acesso(company_id, user, client)
    try:
        return service.get_run(company_id, table, run_id)
    except Exception as exc:  # noqa: BLE001
        _tratar(exc)
        raise


@router.get("/files")
def listar_arquivos(
    company_id: str = Query(...),
    period: str = Query(...),
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    client = get_supabase_admin()
    _acesso(company_id, user, client)
    try:
        return {"items": service.list_files(company_id, period)}
    except Exception as exc:  # noqa: BLE001
        _tratar(exc)
        raise


@router.get("/files/{file_id}/download")
def baixar_arquivo(
    file_id: str,
    company_id: str = Query(...),
    user: dict = Depends(get_current_user),
) -> Response:
    _guard()
    client = get_supabase_admin()
    _acesso(company_id, user, client)
    try:
        arquivo = service.get_file_content(company_id, file_id)
    except Exception as exc:  # noqa: BLE001
        _tratar(exc)
        raise
    nome = str(arquivo.get("filename") or f"EFD-{file_id}.txt")
    conteudo = str(arquivo.get("conteudo") or "").encode("iso-8859-1", errors="replace")
    return Response(
        content=conteudo,
        media_type="text/plain; charset=iso-8859-1",
        headers={"Content-Disposition": f'attachment; filename="{nome}"'},
    )


@router.post("/files/{file_id}/status")
def atualizar_status_arquivo(
    file_id: str,
    payload: dict,
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    company_id, _client = _company_from_payload(payload, user)
    status = str(payload.get("status") or "")
    try:
        return service.update_file_status(
            company_id,
            file_id,
            status,
            recibo=(str(payload.get("recibo")) if payload.get("recibo") else None),
            mensagem=(str(payload.get("mensagem")) if payload.get("mensagem") else None),
            user_id=user.get("id"),
        )
    except Exception as exc:  # noqa: BLE001
        _tratar(exc)
        raise


@router.post("/capture")
def capturar(
    payload: dict,
    user: dict = Depends(get_current_user),
) -> dict:
    """Ponto de entrada reservado para captura SEFAZ explícita.

    A captura automática continua desligada por padrão. Enquanto não houver
    autorização do contribuinte, use as abas NFC-e/NF-e já existentes e depois
    normalize os XMLs no SPED.
    """
    _guard()
    company_id, _client = _company_from_payload(payload, user)
    if not settings.sped_capture_enabled:
        raise HTTPException(
            status_code=501,
            detail=(
                "Captura SEFAZ do SPED desabilitada. Use as abas NFC-e/NF-e para "
                "baixar os XMLs e depois clique em Normalizar."
            ),
        )
    if payload.get("confirmar") is not True:
        raise HTTPException(
            status_code=422,
            detail=(
                "Confirmação explícita necessária. Envie confirmar=true somente "
                "após autorização para consultar a SEFAZ."
            ),
        )
    # A implementação da orquestração SEFAZ depende de autorização e do
    # mapeamento de NSU por empresa. Por segurança, não disparamos chamadas
    # automáticas nesta versão.
    raise HTTPException(
        status_code=501,
        detail=(
            "Orquestração de captura SEFAZ ainda não liberada. "
            "Normalize os XMLs já capturados pelas abas existentes."
        ),
    )
