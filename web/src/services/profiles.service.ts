import { apiRequest } from './api.client'

export type ProfileRole = 'admin' | 'gestor' | 'contador'

export interface ProfileMachine {
  id: string
  kind: string
  nickname?: string | null
  status: string
  bound_at?: string | null
  last_seen_at?: string | null
  revoked_at?: string | null
}

export interface ManagedProfile {
  id: string
  fullName: string
  email: string
  cnpjResponsavel: string | null
  role: ProfileRole
  createdBy: string | null
  maxContadores: number | null
  permissions: Record<string, boolean> | null
  deviceBindingRequired: boolean
  createdAt: string | null
  licenseId: string | null
  licenseStatus: string | null
  validUntil: string | null
  maxCertificadosEmpresas: number | null
  certificateCompanyIds: string[]
  machines: ProfileMachine[]
  termsAccepted?: boolean
}

export interface ProfileList {
  items: ManagedProfile[]
  role: ProfileRole
  limit: { used: number | null; max: number | null }
}

export interface AvailableCertificate {
  companyId: string
  cnpj: string
  razaoSocial: string
  nomeExibicao: string
  validoAte: string | null
  fingerprintSha256: string | null
}

export interface CreateProfilePayload {
  full_name: string
  email: string
  password: string
  cnpj_responsavel: string
  role: 'gestor' | 'contador'
  days: number
  max_contadores?: number | null
  max_certificados_empresas?: number | null
  certificate_company_ids?: string[]
  permissions?: Record<string, boolean> | null
}

function mapProfile(row: Record<string, unknown>): ManagedProfile {
  return {
    id: String(row.id),
    fullName: String(row.full_name ?? ''),
    email: String(row.email ?? ''),
    cnpjResponsavel: row.cnpj_responsavel ? String(row.cnpj_responsavel) : null,
    role: (row.role as ProfileRole) ?? 'contador',
    termsAccepted: Boolean(row.terms_accepted),
    createdBy: row.created_by ? String(row.created_by) : null,
    maxContadores:
      row.max_contadores === null || row.max_contadores === undefined
        ? null
        : Number(row.max_contadores),
    permissions:
      row.permissions && typeof row.permissions === 'object'
        ? (row.permissions as Record<string, boolean>)
        : null,
    deviceBindingRequired: Boolean(row.device_binding_required),
    createdAt: row.created_at ? String(row.created_at) : null,
    licenseId: row.license_id ? String(row.license_id) : null,
    licenseStatus: row.license_status ? String(row.license_status) : null,
    validUntil: row.valid_until ? String(row.valid_until) : null,
    maxCertificadosEmpresas:
      row.max_certificados_empresas === null || row.max_certificados_empresas === undefined
        ? null
        : Number(row.max_certificados_empresas),
    certificateCompanyIds: Array.isArray(row.certificate_company_ids)
      ? (row.certificate_company_ids as unknown[]).map(String)
      : [],
    machines: Array.isArray(row.machines)
      ? (row.machines as Record<string, unknown>[]).map((machine) => ({
          id: String(machine.id),
          kind: String(machine.kind ?? 'cookie'),
          nickname: machine.nickname ? String(machine.nickname) : null,
          status: String(machine.status ?? 'active'),
          bound_at: machine.bound_at ? String(machine.bound_at) : null,
          last_seen_at: machine.last_seen_at ? String(machine.last_seen_at) : null,
          revoked_at: machine.revoked_at ? String(machine.revoked_at) : null,
        }))
      : [],
  }
}

export const profilesService = {
  async list(): Promise<ProfileList> {
    const data = await apiRequest<Record<string, unknown>>('/profiles')
    return {
      items: ((data.items as Record<string, unknown>[]) ?? []).map(mapProfile),
      role: (data.role as ProfileRole) ?? 'contador',
      limit: (data.limit as { used: number | null; max: number | null }) ?? {
        used: null,
        max: null,
      },
    }
  },

  async availableCertificates(): Promise<AvailableCertificate[]> {
    const rows = await apiRequest<Record<string, unknown>[]>('/profiles/certificates/available')
    return (rows ?? []).map((row) => ({
      companyId: String(row.company_id ?? ''),
      cnpj: String(row.cnpj ?? ''),
      razaoSocial: String(row.razao_social ?? ''),
      nomeExibicao: String(row.nome_exibicao ?? ''),
      validoAte: row.valido_ate ? String(row.valido_ate) : null,
      fingerprintSha256: row.fingerprint_sha256 ? String(row.fingerprint_sha256) : null,
    }))
  },

  async create(payload: CreateProfilePayload): Promise<{ profile: ManagedProfile; code: string }> {
    const data = await apiRequest<Record<string, unknown>>('/profiles', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
    return {
      profile: mapProfile((data.profile as Record<string, unknown>) ?? {}),
      code: String(data.license_code ?? ''),
    }
  },

  async update(
    userId: string,
    payload: {
      full_name?: string
      status?: string
      max_contadores?: number | null
      max_certificados_empresas?: number | null
      valid_until?: string | null
      days?: number
      certificate_company_ids?: string[]
      permissions?: Record<string, boolean> | null
    },
  ): Promise<ManagedProfile> {
    const data = await apiRequest<Record<string, unknown>>(`/profiles/${userId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    })
    return mapProfile(data)
  },

  async remove(userId: string): Promise<void> {
    await apiRequest(`/profiles/${userId}`, { method: 'DELETE' })
  },

  async resetPassword(userId: string, password: string): Promise<void> {
    await apiRequest(`/profiles/${userId}/password`, {
      method: 'POST',
      body: JSON.stringify({ password }),
    })
  },

  async generateCode(userId: string): Promise<string> {
    const data = await apiRequest<{ code: string }>(`/profiles/${userId}/license-code`, {
      method: 'POST',
    })
    return String(data.code ?? '')
  },

  async machines(userId: string): Promise<ProfileMachine[]> {
    const rows = await apiRequest<Record<string, unknown>[]>(`/profiles/${userId}/machines`)
    return (rows ?? []).map((row) => ({
      id: String(row.id),
      kind: String(row.kind ?? 'cookie'),
      nickname: row.nickname ? String(row.nickname) : null,
      status: String(row.status ?? 'active'),
      bound_at: row.bound_at ? String(row.bound_at) : null,
      last_seen_at: row.last_seen_at ? String(row.last_seen_at) : null,
      revoked_at: row.revoked_at ? String(row.revoked_at) : null,
    }))
  },

  async revokeMachine(userId: string, machineId: string): Promise<void> {
    await apiRequest(`/profiles/${userId}/machines/${machineId}/revoke`, {
      method: 'POST',
    })
  },
}
