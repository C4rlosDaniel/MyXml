import { apiRequest } from './api.client'
import { isApiConfigured } from './config'

export type DocumentType = 'nfce' | 'nfe_recebida' | 'nfe_emitida' | 'nfse'

export interface Tag {
  id: string
  companyId: string
  name: string
  color: string | null
  createdAt: string
}

type TagRow = Record<string, unknown>

function mapTag(row: TagRow): Tag {
  return {
    id: String(row.id),
    companyId: String(row.company_id),
    name: String(row.name ?? ''),
    color: row.color ? String(row.color) : null,
    createdAt: String(row.created_at ?? ''),
  }
}

export const tagsService = {
  async list(companyId: string): Promise<Tag[]> {
    if (!isApiConfigured) return []
    const res = await apiRequest<{ items: TagRow[] }>(`/tags?company_id=${encodeURIComponent(companyId)}`)
    return (res.items ?? []).map(mapTag)
  },

  async create(companyId: string, name: string, color?: string | null): Promise<Tag> {
    const res = await apiRequest<TagRow>('/tags', {
      method: 'POST',
      body: JSON.stringify({ company_id: companyId, name, color: color || null }),
    })
    return mapTag(res)
  },

  async update(tagId: string, payload: { name?: string; color?: string | null }): Promise<Tag> {
    const res = await apiRequest<TagRow>(`/tags/${tagId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    })
    return mapTag(res)
  },

  async remove(tagId: string): Promise<void> {
    await apiRequest(`/tags/${tagId}`, { method: 'DELETE' })
  },

  async apply(companyId: string, documentType: DocumentType, documentKey: string, tagIds: string[]): Promise<void> {
    await apiRequest('/documents/tags', {
      method: 'POST',
      body: JSON.stringify({ company_id: companyId, document_type: documentType, document_key: documentKey, tag_ids: tagIds }),
    })
  },

  async unapply(companyId: string, documentType: DocumentType, documentKey: string, tagIds: string[]): Promise<void> {
    await apiRequest('/documents/tags', {
      method: 'DELETE',
      body: JSON.stringify({ company_id: companyId, document_type: documentType, document_key: documentKey, tag_ids: tagIds }),
    })
  },

  async bulk(
    companyId: string,
    items: { document_type: DocumentType; document_key: string }[],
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
