import { apiRequest } from './api.client'

export type ActionResult = 'sucesso' | 'falha' | 'alerta'
export type ActionOrigin = 'manual' | 'automatica' | 'sistema'

export interface ActionHistoryItem {
  id: string
  created_at: string
  actor_user_id?: string | null
  actor_name: string
  actor_email?: string | null
  actor_role: string
  gestor_responsavel_id?: string | null
  action_code: string
  action_label: string
  module: string
  target_type?: string | null
  target_id?: string | null
  target_name?: string | null
  company_id?: string | null
  company_name?: string | null
  result: ActionResult
  result_reason?: string | null
  origin: ActionOrigin | string
  details?: Record<string, unknown> | null
  ip_address?: string | null
  ip_visible?: boolean
}

export interface ActionHistoryList {
  items: ActionHistoryItem[]
  total: number
  limit: number
  offset: number
}

export interface HistoryFilters {
  period?: 'today' | '7d' | '30d' | 'custom'
  date_from?: string
  date_to?: string
  q?: string
  result?: string
  module?: string
  actor_user_id?: string
  company_id?: string
  action_code?: string
  limit?: number
  offset?: number
}

function qs(filters: HistoryFilters) {
  const p = new URLSearchParams()
  Object.entries(filters).forEach(([k, v]) => {
    if (v === undefined || v === null || v === '') return
    p.set(k, String(v))
  })
  const s = p.toString()
  return s ? `?${s}` : ''
}

export const historyService = {
  list(filters: HistoryFilters): Promise<ActionHistoryList> {
    return apiRequest<ActionHistoryList>(`/history/actions${qs(filters)}`)
  },
  get(id: string): Promise<ActionHistoryItem> {
    return apiRequest<ActionHistoryItem>(`/history/actions/${encodeURIComponent(id)}`)
  },
  exportUrl(filters: HistoryFilters): string {
    // relative to API base; caller will prefix with API base if needed
    return `/history/actions/export.csv${qs(filters)}`
  },
}
