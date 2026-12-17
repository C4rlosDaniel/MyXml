from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.config import settings
from app.security import get_current_user
from app.services.access import allowed_company_ids
from app.services.certificate_access import authorizable_company_ids
from app.services import system_settings
from app.services.supabase_client import get_supabase_admin
from app.services import action_history_service
from app.services import sync_health, sync_orchestration

router = APIRouter(prefix="/sync", tags=["sync"])
DOC_TYPES = {"nfce", "nfe_recebida", "nfe_emitida", "nfse"}


def _normalizar_tipos(payload: object, priority_order: list[str]) -> list[dict]:
    if payload is None:
        return sync_orchestration.type_preferences_for(priority_order, priority_order)
    if not isinstance(payload, list):
        raise HTTPException(status_code=422, detail="Tipos de nota inválidos.")
    seen_types: set[str] = set()
    for item in payload:
        if not isinstance(item, dict):
            raise HTTPException(status_code=422, detail="Cada tipo de nota deve ser um objeto.")
        doc_type = str(item.get("type") or "").strip()
        if doc_type not in DOC_TYPES:
            raise HTTPException(status_code=422, detail="Tipo de nota inválido.")
        if doc_type in seen_types:
            raise HTTPException(status_code=422, detail="Tipos de nota duplicados.")
        seen_types.add(doc_type)
        if "enabled" in item and not isinstance(item["enabled"], bool):
            raise HTTPException(status_code=422, detail="enabled deve ser booleano.")
        if "position" in item:
            try:
                if int(item["position"]) < 0:
                    raise ValueError
            except (TypeError, ValueError):
                raise HTTPException(status_code=422, detail="position deve ser um inteiro válido.")
    preferences = sync_orchestration.normalize_type_preferences(payload)
    active = [
        item["type"] for item in sorted(preferences, key=lambda item: item["position"])
        if item["enabled"]
    ]
    if not active:
        raise HTTPException(status_code=422, detail="Selecione pelo menos um tipo de nota.")
    return sync_orchestration.type_preferences_for(priority_order, active)


def _guard() -> None:
    if settings.mock_mode:
        raise HTTPException(status_code=501, detail="Configure o Supabase para usar este endpoint.")


def _acesso_empresa(company_id: str, user: dict, client) -> None:
    ids = allowed_company_ids(user, client)
    if ids is not None and company_id not in ids:
        raise HTTPException(status_code=403, detail="Sem acesso a esta empresa.")


def _exige_autorizacao_certificado(company_id: str, user: dict, client) -> set[str] | None:
    """Somente o dono do certificado ou quem ele compartilhou pode autorizar a busca automatica.

    ADM pode autorizar para operar a plataforma, sem alterar a regra de
    compartilhamento entre Gestor/Contador. Retorna None para ADM com acesso global.
    """
    if str(user.get("role") or "").lower() == "admin":
        ids = allowed_company_ids(user, client)
        if ids is None:
            return None
        permitidos = {str(cid) for cid in ids}
        if str(company_id) not in permitidos:
            raise HTTPException(status_code=403, detail="Sem acesso a esta empresa.")
        return permitidos
    permitidos = authorizable_company_ids(user, client)
    if str(company_id) not in permitidos:
        raise HTTPException(
            status_code=403,
            detail=(
                "Somente o perfil que cadastrou o certificado ou os perfis com quem "
                "ele foi compartilhado podem autorizar a busca automatica."
            ),
        )
    return permitidos


@router.get("/schedules")
def list_schedules(company_id: str = Query(..., min_length=1), user: dict = Depends(get_current_user)) -> dict:
    _guard()
    client = get_supabase_admin()
    _acesso_empresa(company_id, user, client)
    rows = (
        client.from_("document_sync_schedules")
        .select("*")
        .eq("company_id", company_id)
        .order("created_at", desc=True)
        .execute()
        .data or []
    )
    return {"items": rows}


@router.post("/schedules")
def create_schedule(payload: dict, user: dict = Depends(get_current_user)) -> dict:
    _guard()
    client = get_supabase_admin()
    company_id = str(payload.get("company_id") or "").strip()
    if not company_id:
        raise HTTPException(status_code=422, detail="Empresa não informada.")
    _acesso_empresa(company_id, user, client)
    _exige_autorizacao_certificado(company_id, user, client)
    doc_type = str(payload.get("document_type") or "").strip()
    if doc_type not in DOC_TYPES:
        raise HTTPException(status_code=422, detail="Tipo de documento inválido.")
    mode = str(payload.get("mode") or "completa").strip()
    if mode not in {"completa", "resumo"}:
        raise HTTPException(status_code=422, detail="Modo inválido.")
    row = {
        "company_id": company_id,
        "owner_user_id": user.get("id"),
        "scope": "company",
        "document_type": doc_type,
        "mode": mode,
        "enabled": bool(payload.get("enabled", True)),
        "run_at_time": str(payload.get("run_at_time") or "06:00:00"),
        "timezone": str(payload.get("timezone") or "America/Sao_Paulo"),
    }
    res = client.from_("document_sync_schedules").insert(row).execute()
    return {"item": (res.data or [row])[0]}


@router.post("/jobs")
def enqueue_job(payload: dict, request: Request, user: dict = Depends(get_current_user)) -> dict:
    _guard()
    client = get_supabase_admin()
    company_id = str(payload.get("company_id") or "").strip()
    if not company_id:
        raise HTTPException(status_code=422, detail="Empresa não informada.")
    _acesso_empresa(company_id, user, client)
    doc_type = str(payload.get("document_type") or "").strip()
    if doc_type not in DOC_TYPES:
        raise HTTPException(status_code=422, detail="Tipo de documento inválido.")
    mode = str(payload.get("mode") or "completa").strip()
    if mode not in {"completa", "resumo"}:
        raise HTTPException(status_code=422, detail="Modo inválido.")
    row = {
        "company_id": company_id,
        "document_type": doc_type,
        "mode": mode,
        "status": "queued",
        "requested_by": user.get("id"),
        "reason": str(payload.get("reason") or "manual"),
    }
    res = client.from_("document_sync_jobs").insert(row).execute()
    try:
        action_history_service.record_action(
            client,
            actor=user,
            action_code='BUSCA_MANUAL_INICIADA',
            action_label=f'Iniciou busca manual ({doc_type})',
            module='documentos',
            result='sucesso',
            origin='manual',
            company_id=company_id,
            details={'resumo': {'document_type': doc_type, 'mode': mode, 'reason': row['reason']}},
            request=request,
        )
    except Exception:
        pass
    return {"item": (res.data or [row])[0]}


@router.get("/jobs")
def list_jobs(company_id: str = Query(..., min_length=1), user: dict = Depends(get_current_user)) -> dict:
    _guard()
    client = get_supabase_admin()
    _acesso_empresa(company_id, user, client)
    rows = (
        client.from_("document_sync_jobs")
        .select("*")
        .eq("company_id", company_id)
        .order("created_at", desc=True)
        .limit(100)
        .execute()
        .data or []
    )
    return {"items": rows}


def _enqueue_immediate(company_id: str, document_type: str, mode: str, requested_by: str | None, reason: str, client) -> dict | None:
    existing = (
        client.from_("document_sync_jobs")
        .select("id,status")
        .eq("company_id", company_id)
        .eq("document_type", document_type)
        .in_("status", ["queued", "running"])
        .limit(1)
        .execute()
        .data
        or []
    )
    if existing:
        return existing[0]
    row = {
        "company_id": company_id,
        "document_type": document_type,
        "mode": mode,
        "status": "queued",
        "requested_by": requested_by,
        "reason": reason,
    }
    res = client.from_("document_sync_jobs").insert(row).execute()
    return (res.data or [None])[0]


def _kick_worker() -> None:
    def _run():
        try:
            from app.workers import sync_worker

            sync_worker.executar_lote()
        except Exception:
            return

    threading.Thread(target=_run, daemon=True, name="myxml-sync-kick").start()


def _enqueue_enabled_schedules(client, *, requested_by: str | None = None, reason: str = "config_enabled") -> int:
    rows = (
        client.from_("document_sync_schedules")
        .select("company_id, document_type, mode, enabled")
        .eq("enabled", True)
        .execute()
        .data
        or []
    )
    count = 0
    for r in rows:
        company_id = str(r.get("company_id") or "")
        doc_type = str(r.get("document_type") or "")
        if not company_id or doc_type not in DOC_TYPES:
            continue
        mode = str(r.get("mode") or "completa")
        if mode not in {"completa", "resumo"}:
            mode = "completa"
        if _enqueue_immediate(company_id, doc_type, mode, requested_by, reason, client):
            count += 1
    return count


def _horario_automatico(indice: int) -> str:
    # Horário automático, escalonado (janela livre); o throttle real decide a liberação.
    base = datetime(2000, 1, 1, 3, 0, tzinfo=timezone.utc) + timedelta(minutes=10 * indice)
    return base.strftime('%H:%M:%S')


def _empresas_mesmo_certificado(company_id: str, user: dict, client) -> list[str]:
    cert = (
        client.from_('company_certificates')
        .select('fingerprint_sha256')
        .eq('company_id', company_id)
        .maybe_single()
        .execute()
        .data
    )
    ids_permitidos = allowed_company_ids(user, client)
    fingerprint = (cert or {}).get('fingerprint_sha256')
    if fingerprint:
        rows = (
            client.from_('company_certificates')
            .select('company_id')
            .eq('fingerprint_sha256', fingerprint)
            .execute()
            .data or []
        )
        empresas = [str(r['company_id']) for r in rows if r.get('company_id')]
    else:
        # Sem fingerprint (legado): agenda somente a empresa selecionada.
        empresas = [company_id]
    if ids_permitidos is not None:
        empresas = [e for e in empresas if e in ids_permitidos]
    # inclui a empresa selecionada se acessível
    if company_id not in empresas and (ids_permitidos is None or company_id in ids_permitidos):
        empresas.insert(0, company_id)
    return list(dict.fromkeys(empresas))


@router.get('/schedules/group')
def get_schedule_group(
    company_id: str = Query(..., min_length=1),
    document_type: str = Query(..., min_length=1),
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    client = get_supabase_admin()
    _acesso_empresa(company_id, user, client)
    if document_type not in DOC_TYPES:
        raise HTTPException(status_code=422, detail='Tipo de documento inválido.')
    empresas = _empresas_mesmo_certificado(company_id, user, client)
    rows = (
        client.from_('document_sync_schedules')
        .select('*')
        .eq('document_type', document_type)
        .in_('company_id', empresas)
        .execute()
        .data or []
    )
    meu = [r for r in rows if str(r.get('owner_user_id') or '') == str(user.get('id') or '')]
    atual = next((r for r in meu if str(r.get('company_id')) == company_id), None)
    if atual is None and meu:
        atual = meu[0]
    return {
        'company_id': company_id,
        'document_type': document_type,
        'companies_count': len(empresas),
        'schedule': atual,
        'enabled_count': sum(1 for r in rows if r.get('enabled')),
    }


@router.post('/schedules/bulk')
def upsert_schedule_bulk(payload: dict, user: dict = Depends(get_current_user)) -> dict:
    _guard()
    client = get_supabase_admin()
    company_id = str(payload.get('company_id') or '').strip()
    if not company_id:
        raise HTTPException(status_code=422, detail='Empresa não informada.')
    _acesso_empresa(company_id, user, client)
    permitidos = _exige_autorizacao_certificado(company_id, user, client)
    doc_type = str(payload.get('document_type') or '').strip()
    if doc_type not in DOC_TYPES:
        raise HTTPException(status_code=422, detail='Tipo de documento inválido.')
    mode = str(payload.get('mode') or 'completa').strip()
    if mode not in {'completa', 'resumo'}:
        raise HTTPException(status_code=422, detail='Modo inválido.')
    if doc_type in {'nfce', 'nfse'} and mode == 'resumo':
        raise HTTPException(status_code=422, detail='Consulta Resumo não se aplica a este tipo.')
    if mode == 'completa' and doc_type == 'nfe_recebida' and settings.manifestacao_enabled:
        consent = payload.get('manifestacao_consent')
        if not consent or not consent.get('accepted'):
            raise HTTPException(status_code=422, detail='Consentimento obrigatório para Ciência automática.')

    # O perfil seleciona quais certificados (fingerprints) terão busca automática.
    fingerprints = payload.get('fingerprints_sha256')
    if isinstance(fingerprints, str):
        fingerprints = [fingerprints]
    fingerprints = [str(f).strip() for f in (fingerprints or []) if str(f).strip()]

    empresas_alvo: list[str] = []
    if fingerprints:
        rows = (
            client.from_('company_certificates')
            .select('company_id, fingerprint_sha256')
            .in_('fingerprint_sha256', fingerprints)
            .execute()
            .data or []
        )
        for r in rows:
            cid = str(r.get('company_id') or '')
            if cid and (permitidos is None or cid in permitidos):
                empresas_alvo.append(cid)
    else:
        # Sem certificados selecionados: nada é autorizado.
        empresas_alvo = []

    empresas_alvo = list(dict.fromkeys(empresas_alvo))
    salvos = []
    for idx, emp in enumerate(empresas_alvo):
        existente = (
            client.from_('document_sync_schedules')
            .select('id')
            .eq('company_id', emp)
            .eq('document_type', doc_type)
            .eq('owner_user_id', user.get('id'))
            .limit(1)
            .execute()
            .data or []
        )
        row = {
            'company_id': emp,
            'owner_user_id': user.get('id'),
            'scope': 'company',
            'document_type': doc_type,
            'mode': mode,
            'enabled': True,
            'run_at_time': _horario_automatico(idx),
            'timezone': 'America/Sao_Paulo',
            'pause_reason': None,
        }
        if existente:
            res = client.from_('document_sync_schedules').update(row).eq('id', existente[0]['id']).execute()
        else:
            res = client.from_('document_sync_schedules').insert(row).execute()
        if res.data:
            salvos.extend(res.data)
    return {'items': salvos, 'companies_count': len(empresas_alvo)}



@router.get('/certificates')
def list_user_certificates(user: dict = Depends(get_current_user)) -> dict:
    """Lista certificados que o perfil pode autorizar/gerenciar na busca automática."""
    _guard()
    client = get_supabase_admin()
    ids = sorted(authorizable_company_ids(user, client))
    if not ids:
        return {'certificates': []}
    rows = (
        client.from_('company_certificates')
        .select('company_id, cnpj, razao_social, fingerprint_sha256, valido_ate')
        .in_('company_id', ids)
        .execute()
        .data or []
    )
    # Garante fingerprint mesmo para registros legados sem o campo preenchido
    for r in rows:
        if not r.get('fingerprint_sha256'):
            r['fingerprint_sha256'] = r.get('fingerprint_sha256') or r.get('company_id') or ''
    # Anexa nome de exibição (nome_exibicao) da empresa em Cadastros
    company_ids = [str(r.get('company_id')) for r in rows if r.get('company_id')]
    if company_ids:
        empresas = (
            client.from_('companies')
            .select('id, nome_exibicao, razao_social')
            .in_('id', company_ids)
            .execute()
            .data or []
        )
        nome_por_id = {str(e.get('id')): (e.get('nome_exibicao') or e.get('razao_social') or '') for e in empresas}
        for r in rows:
            r['nome_exibicao'] = nome_por_id.get(str(r.get('company_id')), '') or r.get('razao_social') or ''
    return {'certificates': rows}


@router.get('/authorized-certificates')
def list_authorized_certificates(user: dict = Depends(get_current_user)) -> dict:
    """Lista somente certificados do perfil que já estão autorizados para busca automática (schedule enabled)."""
    _guard()
    client = get_supabase_admin()
    ids = allowed_company_ids(user, client)
    sched_q = client.from_('document_sync_schedules').select('company_id').eq('enabled', True)
    if user.get('id'):
        sched_q = sched_q.eq('owner_user_id', user.get('id'))
    scheds = sched_q.execute().data or []
    company_ids = list(dict.fromkeys(str(s.get('company_id')) for s in scheds if s.get('company_id')))
    if not company_ids:
        return {'certificates': []}
    if ids is not None:
        company_ids = [c for c in company_ids if c in ids]
    if not company_ids:
        return {'certificates': []}
    rows = (
        client.from_('company_certificates')
        .select('company_id, cnpj, razao_social, fingerprint_sha256, valido_ate')
        .in_('company_id', company_ids)
        .execute()
        .data or []
    )
    for r in rows:
        if not r.get('fingerprint_sha256'):
            r['fingerprint_sha256'] = r.get('fingerprint_sha256') or r.get('company_id') or ''
    empresas = (
        client.from_('companies')
        .select('id, nome_exibicao, razao_social')
        .in_('id', [str(r.get('company_id')) for r in rows if r.get('company_id')])
        .execute()
        .data or []
    )
    nome_por_id = {str(e.get('id')): (e.get('nome_exibicao') or e.get('razao_social') or '') for e in empresas}
    for r in rows:
        r['nome_exibicao'] = nome_por_id.get(str(r.get('company_id')), '') or r.get('razao_social') or ''
    return {'certificates': rows}


@router.post('/authorize')
def authorize_automatic_search(payload: dict, request: Request, user: dict = Depends(get_current_user)) -> dict:
    """Autorizacao do usuario: configura busca automatica sequencial por prioridade."""
    _guard()
    client = get_supabase_admin()
    company_id = str(payload.get('company_id') or '').strip()
    if not company_id:
        raise HTTPException(status_code=422, detail='Empresa nao informada.')
    _acesso_empresa(company_id, user, client)
    permitidos = _exige_autorizacao_certificado(company_id, user, client)

    consent = payload.get('consent')
    consent_accepted = bool(consent is True or (isinstance(consent, dict) and consent.get('accepted')))
    if not consent_accepted:
        raise HTTPException(status_code=422, detail='Consentimento obrigatorio para ativar a busca automatica.')

    priority_order = sync_orchestration.normalize_priority_order(payload.get('priority_order'))
    type_preferences = _normalizar_tipos(payload.get("types"), priority_order)
    priority_order = [
        doc_type for doc_type in priority_order
        if doc_type in sync_orchestration.enabled_types(type_preferences)
    ]
    mode_default = str(payload.get('mode') or 'completa').strip() or 'completa'
    if mode_default not in {'completa', 'resumo'}:
        mode_default = 'completa'

    fingerprints = payload.get('fingerprints_sha256')
    if isinstance(fingerprints, str):
        fingerprints = [fingerprints]
    fingerprints = [str(f).strip() for f in (fingerprints or []) if str(f).strip()]

    empresas_alvo: list[str] = []
    if fingerprints:
        rows = (
            client.from_('company_certificates')
            .select('company_id, fingerprint_sha256')
            .in_('fingerprint_sha256', fingerprints)
            .execute()
            .data or []
        )
        for r in rows:
            cid = str(r.get('company_id') or '')
            if cid and (permitidos is None or cid in permitidos):
                empresas_alvo.append(cid)
        if not empresas_alvo:
            fps_set = set(fingerprints)
            comp_rows = (
                client.from_('company_certificates')
                .select('company_id, fingerprint_sha256')
                .in_('company_id', fps_set | {company_id})
                .execute()
                .data or []
            )
            for r in comp_rows:
                cid = str(r.get('company_id') or '')
                if not cid:
                    continue
                real_fp = r.get('fingerprint_sha256')
                if (cid in fps_set or (real_fp and str(real_fp) in fps_set)) and (permitidos is None or cid in permitidos):
                    empresas_alvo.append(cid)
        if not empresas_alvo and (permitidos is None or company_id in permitidos):
            empresas_alvo.append(company_id)
    else:
        empresas_alvo = []

    empresas_alvo = list(dict.fromkeys(empresas_alvo))

    salvos = []
    enfileirados = 0
    now_iso = sync_orchestration.now_utc().isoformat()
    for emp in empresas_alvo:
        sync_orchestration.upsert_config(
            client,
            owner_user_id=str(user.get('id') or ''),
            company_id=emp,
            payload={
                'enabled': True,
                'priority_order': priority_order,
                'type_preferences': type_preferences,
                'next_type_index': 0,
                'next_run_at': now_iso,
                'cycle_started_at': now_iso,
                'last_error': None,
                'last_blocked_reason': None,
                'consent_at': now_iso,
                'consent_version': sync_orchestration.CONSENT_VERSION,
                'consent_text': sync_orchestration.consent_text(),
                # A Ciência automática acompanha a habilitação global.
                'manifestacao_ciencia_auto': True,
            },
        )

        for idx, doc_type in enumerate(priority_order):
            mode = 'completa' if doc_type in {'nfce', 'nfse'} else mode_default
            existente = (
                client.from_('document_sync_schedules')
                .select('id')
                .eq('company_id', emp)
                .eq('document_type', doc_type)
                .eq('owner_user_id', user.get('id'))
                .limit(1)
                .execute()
                .data or []
            )
            row = {
                'company_id': emp,
                'owner_user_id': user.get('id'),
                'scope': 'company',
                'document_type': doc_type,
                'mode': mode,
                'enabled': True,
                'run_at_time': _horario_automatico(idx),
                'timezone': 'America/Sao_Paulo',
                'pause_reason': None,
            }
            if existente:
                res = client.from_('document_sync_schedules').update(row).eq('id', existente[0]['id']).execute()
            else:
                res = client.from_('document_sync_schedules').insert(row).execute()
            if res.data:
                salvos.extend(res.data)

        first_type = priority_order[0]
        first_mode = 'completa' if first_type in {'nfce', 'nfse'} else mode_default
        if _enqueue_immediate(emp, first_type, first_mode, user.get('id'), 'auto_cycle', client):
            enfileirados += 1

    if enfileirados:
        _kick_worker()
    try:
        action_history_service.record_action(
            client,
            actor=user,
            action_code='BUSCA_AUTO_ATIVADA',
            action_label=f'Ativou busca automatica para {len(empresas_alvo)} empresa(s)',
            module='documentos',
            result='sucesso',
            origin='manual',
            company_id=company_id,
            details={'resumo': {
                'empresas': len(empresas_alvo),
                'tipos': priority_order,
                'enfileirados': enfileirados,
                'intervalo_minutos_entre_tipos': sync_orchestration.GAP_MINUTES,
                'pausa_ciclo_horas': sync_orchestration.CYCLE_PAUSE_HOURS,
            }},
            request=request,
        )
    except Exception:
        pass
    return {
        'ok': True,
        'companies_count': len(empresas_alvo),
        'document_types': priority_order,
        'types': type_preferences,
        'enqueued_count': enfileirados,
        'interval_minutes_between_types': sync_orchestration.GAP_MINUTES,
        'cycle_pause_hours': sync_orchestration.CYCLE_PAUSE_HOURS,
        'items': salvos,
        'consent_version': sync_orchestration.CONSENT_VERSION,
    }


@router.get('/automation')
def get_automation_config(company_id: str = Query(..., min_length=1), user: dict = Depends(get_current_user)) -> dict:
    _guard()
    client = get_supabase_admin()
    _acesso_empresa(company_id, user, client)
    cfg = sync_orchestration.get_config(client, owner_user_id=str(user.get('id') or ''), company_id=company_id)
    preferences = sync_orchestration.normalize_type_preferences((cfg or {}).get("type_preferences"))
    active_order = [
        doc_type for doc_type in sync_orchestration.normalize_priority_order((cfg or {}).get("priority_order"))
        if doc_type in sync_orchestration.enabled_types(preferences)
    ]
    jobs = (
        client.from_("document_sync_jobs")
        .select("document_type,status,reason,error_message,created_at,finished_at")
        .eq("company_id", company_id)
        .order("created_at", desc=True)
        .limit(40)
        .execute()
        .data or []
    )
    return {
        'company_id': company_id,
        'config': {
            'enabled': bool((cfg or {}).get('enabled')),
            'priority_order': active_order,
            'types': preferences,
            'next_type_index': int((cfg or {}).get('next_type_index') or 0),
            'next_run_at': (cfg or {}).get('next_run_at'),
            'last_cycle_completed_at': (cfg or {}).get('last_cycle_completed_at'),
            'last_error': (cfg or {}).get('last_error'),
            'last_blocked_reason': (cfg or {}).get('last_blocked_reason'),
            'consent_at': (cfg or {}).get('consent_at'),
            'consent_version': (cfg or {}).get('consent_version'),
            'manifestacao_ciencia_auto': bool((cfg or {}).get('manifestacao_ciencia_auto')),
            'jobs': jobs,
        },
        'defaults': {
            'priority_order': sync_orchestration.DEFAULT_ORDER,
            'interval_minutes_between_types': sync_orchestration.GAP_MINUTES,
            'cycle_pause_hours': sync_orchestration.CYCLE_PAUSE_HOURS,
            'consent_version': sync_orchestration.CONSENT_VERSION,
            'consent_text': sync_orchestration.consent_text(),
        },
    }


@router.get('/health')
def get_sync_health(
    company_id: str = Query(..., min_length=1),
    user: dict = Depends(get_current_user),
) -> dict:
    """Saúde da busca automática por empresa/tipo com próxima ação recomendada."""
    _guard()
    client = get_supabase_admin()
    _acesso_empresa(company_id, user, client)
    return sync_health.load_health(
        client,
        company_id=company_id,
        owner_user_id=str(user.get('id') or ''),
        user=user,
    )


@router.put('/automation')
def update_automation_config(payload: dict, request: Request, user: dict = Depends(get_current_user)) -> dict:
    _guard()
    company_id = str(payload.get('company_id') or '').strip()
    if not company_id:
        raise HTTPException(status_code=422, detail='company_id obrigatorio')
    client = get_supabase_admin()
    _acesso_empresa(company_id, user, client)
    permitidos = _exige_autorizacao_certificado(company_id, user, client)
    priority_order = sync_orchestration.normalize_priority_order(payload.get('priority_order'))
    type_preferences = _normalizar_tipos(payload.get("types"), priority_order)
    priority_order = [
        doc_type for doc_type in priority_order
        if doc_type in sync_orchestration.enabled_types(type_preferences)
    ]
    atualizadas = 0
    aplicacao = 'imediata'
    for cid in _empresas_mesmo_certificado(company_id, user, client):
        if cid not in permitidos:
            continue
        cfg = (
            client.from_('document_sync_configs')
            .select('*')
            .eq('company_id', cid)
            .eq('owner_user_id', user.get('id'))
            .limit(1)
            .execute()
            .data
            or [None]
        )[0]
        if not cfg:
            sync_orchestration.upsert_config(
                client,
                owner_user_id=str(user.get('id') or ''),
                company_id=cid,
                payload={
                    'enabled': False,
                    'priority_order': priority_order,
                    'type_preferences': type_preferences,
                    'next_type_index': 0,
                    'next_run_at': None,
                },
            )
            atualizadas += 1
            continue
        old_idx = int(cfg.get('next_type_index') or 0)
        mid_cycle = old_idx > 0
        update_payload = {
            'type_preferences': type_preferences,
            'priority_order': priority_order,
            'updated_at': datetime.now(timezone.utc).isoformat(),
        }
        if mid_cycle:
            # Mantem o ciclo atual intacto; aplica a nova ordem apenas no proximo ciclo completo.
            update_payload['pending_priority_order'] = priority_order
            aplicacao = 'proximo_ciclo'
        else:
            update_payload['priority_order'] = priority_order
            update_payload['pending_priority_order'] = None
            update_payload['next_type_index'] = 0
            aplicacao = 'imediata'
        try:
            client.from_('document_sync_configs').update(update_payload).eq('id', cfg['id']).execute()
        except Exception:
            if 'pending_priority_order' in update_payload:
                # Compatibilidade: migration 0043 pode nao estar aplicada ainda.
                fallback = {
                    'priority_order': priority_order,
                    'updated_at': update_payload['updated_at'],
                }
                if mid_cycle:
                    old_order = sync_orchestration.normalize_priority_order(cfg.get('priority_order'))
                    current_type = old_order[old_idx] if 0 <= old_idx < len(old_order) else old_order[0]
                    fallback['next_type_index'] = priority_order.index(current_type) if current_type in priority_order else 0
                    aplicacao = 'imediata'
                else:
                    fallback['next_type_index'] = 0
                client.from_('document_sync_configs').update(fallback).eq('id', cfg['id']).execute()
            else:
                raise
        atualizadas += 1
    try:
        action_history_service.record_action(
            client,
            actor=user,
            action_code='BUSCA_AUTO_PREFERENCIAS_ATUALIZADAS',
            action_label='Atualizou tipos e ordem da busca automática',
            module='documentos',
            result='sucesso',
            origin='manual',
            company_id=company_id,
            details={'resumo': {'tipos': priority_order, 'types': type_preferences, 'aplicacao': aplicacao}},
            request=request,
        )
    except Exception:
        pass
    return {
        'ok': True,
        'company_id': company_id,
        'priority_order': priority_order,
        'updated': atualizadas,
        'aplicacao': aplicacao,
        'types': type_preferences,
    }


@router.delete('/authorize')
def revoke_automatic_search(
    request: Request,
    company_id: str = Query(..., min_length=1),
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    client = get_supabase_admin()
    _acesso_empresa(company_id, user, client)
    empresas = _empresas_mesmo_certificado(company_id, user, client)
    q = client.from_('document_sync_schedules').update({'enabled': False, 'pause_reason': 'Autorizacao revogada pelo usuario'}).in_('company_id', empresas)
    if user.get('id'):
        q = q.eq('owner_user_id', user.get('id'))
    q.execute()
    # desativa orquestração sequencial
    for emp in empresas:
        try:
            sync_orchestration.upsert_config(
                client,
                owner_user_id=str(user.get('id') or ''),
                company_id=emp,
                payload={
                    'enabled': False,
                    'next_run_at': None,
                    'cycle_started_at': None,
                    'last_error': None,
                    'last_blocked_reason': 'Autorizacao revogada pelo usuario',
                },
            )
        except Exception:
            pass
    try:
        action_history_service.record_action(
            client,
            actor=user,
            action_code='BUSCA_AUTO_DESATIVADA',
            action_label=f'Desativou busca automatica para {len(empresas)} empresa(s)',
            module='documentos',
            result='sucesso',
            origin='manual',
            company_id=company_id,
            details={'resumo': {'empresas': len(empresas)}},
            request=request,
        )
    except Exception:
        pass
    return {'ok': True, 'companies_count': len(empresas)}

@router.delete('/schedules/bulk')
def cancel_schedule_bulk(
    request: Request,
    company_id: str = Query(..., min_length=1),
    document_type: str = Query(..., min_length=1),
    user: dict = Depends(get_current_user),
) -> dict:
    _guard()
    client = get_supabase_admin()
    _acesso_empresa(company_id, user, client)
    if document_type not in DOC_TYPES:
        raise HTTPException(status_code=422, detail='Tipo de documento inválido.')
    empresas = _empresas_mesmo_certificado(company_id, user, client)
    # cancelar = desabilitar (mantem historico) apenas para o perfil atual
    q = client.from_('document_sync_schedules').update({'enabled': False, 'pause_reason': 'Cancelado pelo usuario'}).eq('document_type', document_type).in_('company_id', empresas)
    if user.get('id'):
        q = q.eq('owner_user_id', user.get('id'))
    q.execute()
    try:
        action_history_service.record_action(
            client,
            actor=user,
            action_code='BUSCA_AUTO_DESATIVADA',
            action_label=f'Desativou busca automatica ({document_type}) para {len(empresas)} empresa(s)',
            module='documentos',
            result='sucesso',
            origin='manual',
            company_id=company_id,
            details={'resumo': {'empresas': len(empresas), 'document_type': document_type}},
            request=request,
        )
    except Exception:
        pass
    return {'ok': True, 'companies_count': len(empresas)}


@router.get('/status')
def sync_status(company_id: str = Query(..., min_length=1), user: dict = Depends(get_current_user)) -> dict:
    _guard()
    client = get_supabase_admin()
    _acesso_empresa(company_id, user, client)
    cfg = sync_orchestration.get_config(client, owner_user_id=str(user.get('id') or ''), company_id=company_id)
    jobs = (
        client.from_('document_sync_jobs').select('id,document_type,status,reason,error_message,created_at,finished_at')
        .eq('company_id', company_id).order('created_at', desc=True).limit(10).execute().data or []
    )
    pendencias = 0
    try:
        pendencias = int((client.from_('nfe_pendencias').select('id', count='exact').eq('company_id', company_id).is_('resolvido_at', 'null').limit(1).execute().count or 0))
    except Exception:
        pendencias = 0
    return {
        'company_id': company_id,
        'config': cfg,
        'last_jobs': jobs,
        'pending_nfe': pendencias,
    }


@router.get('/config')
def sync_config() -> dict:
    cfg = system_settings.get_automation()
    return {
        'manifestacao_enabled': cfg['manifestacao_enabled'],
        'auto_sync_enabled': cfg['auto_sync_enabled'],
        'sefaz_throttle_enabled': cfg['sefaz_throttle_enabled'],
    }


@router.put('/config')
def update_sync_config(payload: dict, user: dict = Depends(get_current_user)) -> dict:
    role = str(user.get('role') or '').lower()
    if role != 'admin':
        raise HTTPException(status_code=403, detail='Apenas admin pode alterar configurações de automação.')
    cfg = system_settings.set_automation(payload, user.get('id'))
    enfileirados = 0
    if cfg.get('auto_sync_enabled'):
        client = get_supabase_admin()
        enfileirados = _enqueue_enabled_schedules(client, requested_by=user.get('id'), reason='auto_sync_enabled_now')
        if enfileirados:
            _kick_worker()
    return {
        'manifestacao_enabled': cfg['manifestacao_enabled'],
        'auto_sync_enabled': cfg['auto_sync_enabled'],
        'sefaz_throttle_enabled': cfg['sefaz_throttle_enabled'],
        'enqueued_count': enfileirados,
    }
