/* DANFE/DANFCE gerado localmente a partir do XML autorizado armazenado. */

import { apiDownload, apiRequest } from './api.client'
import { apiBaseUrl, isApiConfigured } from './config'
import { supabase } from './supabase'

export type DanfeTipo = 'nfce' | 'nfe_recebida' | 'nfe_emitida' | 'nfse'

export interface DanfeDados {
  companyId: string
  documentType: string
  documentKey: string
  nivel: string
  disponivel?: boolean
  estado?: string
  titulo_estado?: string
  mensagem_estado?: string
  pode_baixar_xml?: boolean
  modelo?: string
  serie?: string
  numero?: string
  emitida_em?: string | null
  chave?: string
  emitente?: {
    nome: string
    fantasia: string
    cnpj: string
    ie: string
    endereco?: Record<string, string>
    numero?: string
    bairro?: string
    municipio?: string
    uf?: string
    cep?: string
    endereco_completo?: string
  }
  destinatario?: {
    nome?: string
    fantasia?: string
    cnpj?: string
    cpf?: string
    ie?: string
    iest?: string
    endereco?: Record<string, string>
  } | null
  consumidor?: { nome: string; cnpj_cpf: string } | null
  itens?: Array<{
    numero?: string
    codigo: string
    descricao: string
    quantidade: string
    unidade: string
    valor_unitario: string
    valor_total: string
    informacao_adicional?: string
    ncm?: string
    cfop?: string
    cst?: string
    csosn?: string
    vBC?: string
    vICMS?: string
    pICMS?: string
    vIPI?: string
    pIPI?: string
    desconto?: string
  }>
  totais?: Record<string, string>
  pagamentos?: Array<{ codigo?: string; forma: string; valor: string }>
  troco?: string
  tipo_emissao?: string
  qr_code?: string
  qr_code_image?: string | null
  barcode_image?: string | null
  url_chave?: string
  protocolo?: { numero?: string; recebido_em?: string; cstat?: string; motivo?: string }
  tipo_operacao?: string
  natureza_operacao?: string
  saida_entrada_em?: string | null
  transportador?: Record<string, string> | null
  frete?: string
  veiculo?: Record<string, string> | null
  volumes?: Array<Record<string, string>>
  fatura?: Record<string, string> | null
  duplicatas?: Array<Record<string, string>>
  informacoes_complementares?: string
  informacoes_fisco?: string
  ambiente?: string
  status?: string
  // NFS-e
  competencia?: string | null
  situacao?: string
  prestador?: { nome?: string; cnpj_cpf?: string }
  tomador?: { nome?: string; cnpj_cpf?: string }
  intermediario?: { nome?: string; cnpj_cpf?: string } | null
  servico?: { descricao?: string; codigo?: string; municipio?: string; uf?: string }
  valores?: { servicos?: string; deducoes?: string; base_calculo?: string; iss?: string; iss_retido?: string; liquido?: string }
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
    const prefixo = documentType === 'nfse' ? 'DANFSe' : 'DANFE'
    await apiDownload(
      `/documents/danfe/pdf?download=1&${params(companyId, documentType, documentKey)}`,
      `${prefixo}-${documentKey}.pdf`,
    )
  },

  async downloadXml(companyId: string, documentType: DanfeTipo, documentKey: string): Promise<void> {
    await apiDownload(
      `/documents/danfe/xml?${params(companyId, documentType, documentKey)}`,
      `${documentType === 'nfce' ? 'NFC-e' : 'NF-e'}-${documentKey}.xml`,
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
