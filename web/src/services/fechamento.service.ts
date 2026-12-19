export interface FechamentoEmpresa {
  id: string
  cnpj: string
  razao_social: string
  nome_exibicao: string
  busca_automatica_ativa: boolean
  ultima_sincronizacao: string | null
}

export interface FechamentoTipo {
  tipo: 'nfe' | 'nfse' | 'nfce'
  categoria: 'recebidas' | 'emitidas' | 'transportadas'
}

export interface FechamentoGrupoResumo {
  tipo: string
  tipo_label: string
  categoria: string
  categoria_label: string
  total: number
  com_arquivos: number
  somente_metadados: number
}

export interface FechamentoEmpresaResumo {
  company_id: string
  empresa: string
  cnpj: string
  grupos: FechamentoGrupoResumo[]
  total: number
  com_arquivos: number
  somente_metadados: number
}

export interface FechamentoParte {
  tipo: 'nfe' | 'nfse' | 'nfce'
  tipo_label: string
  categoria: 'recebidas' | 'emitidas' | 'transportadas'
  categoria_label: string
  numero: number
  rotulo: string
  total: number
  dias: number[]
}

export interface FechamentoResumo {
  ano: number
  mes: number
  fora_retencao: boolean
  incluir_pdf: boolean
  incluir_relatorio_pdf: boolean
  empresas: FechamentoEmpresaResumo[]
  partes: FechamentoParte[]
  tamanho_parte: number
  total: number
  total_com_arquivos: number
  total_somente_metadados: number
  aviso_retencao: string | null
}

export interface FechamentoParteRef {
  tipo: 'nfe' | 'nfse' | 'nfce'
  categoria: 'recebidas' | 'emitidas' | 'transportadas'
  numero: number
}

export interface FechamentoPayload {
  ano: number
  mes: number
  empresas: string[]
  tipos: FechamentoTipo[]
  incluir_pdf: boolean
  incluir_relatorio_pdf?: boolean
  parte?: FechamentoParteRef
}

import { apiDownload, apiRequest } from './api.client'

export const fechamentoService = {
  async listarEmpresas(): Promise<FechamentoEmpresa[]> {
    const res = await apiRequest<{ items: FechamentoEmpresa[] }>('/fechamento/empresas')
    return res.items ?? []
  },

  async resumo(payload: FechamentoPayload): Promise<FechamentoResumo> {
    return apiRequest<FechamentoResumo>('/fechamento/resumo', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  async download(payload: FechamentoPayload, filename: string): Promise<void> {
    await apiDownload('/fechamento/download', filename, {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  async relatorioPdf(payload: FechamentoPayload, filename: string): Promise<void> {
    await apiDownload('/fechamento/relatorio-pdf', filename, {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  async relatorioExcel(payload: FechamentoPayload, filename: string): Promise<void> {
    await apiDownload('/fechamento/relatorio-excel', filename, {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  async relatoriosZip(payload: FechamentoPayload, filename: string): Promise<void> {
    await apiDownload('/fechamento/relatorios', filename, {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },
}
