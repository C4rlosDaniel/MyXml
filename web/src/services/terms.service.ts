import { apiRequest } from './api.client'

export interface TermsStatus {
  required: boolean
  accepted: boolean
  current_version: string
  current_hash: string
  current_title: string
  profile_cnpj: string | null
  acceptance: Record<string, unknown> | null
}

export interface TermsAcceptance {
  id: string
  created_at: string | null
  user_id: string | null
  user_email: string
  user_role: string
  user_name: string | null
  accepted_name: string
  accepted_cnpj: string
  profile_cnpj: string | null
  term_version: string
  term_hash: string
  term_title: string
  ip_address: string | null
}

export const termsService = {
  status(): Promise<TermsStatus> {
    return apiRequest<TermsStatus>('/terms/status')
  },
  accept(payload: { accepted_name: string; accepted_cnpj: string; accepted: boolean; term_version: string; term_hash: string }): Promise<TermsAcceptance> {
    return apiRequest<TermsAcceptance>('/terms/accept', { method: 'POST', body: JSON.stringify(payload) })
  },
  list(): Promise<TermsAcceptance[]> {
    return apiRequest<TermsAcceptance[]>('/terms/acceptances')
  },
  remove(id: string, admin_password: string): Promise<{ message: string }> {
    return apiRequest<{ message: string }>(`/terms/acceptances/${id}`, { method: 'DELETE', body: JSON.stringify({ admin_password }) })
  },
}
