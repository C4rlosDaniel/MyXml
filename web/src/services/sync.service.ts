import { apiRequest } from './api.client'
import { isApiConfigured } from './config'

export interface SyncCertificate {
  companyId: string
  cnpj: string
  razaoSocial: string
  nomeExibicao?: string
  fingerprintSha256: string | null
  validoAte: string | null
  certificadoValido?: boolean
}

export interface SyncScheduleGroup {
  companyId: string
  documentType: string
  companiesCount: number
  enabledCount: number
  schedule: { id: string; mode: 'completa' | 'resumo'; enabled: boolean } | null
}

export interface SyncConfig {
  manifestacaoEnabled: boolean
  autoSyncEnabled: boolean
  sefazThrottleEnabled: boolean
}

export type SyncHealthStatus = 'ok' | 'warning' | 'error' | 'running' | 'idle' | 'disabled'
export type SyncHealthSeverity = 'error' | 'warning' | 'info'

export interface SyncHealthAction {
  code: string
  severity: SyncHealthSeverity
  title: string
  description: string
}

export interface SyncHealthError {
  code: string
  message: string
  technical: string | null
  severity: SyncHealthSeverity
  document_type?: string
}

export interface SyncHealthCertificate {
  cadastrado: boolean
  status: 'ausente' | 'sem_validade' | 'vencido' | 'vencendo' | 'valido'
  valido_ate: string | null
  dias_restantes: number | null
  label: string
  message: string
}

export interface SyncHealthThrottle {
  paused: boolean
  blocked: boolean
  next_allowed_at: string | null
  last_cstat: string | null
  consecutive_656: number
}

export interface SyncHealthItem {
  document_type: string
  enabled: boolean
  status: SyncHealthStatus
  last_attempt_at: string | null
  last_success_at: string | null
  last_job_status: string | null
  last_error: SyncHealthError | null
  recommended_action: SyncHealthAction | null
  throttle: SyncHealthThrottle
}

export interface SyncHealthSummary {
  enabled: boolean
  status: SyncHealthStatus
  next_run_at: string | null
  next_type: string | null
  next_type_index: number
  active_type_count: number
  last_cycle_completed_at: string | null
  manifestacao_ciencia_auto: boolean
  last_attempt_at: string | null
  last_success_at: string | null
  last_error: SyncHealthError | null
  recommended_action: SyncHealthAction | null
  certificate: SyncHealthCertificate
  counts: Record<SyncHealthStatus, number>
  overdue: boolean
}

export interface SyncHealth {
  company_id: string
  generated_at: string
  can_authorize: boolean
  summary: SyncHealthSummary
  items: SyncHealthItem[]
}

export const syncService = {
  async config(): Promise<SyncConfig> {
    if (!isApiConfigured) return { manifestacaoEnabled: false, autoSyncEnabled: false, sefazThrottleEnabled: false }
    const r = await apiRequest<Record<string, unknown>>('/sync/config')
    return {
      manifestacaoEnabled: Boolean(r.manifestacao_enabled),
      autoSyncEnabled: Boolean(r.auto_sync_enabled),
      sefazThrottleEnabled: Boolean(r.sefaz_throttle_enabled),
    }
  },

  async getGroup(companyId: string, documentType: string): Promise<SyncScheduleGroup> {
    const r = await apiRequest<Record<string, unknown>>(`/sync/schedules/group?company_id=${encodeURIComponent(companyId)}&document_type=${encodeURIComponent(documentType)}`)
    const schedule = (r.schedule as Record<string, unknown> | null) ?? null
    return {
      companyId: String(r.company_id ?? companyId),
      documentType: String(r.document_type ?? documentType),
      companiesCount: Number(r.companies_count ?? 0),
      enabledCount: Number(r.enabled_count ?? 0),
      schedule: schedule ? {
        id: String(schedule.id),
        mode: (String(schedule.mode ?? 'completa') as 'completa' | 'resumo'),
        enabled: Boolean(schedule.enabled),
      } : null,
    }
  },

  async upsertBulk(companyId: string, documentType: string, mode: 'completa' | 'resumo', fingerprintsSha256?: string[] | null) {
    return apiRequest('/sync/schedules/bulk', {
      method: 'POST',
      body: JSON.stringify({
        company_id: companyId,
        document_type: documentType,
        mode,
        ...(fingerprintsSha256 && fingerprintsSha256.length > 0 ? { fingerprints_sha256: fingerprintsSha256 } : {}),
      }),
    })
  },

  async cancelBulk(companyId: string, documentType: string) {
    return apiRequest(`/sync/schedules/bulk?company_id=${encodeURIComponent(companyId)}&document_type=${encodeURIComponent(documentType)}`, {
      method: 'DELETE',
    })
  },

  async updateConfig(payload: { auto_sync_enabled?: boolean; sefaz_throttle_enabled?: boolean }) {
    return apiRequest('/sync/config', { method: 'PUT', body: JSON.stringify(payload) })
  },

  async listCertificates(): Promise<SyncCertificate[]> {
    const r = await apiRequest<{ certificates: Record<string, unknown>[] }>('/sync/certificates')
    return (r.certificates ?? []).map((c) => ({
      companyId: String(c.company_id),
      cnpj: String(c.cnpj ?? ''),
      razaoSocial: String(c.razao_social ?? ''),
      nomeExibicao: String(c.nome_exibicao ?? c.razao_social ?? ''),
      fingerprintSha256: c.fingerprint_sha256 ? String(c.fingerprint_sha256) : null,
      validoAte: c.valido_ate ? String(c.valido_ate) : null,
    }))
  },

  async listAuthorizedCertificates(): Promise<SyncCertificate[]> {
    const r = await apiRequest<{ certificates: Record<string, unknown>[] }>('/sync/authorized-certificates')
    return (r.certificates ?? []).map((c) => ({
      companyId: String(c.company_id),
      cnpj: String(c.cnpj ?? ''),
      razaoSocial: String(c.razao_social ?? ''),
      nomeExibicao: String(c.nome_exibicao ?? c.razao_social ?? ''),
      fingerprintSha256: c.fingerprint_sha256 ? String(c.fingerprint_sha256) : null,
      validoAte: c.valido_ate ? String(c.valido_ate) : null,
    }))
  },

  async getAutomation(companyId: string) {
    return apiRequest<Record<string, unknown>>(`/sync/automation?company_id=${encodeURIComponent(companyId)}`)
  },

  async getHealth(companyId: string): Promise<SyncHealth> {
    return apiRequest<SyncHealth>(`/sync/health?company_id=${encodeURIComponent(companyId)}`)
  },

  async updateAutomation(companyId: string, priorityOrder: string[], types?: Array<{ type: string; enabled: boolean; position: number }>) {
    return apiRequest<Record<string, unknown>>('/sync/automation', {
      method: 'PUT',
      body: JSON.stringify({ company_id: companyId, priority_order: priorityOrder, ...(types ? { types } : {}) }),
    })
  },

  async authorize(
    companyId: string,
    fingerprintsSha256?: string[] | null,
    options?: { priorityOrder?: string[]; types?: Array<{ type: string; enabled: boolean; position: number }>; consentAccepted?: boolean },
  ) {
    return apiRequest<Record<string, unknown>>('/sync/authorize', {
      method: 'POST',
      body: JSON.stringify({
        company_id: companyId,
        ...(fingerprintsSha256 && fingerprintsSha256.length > 0 ? { fingerprints_sha256: fingerprintsSha256 } : {}),
        ...(options?.priorityOrder ? { priority_order: options.priorityOrder } : {}),
        ...(options?.types ? { types: options.types } : {}),
        consent: { accepted: Boolean(options?.consentAccepted) },
      }),
    })
  },

  async revokeAuthorize(companyId: string) {
    return apiRequest<Record<string, unknown>>(`/sync/authorize?company_id=${encodeURIComponent(companyId)}`, {
      method: 'DELETE',
    })
  },
}
