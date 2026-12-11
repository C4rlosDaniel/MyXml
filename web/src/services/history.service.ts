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

export interface NotificationItem {
  id: string
  created_at: string
  read_at?: string | null
  action_history_id: string
  action_label?: string | null
  module?: string | null
  result?: string | null
  origin?: string | null
  company_name?: string | null
  action_created_at?: string | null
}

export interface NotificationsResponse {
  items: NotificationItem[]
  total: number
  unread: number
  limit: number
  offset: number
}

export interface HistoryActorOption {
  id: string
  name: string
  email?: string | null
  role?: string | null
}

export const historyService = {
  list(filters: HistoryFilters): Promise<ActionHistoryList> {
    return apiRequest<ActionHistoryList>(`/history/actions${qs(filters)}`)
  },
  listActors(): Promise<HistoryActorOption[]> {
    return apiRequest<HistoryActorOption[]>(`/history/actions/actors`)
  },
  get(id: string): Promise<ActionHistoryItem> {
    return apiRequest<ActionHistoryItem>(`/history/actions/${encodeURIComponent(id)}`)
  },
  listNotifications(limit = 20): Promise<NotificationsResponse> {
    return apiRequest<NotificationsResponse>(`/history/notifications?limit=${limit}`)
  },
  markNotificationRead(id: string): Promise<{ ok: boolean }> {
    return apiRequest<{ ok: boolean }>(`/history/notifications/${encodeURIComponent(id)}/read`, { method: 'POST' })
  },
  markAllNotificationsRead(): Promise<{ ok: boolean }> {
    return apiRequest<{ ok: boolean }>(`/history/notifications/read-all`, { method: 'POST' })
  },
  recordTermsAccepted(version = 'busca-automatica-v1', tipo = 'busca_automatica'): Promise<{ ok: boolean }> {
    return apiRequest<{ ok: boolean }>(`/history/events/terms-accepted`, { method: 'POST', body: JSON.stringify({ version, tipo }) })
  },
}
