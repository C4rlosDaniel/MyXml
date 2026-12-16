export type UserRole = 'admin' | 'gestor' | 'contador'
export type LicenseStatus = 'pendente' | 'ativo' | 'bloqueado' | 'expirado'

export interface Profile {
  id: string
  fullName: string
  email: string
  cnpjResponsavel?: string | null
  role: UserRole
  createdAt: string
  permissions?: Record<string, boolean> | null
  createdBy?: string | null
  maxContadores?: number | null
  deviceBindingRequired?: boolean
}

export interface License {
  id: string
  userId: string
  userName: string
  userEmail: string
  status: LicenseStatus
  validUntil: string | null
  activatedBy: string | null
  maxCertificadosEmpresas?: number | null
  createdAt: string
  updatedAt: string
}

export interface Company {
  id: string
  cnpj: string
  razaoSocial: string
  nomeExibicao: string | null
  certValidade: string | null
  createdAt: string
}

export type NoteStatus =
  | 'rascunho'
  | 'enviada'
  | 'autorizada'
  | 'rejeitada'
  | 'cancelada'
  | 'substituida'
  | 'denegada'
  | 'rejeitada'
  | 'pendente_xml'

export interface Note {
  id: string
  companyId: string
  clientName?: string
  chave: string
  numero: string
  serie: string
  modelo: string
  emitidaEm: string
  valor: number
  situacao: NoteStatus
}
