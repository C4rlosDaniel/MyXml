import { apiRequest } from './api.client'
import { isApiConfigured, isMockMode } from './config'
import { mockDocuments } from './mockDocuments'
import type { FieldKey } from '@/features/documentos/documentConfig'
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
  documentoNivel?: string
  origem?: string
  cfops?: string[]
  finalidade?: string | null
  eventosTipos?: string[]
  importedAt?: string | null
}

export interface DocumentsResponse {
  items: DocumentItem[]
  total: number
  page: number
  pageSize: number
  /** null = servidor não forneceu o total (visão legada); não somar a página. */
  valorTotal?: number | null
  source?: string
}

export interface DashboardSummary {
  companyId: string
  source: string
  total: number
  valorTotal: number
  byType: Record<string, number>
  byStatus: Record<string, number>
  recent: DocumentItem[]
}

type Row = Record<string, unknown>

function mapTag(row: Row): Tag {
  return {
    id: String(row.id ?? ''),
    companyId: '',
    name: String(row.name ?? ''),
    color: row.color ? String(row.color) : null,
    status: row.status === 'inativa' ? 'inativa' : 'ativa',
    usageCount: Number(row.usage_count ?? 0),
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
    documentoNivel: row.documento_nivel ? String(row.documento_nivel) : undefined,
    origem: row.origem ? String(row.origem) : undefined,
    cfops: Array.isArray(row.cfops) ? (row.cfops as unknown[]).map(String) : undefined,
    finalidade: row.finalidade ? String(row.finalidade) : null,
    eventosTipos: Array.isArray(row.eventos_tipos) ? (row.eventos_tipos as unknown[]).map(String) : undefined,
    importedAt: row.imported_at ? String(row.imported_at) : undefined,
  }
}

export interface FacetOption {
  value: string
  label: string
  count: number
}

export interface FacetsResponse {
  source: string
  capabilities: Record<string, boolean>
  manifestacao_enabled: boolean
  statuses: FacetOption[]
  cfops: FacetOption[]
  eventos: FacetOption[]
  finalidades: FacetOption[]
  niveis: FacetOption[]
  formas_pagamento: FacetOption[]
  tipos_operacao: FacetOption[]
  naturezas: FacetOption[]
  modalidades_frete: FacetOption[]
  citadas_como: FacetOption[]
  municipios: FacetOption[]
  codigos_servico: FacetOption[]
  transportadores: FacetOption[]
}

export interface DocumentsFilters {
  companyId: string
  types?: DocumentType[]
  tagIds?: string[]
  tagMode?: 'any' | 'all'
  untagged?: boolean
  issueFrom?: string
  issueTo?: string
  status?: string[]
  q?: string
  dateField?: 'emitida_em' | 'autorizada_em' | 'created_at' | 'competencia'
  serie?: string
  origem?: string
  valorMin?: number
  valorMax?: number
  numero?: string
  chave?: string
  cfops?: string[]
  finalidade?: string
  eventos?: string[]
  nivel?: string
  tipoOperacao?: string
  natureza?: string
  modalidadeFrete?: string
  transportador?: string
  citadaComo?: string[]
  manifestacao?: string
  municipio?: string
  codigoServico?: string[]
  issRetido?: boolean
  aliquotaMin?: number
  aliquotaMax?: number
  consumidorDocumento?: string
  formaPagamento?: string
  emitente?: string
  destinatario?: string
  prestador?: string
  tomador?: string
  intermediario?: string
  aba?: string
  qField?: FieldKey
  page?: number
  pageSize?: number
  sort?: 'issue_desc' | 'issue_asc' | 'valor_desc' | 'valor_asc'
}

function appendFilters(params: URLSearchParams, filters: DocumentsFilters): void {
  params.set('company_id', filters.companyId)
  for (const t of filters.types ?? []) params.append('type', t)
  for (const t of filters.tagIds ?? []) params.append('tag_ids', t)
  if (filters.tagMode) params.set('tag_mode', filters.tagMode)
  if (filters.untagged) params.set('untagged', 'true')
  if (filters.issueFrom) params.set('issue_from', filters.issueFrom)
  if (filters.issueTo) params.set('issue_to', filters.issueTo)
  for (const s of filters.status ?? []) if (s) params.append('status', s)
  if (filters.q) params.set('q', filters.q)
  if (filters.qField) params.set('q_field', filters.qField)
  if (filters.dateField) params.set('date_field', filters.dateField)
  if (filters.serie) params.set('serie', filters.serie)
  if (filters.numero) params.set('numero', filters.numero)
  if (filters.chave) params.set('chave', filters.chave)
  if (filters.origem) params.set('origem', filters.origem)
  if (filters.valorMin != null) params.set('valor_min', String(filters.valorMin))
  if (filters.valorMax != null) params.set('valor_max', String(filters.valorMax))
  for (const c of filters.cfops ?? []) params.append('cfop', c)
  if (filters.finalidade) params.set('finalidade', filters.finalidade)
  for (const e of filters.eventos ?? []) params.append('evento', e)
  if (filters.nivel) params.set('nivel', filters.nivel)
  if (filters.tipoOperacao) params.set('tipo_operacao', filters.tipoOperacao)
  if (filters.natureza) params.set('natureza', filters.natureza)
  if (filters.modalidadeFrete) params.set('modalidade_frete', filters.modalidadeFrete)
  if (filters.transportador) params.set('transportador', filters.transportador)
  for (const c of filters.citadaComo ?? []) params.append('citada_como', c)
  if (filters.manifestacao) params.set('manifestacao', filters.manifestacao)
  if (filters.municipio) params.set('municipio', filters.municipio)
  for (const c of filters.codigoServico ?? []) params.append('codigo_servico', c)
  if (filters.issRetido != null) params.set('iss_retido', filters.issRetido ? 'true' : 'false')
  if (filters.aliquotaMin != null) params.set('aliquota_min', String(filters.aliquotaMin))
  if (filters.aliquotaMax != null) params.set('aliquota_max', String(filters.aliquotaMax))
  if (filters.consumidorDocumento) params.set('consumidor_documento', filters.consumidorDocumento)
  if (filters.formaPagamento) params.set('forma_pagamento', filters.formaPagamento)
  if (filters.emitente) params.set('emitente', filters.emitente)
  if (filters.destinatario) params.set('destinatario', filters.destinatario)
  if (filters.prestador) params.set('prestador', filters.prestador)
  if (filters.tomador) params.set('tomador', filters.tomador)
  if (filters.intermediario) params.set('intermediario', filters.intermediario)
  if (filters.aba) params.set('aba', filters.aba)
  params.set('page', String(filters.page ?? 1))
  params.set('page_size', String(filters.pageSize ?? 15))
  params.set('sort', filters.sort ?? 'issue_desc')
}

export const documentsService = {
  async list(filters: DocumentsFilters): Promise<DocumentsResponse> {
    if (!isApiConfigured) {
      if (isMockMode) {
        const mock = mockDocuments(filters)
        return { ...mock, valorTotal: null, source: 'legacy' }
      }
      return { items: [], total: 0, page: 1, pageSize: filters.pageSize ?? 15, valorTotal: null, source: 'legacy' }
    }
    const params = new URLSearchParams()
    appendFilters(params, filters)
    const res = await apiRequest<{ items: Row[]; total: number; page: number; page_size: number }>(`/documents?${params.toString()}`)
    return {
      items: (res.items ?? []).map(mapDoc),
      total: Number(res.total ?? 0),
      page: Number(res.page ?? 1),
      pageSize: Number(res.page_size ?? filters.pageSize ?? 15),
      valorTotal: null,
      source: 'legacy',
    }
  },

  async dashboardSummary(companyId: string, types?: DocumentType[]): Promise<DashboardSummary> {
    const params = new URLSearchParams({ company_id: companyId })
    for (const t of types ?? []) params.append('type', t)
    return apiRequest<DashboardSummary>(`/documents/dashboard-summary?${params.toString()}`)
  },

  async getSyncStates(companyId: string, types?: DocumentType[]): Promise<{ document_type: string; last_full_sync_at: string | null; last_full_sync_status: string | null }[]> {
    const params = new URLSearchParams({ company_id: companyId })
    for (const t of types ?? []) params.append('type', t)
    const r = await apiRequest<{ items: any[] }>(`/documents/sync-states?${params.toString()}`)
    return r.items || []
  },

  async getSyncState(companyId: string, documentType: DocumentType): Promise<{ lastFullSyncAt: string | null; status: string | null }> {
    if (!isApiConfigured) return { lastFullSyncAt: null, status: null }
    const params = new URLSearchParams({ company_id: companyId, document_type: documentType })
    const res = await apiRequest<any>(`/documents/sync-state?${params.toString()}`)
    return { lastFullSyncAt: res.last_full_sync_at ?? null, status: res.last_full_sync_status ?? null }
  },

  async listQuery(filters: DocumentsFilters): Promise<DocumentsResponse> {
    if (!isApiConfigured) {
      // No modo demo não há consulta indexada: cair no fallback legado é o comportamento honesto.
      if (isMockMode) throw new Error('Consulta indexada indisponível no modo demo')
      return { items: [], total: 0, page: 1, pageSize: filters.pageSize ?? 15, valorTotal: null, source: 'document_index' }
    }
    const params = new URLSearchParams()
    appendFilters(params, filters)
    const res = await apiRequest<{ items: Row[]; total: number; page: number; page_size: number; valor_total?: number; source?: string }>(`/documents/query?${params.toString()}`)
    return {
      items: (res.items ?? []).map(mapDoc),
      total: Number(res.total ?? 0),
      page: Number(res.page ?? 1),
      pageSize: Number(res.page_size ?? filters.pageSize ?? 15),
      valorTotal: res.valor_total == null ? null : Number(res.valor_total),
      source: String(res.source ?? 'document_index'),
    }
  },

  async facets(companyId: string, types: DocumentType[], aba?: string): Promise<FacetsResponse> {
    const params = new URLSearchParams({ company_id: companyId })
    for (const tipo of types) params.append('type', tipo)
    if (aba) params.set('aba', aba)
    return apiRequest<FacetsResponse>(`/documents/facets?${params.toString()}`)
  },

  async exportReport(payload: Record<string, unknown>): Promise<void> {
    const { apiBaseUrl, isMockMode } = await import('./config')
    const { supabase } = await import('./supabase')
    const headers: Record<string, string> = { 'Content-Type': 'application/json' }
    if (!isMockMode && supabase) {
      const { data } = await supabase.auth.getSession()
      const token = data.session?.access_token
      if (token) headers.Authorization = `Bearer ${token}`
    }
    let resp: Response
    try {
      resp = await fetch(`${apiBaseUrl}/documents/export`, {
        method: 'POST',
        headers,
        body: JSON.stringify(payload),
      })
    } catch {
      throw new Error('Não foi possível conectar ao servidor. Verifique sua conexão e tente novamente.')
    }
    if (!resp.ok) {
      const body = await resp.json().catch(() => null)
      const detail = body && (body.detail || body.message)
      throw new Error(typeof detail === 'string' && detail ? detail : 'Não foi possível gerar o relatório. Tente novamente.')
    }
    const blob = await resp.blob()
    const cd = resp.headers.get('Content-Disposition') ?? ''
    const m = cd.match(/filename\*?=(?:UTF-8''|")?([^";]+)/i)
    let filename = `relatorio_${String(payload.tipo ?? 'documentos')}_${new Date().toISOString().slice(0, 10)}.xlsx`
    if (m) {
      try { filename = decodeURIComponent(m[1].replace(/"/g, '')) } catch { filename = m[1] }
    }
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    a.click()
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
