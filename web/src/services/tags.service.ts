import { apiRequest } from './api.client'
import { isApiConfigured } from './config'

export type DocumentType = 'nfce' | 'nfe_recebida' | 'nfe_emitida' | 'nfse'
export type TagStatus = 'ativa' | 'inativa'

export interface Tag {
  id: string
  companyId: string
  name: string
  nameNormalized?: string
  color: string | null
  status: TagStatus
  usageCount: number
  createdBy?: string | null
  createdAt: string
  updatedAt?: string | null
}

export interface DocumentRef {
  document_type: DocumentType
  document_key: string
}

export interface TagChange {
  tagId: string
  action: 'add' | 'remove'
  documentIds?: DocumentRef[]
}

export interface ApplyTagsPayload {
  companyId: string
  tagIdsToAdd?: string[]
  tagIdsToRemove?: string[]
  changes?: TagChange[]
  documentIds?: DocumentRef[]
  filter?: Record<string, unknown>
  excludeIds?: DocumentRef[]
  total?: number
}

export interface TagChangeSummary {
  tagId: string
  name: string
  action: 'add' | 'remove'
  changed: number
}

export interface ApplyTagsResult {
  message?: string
  jobId?: string
  async: boolean
  total?: number
  added?: number
  removed?: number
  affected?: number
  summary?: TagChangeSummary[]
  undo?: TagChange[]
}

export interface SelectionTagCount {
  tagId: string
  name: string
  color: string | null
  count: number
}

export interface SelectionState {
  total: number
  tags: SelectionTagCount[]
}

export interface TagEvent {
  id: string
  document_type: DocumentType
  document_key: string
  tag_name: string
  action: 'aplicada' | 'removida'
  actor_user_id: string | null
  created_at: string
}

export interface TagJob {
  id: string
  status: 'queued' | 'running' | 'completed' | 'failed' | 'cancelled'
  total: number
  processed: number
  affected: number
  progress: number
  error: string | null
}

type TagRow = Record<string, unknown>

function mapTag(row: TagRow): Tag {
  return {
    id: String(row.id ?? ''),
    companyId: String(row.company_id ?? ''),
    name: String(row.name ?? ''),
    nameNormalized: row.name_normalized ? String(row.name_normalized) : undefined,
    color: row.color ? String(row.color) : null,
    status: row.status === 'inativa' ? 'inativa' : 'ativa',
    usageCount: Number(row.usage_count ?? 0),
    createdBy: row.created_by ? String(row.created_by) : null,
    createdAt: String(row.created_at ?? ''),
    updatedAt: row.updated_at ? String(row.updated_at) : null,
  }
}

export const tagsService = {
  async list(companyId: string, options: { search?: string; status?: string } = {}): Promise<Tag[]> {
    if (!isApiConfigured) return []
    const params = new URLSearchParams({ company_id: companyId })
    if (options.search) params.set('search', options.search)
    if (options.status) params.set('status', options.status)
    const res = await apiRequest<{ items: TagRow[] }>(`/tags?${params.toString()}`)
    return (res.items ?? []).map(mapTag)
  },

  async create(companyId: string, name: string, color?: string | null): Promise<Tag> {
    const res = await apiRequest<TagRow>('/tags', {
      method: 'POST',
      body: JSON.stringify({ company_id: companyId, name, color: color || null }),
    })
    return mapTag(res)
  },

  async update(tagId: string, payload: { name?: string; color?: string | null; status?: TagStatus }): Promise<Tag> {
    const res = await apiRequest<TagRow>(`/tags/${tagId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    })
    return mapTag(res)
  },

  async setStatus(tagId: string, status: TagStatus): Promise<Tag> {
    return this.update(tagId, { status })
  },

  async remove(tagId: string): Promise<{ affected?: number }> {
    return apiRequest<{ affected?: number }>(`/tags/${tagId}`, { method: 'DELETE' })
  },

  /** Endpoint único de aplicação/remoção (idempotente; 202 + jobId em lote grande).
   *  Mantém a assinatura legada (empresa, tipo, chave, ids) para outras telas. */
  async apply(
    payloadOuEmpresa: ApplyTagsPayload | string,
    documentType?: DocumentType,
    documentKey?: string,
    tagIds?: string[],
  ): Promise<ApplyTagsResult | void> {
    if (typeof payloadOuEmpresa === 'string') {
      await this.applyOne(payloadOuEmpresa, documentType as DocumentType, documentKey as string, tagIds ?? [])
      return
    }
    const payload = payloadOuEmpresa
    return apiRequest<ApplyTagsResult>('/documents/tags/apply', {
      method: 'POST',
      body: JSON.stringify({
        company_id: payload.companyId,
        tagIdsToAdd: payload.tagIdsToAdd ?? [],
        tagIdsToRemove: payload.tagIdsToRemove ?? [],
        changes: payload.changes ?? [],
        documentIds: payload.documentIds ?? [],
        filter: payload.filter ?? null,
        excludeIds: payload.excludeIds ?? [],
        total: payload.total ?? payload.documentIds?.length ?? 0,
      }),
    })
  },

  async selectionState(companyId: string, documentIds: DocumentRef[]): Promise<SelectionState> {
    return apiRequest<SelectionState>('/documents/tags/selection-state', {
      method: 'POST',
      body: JSON.stringify({ company_id: companyId, documentIds }),
    })
  },

  async listEvents(companyId: string, limit = 50): Promise<TagEvent[]> {
    if (!isApiConfigured) return []
    const params = new URLSearchParams({ company_id: companyId, limit: String(limit) })
    const res = await apiRequest<{ items: TagEvent[] }>(`/tags/events?${params.toString()}`)
    return res.items ?? []
  },

  async getJob(jobId: string): Promise<TagJob> {
    return apiRequest<TagJob>(`/jobs/${encodeURIComponent(jobId)}`)
  },

  // Compatibilidade com chamadas antigas (outras telas ainda usam este nome).
  async unapply(companyId: string, documentType: DocumentType, documentKey: string, tagIds: string[]): Promise<void> {
    await this.unapplyOne(companyId, documentType, documentKey, tagIds)
  },

  async applyOne(companyId: string, documentType: DocumentType, documentKey: string, tagIds: string[]): Promise<void> {
    await apiRequest('/documents/tags', {
      method: 'POST',
      body: JSON.stringify({ company_id: companyId, document_type: documentType, document_key: documentKey, tag_ids: tagIds }),
    })
  },

  async unapplyOne(companyId: string, documentType: DocumentType, documentKey: string, tagIds: string[]): Promise<void> {
    await apiRequest('/documents/tags', {
      method: 'DELETE',
      body: JSON.stringify({ company_id: companyId, document_type: documentType, document_key: documentKey, tag_ids: tagIds }),
    })
  },

  async bulk(
    companyId: string,
    items: DocumentRef[],
    tagIds: string[],
    action: 'apply' | 'remove',
  ): Promise<void> {
    await apiRequest('/documents/tags/bulk', {
      method: 'POST',
      body: JSON.stringify({ company_id: companyId, items, tag_ids: tagIds, action }),
    })
  },

  async listForDocument(companyId: string, documentType: DocumentType, documentKey: string): Promise<Tag[]> {
    if (!isApiConfigured) return []
    const params = new URLSearchParams({ company_id: companyId, document_type: documentType, document_key: documentKey })
    const res = await apiRequest<{ items: TagRow[] }>(`/documents/tags?${params.toString()}`)
    return (res.items ?? []).map(mapTag)
  },
}
