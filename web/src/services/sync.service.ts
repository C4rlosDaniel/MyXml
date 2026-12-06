import { apiRequest } from './api.client'
import { isApiConfigured } from './config'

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

  async upsertBulk(companyId: string, documentType: string, mode: 'completa' | 'resumo') {
    return apiRequest('/sync/schedules/bulk', {
      method: 'POST',
      body: JSON.stringify({ company_id: companyId, document_type: documentType, mode }),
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

  async authorize(companyId: string) {
    return apiRequest<Record<string, unknown>>('/sync/authorize', {
      method: 'POST',
      body: JSON.stringify({ company_id: companyId }),
    })
  },

  async revokeAuthorize(companyId: string) {
    return apiRequest<Record<string, unknown>>(`/sync/authorize?company_id=${encodeURIComponent(companyId)}`, {
      method: 'DELETE',
    })
  },
}
