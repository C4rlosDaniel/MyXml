/* SPED Fiscal (EFD ICMS/IPI) — API isolada, geração manual no PVA. */

import { apiDownload, apiRequest } from './api.client'
import { isApiConfigured } from './config'

export type SpedSeverity = 'bloqueante' | 'alerta' | 'informativo'
export type SpedRunStatus =
  | 'executando'
  | 'concluido'
  | 'com_erros'
  | 'com_bloqueios'
  | 'falhou'
export type SpedFileStatus = 'gerado' | 'validado' | 'transmitido' | 'rejeitado'

export interface SpedConfig {
  habilitado: boolean
  captura_habilitada: boolean
  layout_atual: string
  fontes: Record<string, string>
  transmissao: string
  aviso: string
}

export interface SpedEmpresa {
  id: string
  cnpj: string
  razao_social: string
  nome_exibicao: string | null
}

export interface SpedPeriodo {
  id: string
  company_id: string
  ano: number
  mes: number
  dt_ini: string
  dt_fim: string
  status: string
  layout_versao: string
  cod_fin: string
}

export interface SpedPerfil {
  id?: string
  company_id?: string
  uf: string
  ie: string
  im: string | null
  cod_mun: string
  perfil: 'A' | 'B' | 'C'
  ind_ativ: '0' | '1'
  cod_fin: '0' | '1'
  layout_versao: string
  regime: 'simples' | 'normal'
  fantasia: string | null
  cep: string | null
  endereco: string | null
  numero: string | null
  complemento: string | null
  bairro: string | null
  telefone: string | null
  email: string | null
  responsavel_nome: string | null
  responsavel_cpf: string | null
  responsavel_crc: string | null
  captura_automatica: boolean
}

export interface SpedCertificado {
  valido_ate?: string | null
  cnpj?: string | null
  titular?: string | null
}

export interface SpedRun {
  id: string
  status: SpedRunStatus
  total?: number
  normalized?: number
  ignored?: number
  errors?: number
  blocking?: number
  warnings?: number | string[]
  informational?: number
  log?: string | null
  started_at?: string
  finished_at?: string | null
  total_linhas?: number
  file_id?: string | null
  totals?: Record<string, string>
  warnings_json?: unknown
}

export interface SpedStatus {
  habilitado: boolean
  mensagem?: string
  empresa?: SpedEmpresa
  periodo?: SpedPeriodo
  perfil?: SpedPerfil
  certificado?: SpedCertificado | null
  fontes?: Record<string, number>
  fontes_label?: Record<string, string>
  normalizados?: Record<string, number>
  total_normalizados?: number
  ultima_normalizacao?: SpedRun | null
  ultima_auditoria?: (SpedRun & { open_alerts?: number }) | null
  ultima_geracao?: SpedRun | null
  ultimo_arquivo?: SpedFile | null
  avisos?: string[]
  layout_atual?: string
}

export interface SpedDocument {
  id: string
  source: string
  source_id?: string | null
  chave: string
  modelo: string
  serie: string
  numero: string
  dh_emi: string | null
  situacao: string
  source_situacao: string | null
  valor: number
  emitente_cnpj: string | null
  emitente_nome: string | null
  destinatario_cnpj: string | null
  destinatario_nome: string | null
  storage_path: string | null
  parse_error: string | null
}

export interface SpedFinding {
  id: string
  run_id: string
  document_id: string | null
  item_id: string | null
  code: string
  severity: SpedSeverity
  title: string
  description: string
  field: string | null
  suggestion: string | null
  status: 'aberto' | 'confirmado' | 'ignorado'
  created_at: string
}

export interface SpedFile {
  id: string
  version: number
  filename: string
  status: SpedFileStatus
  hash: string
  storage_path: string | null
  recibo: string | null
  mensagem: string | null
  transmitted_at: string | null
  created_at: string
  updated_at?: string
}

function requireApi(): void {
  if (!isApiConfigured) {
    throw new Error('A API não está configurada. Configure VITE_API_URL para usar o SPED.')
  }
}

function query(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') search.set(key, String(value))
  }
  return search.toString()
}

export const spedService = {
  async config(): Promise<SpedConfig> {
    if (!isApiConfigured) {
      return {
        habilitado: false,
        captura_habilitada: false,
        layout_atual: '020',
        fontes: {},
        transmissao: 'manual_pva',
        aviso: 'API não configurada.',
      }
    }
    return apiRequest<SpedConfig>('/sped/config')
  },

  async status(companyId: string, period: string): Promise<SpedStatus> {
    requireApi()
    return apiRequest<SpedStatus>(`/sped/status?${query({ company_id: companyId, period })}`)
  },

  async profile(companyId: string): Promise<SpedPerfil> {
    requireApi()
    return apiRequest<SpedPerfil>(`/sped/profile?${query({ company_id: companyId })}`)
  },

  async saveProfile(companyId: string, perfil: Partial<SpedPerfil>): Promise<SpedPerfil> {
    requireApi()
    return apiRequest<SpedPerfil>('/sped/profile', {
      method: 'PUT',
      body: JSON.stringify({ company_id: companyId, ...perfil }),
    })
  },

  async documents(companyId: string, period: string): Promise<SpedDocument[]> {
    requireApi()
    const resposta = await apiRequest<{ items: SpedDocument[] }>(
      `/sped/documents?${query({ company_id: companyId, period })}`,
    )
    return resposta.items ?? []
  },

  async normalize(companyId: string, period: string): Promise<SpedRun> {
    requireApi()
    return apiRequest<SpedRun>('/sped/normalize', {
      method: 'POST',
      body: JSON.stringify({ company_id: companyId, period }),
    })
  },

  async audit(companyId: string, period: string): Promise<SpedRun> {
    requireApi()
    return apiRequest<SpedRun>('/sped/audit', {
      method: 'POST',
      body: JSON.stringify({ company_id: companyId, period }),
    })
  },

  async getAudit(
    companyId: string,
    period: string,
  ): Promise<{ run: SpedRun | null; findings: SpedFinding[] }> {
    requireApi()
    return apiRequest<{ run: SpedRun | null; findings: SpedFinding[] }>(
      `/sped/audit?${query({ company_id: companyId, period })}`,
    )
  },

  async resolveFinding(
    companyId: string,
    findingId: string,
    status: 'confirmado' | 'ignorado',
  ): Promise<SpedFinding> {
    requireApi()
    return apiRequest<SpedFinding>(`/sped/findings/${findingId}/resolve`, {
      method: 'POST',
      body: JSON.stringify({ company_id: companyId, status }),
    })
  },

  async generate(companyId: string, period: string): Promise<SpedRun> {
    requireApi()
    return apiRequest<SpedRun>('/sped/generate', {
      method: 'POST',
      body: JSON.stringify({ company_id: companyId, period }),
    })
  },

  async getRun(
    tipo: 'normalizacao' | 'auditoria' | 'geracao',
    runId: string,
    companyId: string,
  ): Promise<SpedRun> {
    requireApi()
    return apiRequest<SpedRun>(
      `/sped/runs/${tipo}/${runId}?${query({ company_id: companyId })}`,
    )
  },

  async files(companyId: string, period: string): Promise<SpedFile[]> {
    requireApi()
    const resposta = await apiRequest<{ items: SpedFile[] }>(
      `/sped/files?${query({ company_id: companyId, period })}`,
    )
    return resposta.items ?? []
  },

  async downloadFile(fileId: string, companyId: string, filename: string): Promise<void> {
    requireApi()
    await apiDownload(
      `/sped/files/${fileId}/download?${query({ company_id: companyId })}`,
      filename,
    )
  },

  async updateFileStatus(
    companyId: string,
    fileId: string,
    status: SpedFileStatus,
    recibo?: string,
    mensagem?: string,
  ): Promise<SpedFile> {
    requireApi()
    return apiRequest<SpedFile>(`/sped/files/${fileId}/status`, {
      method: 'POST',
      body: JSON.stringify({ company_id: companyId, status, recibo, mensagem }),
    })
  },

  async capture(companyId: string, period: string): Promise<{ status: string; mensagem: string }> {
    requireApi()
    return apiRequest<{ status: string; mensagem: string }>('/sped/capture', {
      method: 'POST',
      body: JSON.stringify({ company_id: companyId, period, confirmar: true }),
    })
  },
}
