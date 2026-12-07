/* DANFE/DANFCE gerado localmente a partir do XML autorizado armazenado. */

import { apiDownload, apiRequest } from './api.client'
import { apiBaseUrl, isApiConfigured } from './config'
import { supabase } from './supabase'

export type DanfeTipo = 'nfce' | 'nfe_recebida' | 'nfe_emitida'

export interface DanfeDados {
  companyId: string
  documentType: string
  documentKey: string
  nivel: string
  modelo?: string
  serie?: string
  numero?: string
  emitida_em?: string | null
  tp_emis?: string
  chave?: string
  emitente?: {
    nome: string
    fantasia: string
    cnpj: string
    ie: string
    endereco: string
    numero: string
    bairro: string
    municipio: string
    uf: string
    cep: string
  }
  consumidor?: { nome: string; cnpj_cpf: string } | null
  itens?: Array<{
    codigo: string
    descricao: string
    quantidade: string
    unidade: string
    valor_unitario: string
    valor_total: string
  }>
  totais?: { produtos: string; desconto: string; frete: string; total: string; tributos: string }
  pagamentos?: Array<{ forma: string; valor: string }>
  qr_code?: string
  url_chave?: string
}

function params(companyId: string, documentType: DanfeTipo, documentKey: string) {
  const q = new URLSearchParams({
    company_id: companyId,
    document_type: documentType,
    document_key: documentKey,
  })
  return q.toString()
}

export const danfeService = {
  async dados(companyId: string, documentType: DanfeTipo, documentKey: string): Promise<DanfeDados> {
    if (!isApiConfigured) throw new Error('DANFE disponível apenas com a API configurada.')
    return apiRequest<DanfeDados>(`/documents/danfe/dados?${params(companyId, documentType, documentKey)}`)
  },

  async downloadPdf(companyId: string, documentType: DanfeTipo, documentKey: string): Promise<void> {
    await apiDownload(
      `/documents/danfe/pdf?download=1&${params(companyId, documentType, documentKey)}`,
      `DANFE-${documentKey}.pdf`,
    )
  },

  async getPdfBlobUrl(companyId: string, documentType: DanfeTipo, documentKey: string): Promise<{ url: string; revoke: () => void }> {
    const headers: Record<string, string> = {}
    if (!isApiConfigured && supabase) {
      const { data } = await supabase.auth.getSession()
      if (data.session?.access_token) headers.Authorization = `Bearer ${data.session.access_token}`
    }
    if (supabase && isApiConfigured) {
      const { data } = await supabase.auth.getSession()
      if (data.session?.access_token) headers.Authorization = `Bearer ${data.session.access_token}`
    }
    const resp = await fetch(
      `${apiBaseUrl}/documents/danfe/pdf?${params(companyId, documentType, documentKey)}`,
      { headers },
    )
    if (!resp.ok) {
      const body = await resp.json().catch(() => null)
      throw new Error((body && (body.detail || body.message)) || 'Não foi possível abrir o DANFE.')
    }
    const url = URL.createObjectURL(await resp.blob())
    return { url, revoke: () => URL.revokeObjectURL(url) }
  },

  async downloadZip(companyId: string, itens: Array<{ documentType: DanfeTipo; documentKey: string }>): Promise<void> {
    await apiDownload('/documents/danfe/zip', 'danfes.zip', {
      method: 'POST',
      body: JSON.stringify({
        company_id: companyId,
        items: itens.map((i) => ({ document_type: i.documentType, document_key: i.documentKey })),
      }),
    })
  },
}
