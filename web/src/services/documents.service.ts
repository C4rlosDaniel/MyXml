import { apiRequest } from './api.client'
import { isApiConfigured } from './config'
import type { DocumentType, Tag } from './tags.service'

export interface DocumentItem {
  id: string
  companyId: string
  documentType: DocumentType
  tipoLabel: string
  chave: string
  numero: string
  serie: string
  emitidaEm: string | null
  valor: number
  situacao: string
  emitenteCnpj: string
  destinatarioCnpj: string
  emitenteNome: string
  destinatarioNome: string
  storagePath: string | null
  xmlDisponivel: boolean
  tags: Tag[]
}

export interface DocumentsResponse {
  items: DocumentItem[]
  total: number
  page: number
  pageSize: number
  valorTotal?: number
  source?: string
}

type Row = Record<string, unknown>

function mapTag(row: Row): Tag {
  return {
    id: String(row.id ?? ''),
    companyId: '',
    name: String(row.name ?? ''),
    color: row.color ? String(row.color) : null,
    createdAt: '',
  }
}

function mapDoc(row: Row): DocumentItem {
  return {
    id: String(row.id ?? ''),
    companyId: String(row.company_id ?? ''),
    documentType: String(row.document_type ?? 'nfce') as DocumentType,
    tipoLabel: String(row.tipo_label ?? ''),
    chave: String(row.chave ?? ''),
    numero: String(row.numero ?? ''),
    serie: String(row.serie ?? ''),
    emitidaEm: row.emitida_em ? String(row.emitida_em) : null,
    valor: Number(row.valor ?? 0),
    situacao: String(row.situacao ?? ''),
    emitenteCnpj: String(row.emitente_cnpj ?? ''),
    destinatarioCnpj: String(row.destinatario_cnpj ?? ''),
    emitenteNome: String(row.emitente_nome ?? ''),
    destinatarioNome: String(row.destinatario_nome ?? ''),
    storagePath: row.storage_path ? String(row.storage_path) : null,
    xmlDisponivel: Boolean(row.xml_disponivel),
    tags: Array.isArray(row.tags) ? (row.tags as Row[]).map(mapTag) : [],
  }
}

export interface DocumentsFilters {
  companyId: string
  types?: DocumentType[]
  tagIds?: string[]
  tagMode?: 'any' | 'all'
  issueFrom?: string
  issueTo?: string
  status?: string
  q?: string
  dateField?: 'emitida_em' | 'created_at'
  serie?: string
  origem?: string
  valorMin?: number
  valorMax?: number
  page?: number
  pageSize?: number
  sort?: 'issue_desc' | 'issue_asc'
}

export const documentsService = {
  async list(filters: DocumentsFilters): Promise<DocumentsResponse> {
    if (!isApiConfigured) return { items: [], total: 0, page: 1, pageSize: filters.pageSize ?? 15 }
    const params = new URLSearchParams()
    params.set('company_id', filters.companyId)
    for (const t of filters.types ?? []) params.append('type', t)
    for (const t of filters.tagIds ?? []) params.append('tag', t)
    if (filters.tagMode) params.set('tag_mode', filters.tagMode)
    if (filters.issueFrom) params.set('issue_from', filters.issueFrom)
    if (filters.issueTo) params.set('issue_to', filters.issueTo)
    if (filters.status) params.set('status', filters.status)
    if (filters.q) params.set('q', filters.q)
    if (filters.dateField) params.set('date_field', filters.dateField)
    if (filters.serie) params.set('serie', filters.serie)
    if (filters.origem) params.set('origem', filters.origem)
    if (filters.valorMin != null) params.set('valor_min', String(filters.valorMin))
    if (filters.valorMax != null) params.set('valor_max', String(filters.valorMax))
    params.set('page', String(filters.page ?? 1))
    params.set('page_size', String(filters.pageSize ?? 15))
    params.set('sort', filters.sort ?? 'issue_desc')
    const res = await apiRequest<{ items: Row[]; total: number; page: number; page_size: number }>(`/documents?${params.toString()}`)
    return {
      items: (res.items ?? []).map(mapDoc),
      total: Number(res.total ?? 0),
      page: Number(res.page ?? 1),
      pageSize: Number(res.page_size ?? filters.pageSize ?? 15),
    }
  },

  async getSyncState(companyId: string, documentType: DocumentType): Promise<{ lastFullSyncAt: string | null; status: string | null }> {
    if (!isApiConfigured) return { lastFullSyncAt: null, status: null }
    const params = new URLSearchParams({ company_id: companyId, document_type: documentType })
    const res = await apiRequest<any>(`/documents/sync-state?${params.toString()}`)
    return { lastFullSyncAt: res.last_full_sync_at ?? null, status: res.last_full_sync_status ?? null }
  },

  async listQuery(filters: DocumentsFilters): Promise<DocumentsResponse> {
    if (!isApiConfigured) return { items: [], total: 0, page: 1, pageSize: filters.pageSize ?? 15 }
    const params = new URLSearchParams()
    params.set('company_id', filters.companyId)
    for (const t of filters.types ?? []) params.append('type', t)
    for (const t of filters.tagIds ?? []) params.append('tag', t)
    if (filters.tagMode) params.set('tag_mode', filters.tagMode)
    if (filters.issueFrom) params.set('issue_from', filters.issueFrom)
    if (filters.issueTo) params.set('issue_to', filters.issueTo)
    if (filters.status) params.set('status', filters.status)
    if (filters.q) params.set('q', filters.q)
    if (filters.dateField) params.set('date_field', filters.dateField)
    if (filters.serie) params.set('serie', filters.serie)
    if (filters.origem) params.set('origem', filters.origem)
    if (filters.valorMin != null) params.set('valor_min', String(filters.valorMin))
    if (filters.valorMax != null) params.set('valor_max', String(filters.valorMax))
    params.set('page', String(filters.page ?? 1))
    params.set('page_size', String(filters.pageSize ?? 15))
    params.set('sort', filters.sort ?? 'issue_desc')
    const res = await apiRequest<{ items: Row[]; total: number; page: number; page_size: number; valor_total?: number; source?: string }>(`/documents/query?${params.toString()}`)
    return {
      items: (res.items ?? []).map(mapDoc),
      total: Number(res.total ?? 0),
      page: Number(res.page ?? 1),
      pageSize: Number(res.page_size ?? filters.pageSize ?? 15),
      valorTotal: Number(res.valor_total ?? 0),
      source: String(res.source ?? 'document_index'),
    }
  },

  async exportXlsx(companyId: string, items: { document_type: DocumentType; document_key: string }[]): Promise<void> {
    const { apiBaseUrl, isMockMode } = await import('./config')
    const { supabase } = await import('./supabase')
    const headers: Record<string, string> = { 'Content-Type': 'application/json' }
    if (!isMockMode && supabase) {
      const { data } = await supabase.auth.getSession()
      const token = data.session?.access_token
      if (token) headers.Authorization = `Bearer ${token}`
    }
    const resp = await fetch(`${apiBaseUrl}/documents/export/xlsx`, {
      method: 'POST', headers, body: JSON.stringify({ company_id: companyId, items }),
    })
    if (!resp.ok) {
      const body = await resp.json().catch(() => null)
      throw new Error((body && (body.detail || body.message)) || 'Não foi possível gerar o Excel.')
    }
    const blob = await resp.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url; a.download = 'documentos.xlsx'; a.click()
    URL.revokeObjectURL(url)
  },

  async downloadZip(companyId: string, items: { document_type: DocumentType; document_key: string }[]): Promise<void> {
    const { apiBaseUrl, isMockMode } = await import('./config')
    const { supabase } = await import('./supabase')
    const headers: Record<string, string> = { 'Content-Type': 'application/json' }
    if (!isMockMode && supabase) {
      const { data } = await supabase.auth.getSession()
      const token = data.session?.access_token
      if (token) headers.Authorization = `Bearer ${token}`
    }
    const resp = await fetch(`${apiBaseUrl}/documents/xml/zip`, {
      method: 'POST',
      headers,
      body: JSON.stringify({ company_id: companyId, items }),
    })
    if (!resp.ok) {
      const body = await resp.json().catch(() => null)
      throw new Error((body && (body.detail || body.message)) || 'Não foi possível gerar o ZIP.')
    }
    const blob = await resp.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = 'documentos-xml.zip'
    a.click()
    URL.revokeObjectURL(url)
  },
}
