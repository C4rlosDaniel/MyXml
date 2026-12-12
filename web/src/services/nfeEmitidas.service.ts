/* NF-e emitida pelo CNPJ — consulta por chave, somente leitura. */

import { apiDownload, apiRequest } from './api.client'
import { isApiConfigured } from './config'
import { formatarChaveNfe, formatarDataNfe } from './nfe.service'

export interface NfeEmitidaNote {
  id: string
  companyId: string
  chave: string
  numero: string
  serie: string
  emitidaEm: string | null
  valor: number
  situacao: 'autorizada' | 'cancelada'
  emitenteCnpj: string
  destinatarioCnpj: string
  storagePath: string | null
}

export interface NfeEmitidaJob {
  id: string
  status: 'executando' | 'concluido' | 'com_erros' | 'falhou' | 'interrompido'
  modo: 'por_chaves' | 'por_periodo'
  dataInicial: string | null
  dataFinal: string | null
  progresso: number
  consultadas: number
  ja_existiam: number
  erros: number
  mensagem: string | null
  log: string | null
  total: number
  indice: number
}

export interface NfeEmitidaPeriodo {
  dataInicial?: string
  dataFinal?: string
}

export interface NfeEmitidaPeriodoResultado {
  iniciada: boolean
  total: number
  mensagem: string | null
  job?: NfeEmitidaJob
}

type NfeRow = Record<string, unknown>

function mapNote(row: NfeRow): NfeEmitidaNote {
  return {
    id: String(row.id),
    companyId: String(row.company_id),
    chave: String(row.chave ?? ''),
    numero: String(row.numero ?? ''),
    serie: String(row.serie ?? ''),
    emitidaEm: row.emitida_em ? String(row.emitida_em) : null,
    valor: Number(row.valor ?? 0),
    situacao: String(row.situacao ?? 'autorizada') as NfeEmitidaNote['situacao'],
    emitenteCnpj: String(row.emitente_cnpj ?? ''),
    destinatarioCnpj: String(row.destinatario_cnpj ?? ''),
    storagePath: row.storage_path ? String(row.storage_path) : null,
  }
}

function mapJob(resposta: NfeRow): NfeEmitidaJob {
  return {
    id: String(resposta.id),
    status: String(resposta.status ?? 'executando') as NfeEmitidaJob['status'],
    modo: String(resposta.modo ?? 'por_chaves') as NfeEmitidaJob['modo'],
    dataInicial: resposta.data_inicial ? String(resposta.data_inicial) : null,
    dataFinal: resposta.data_final ? String(resposta.data_final) : null,
    progresso: Number(resposta.progresso ?? 0),
    consultadas: Number(resposta.consultadas ?? 0),
    ja_existiam: Number(resposta.ja_existiam ?? 0),
    erros: Number(resposta.erros ?? 0),
    mensagem: resposta.mensagem ? String(resposta.mensagem) : null,
    log: resposta.log ? String(resposta.log) : null,
    total: Number(resposta.total ?? 0),
    indice: Number(resposta.indice ?? 0),
  }
}

export const nfeEmitidasService = {
  async list(companyId?: string, periodo?: NfeEmitidaPeriodo): Promise<NfeEmitidaNote[]> {
    if (!isApiConfigured) return []
    const params = new URLSearchParams()
    if (companyId) params.set('company_id', companyId)
    if (periodo?.dataInicial) params.set('data_inicial', periodo.dataInicial)
    if (periodo?.dataFinal) params.set('data_final', periodo.dataFinal)
    const sufixo = params.toString() ? `?${params.toString()}` : ''
    const resposta = await apiRequest<{ items: NfeRow[] }>(`/nfe/emitidas/notes${sufixo}`)
    return (resposta.items ?? []).map(mapNote)
  },

  async start(companyId: string, chaves: string[]): Promise<NfeEmitidaJob> {
    const resposta = await apiRequest<NfeRow>('/nfe/emitidas/consultas', {
      method: 'POST',
      body: JSON.stringify({ company_id: companyId, chaves }),
    })
    return mapJob(resposta)
  },

  async startByPeriod(
    companyId: string,
    dataInicial: string,
    dataFinal: string,
  ): Promise<NfeEmitidaPeriodoResultado> {
    const resposta = await apiRequest<NfeRow>('/nfe/emitidas/consultas/periodo', {
      method: 'POST',
      body: JSON.stringify({
        company_id: companyId,
        data_inicial: dataInicial,
        data_final: dataFinal,
      }),
    })
    return {
      iniciada: Boolean(resposta.iniciada),
      total: Number(resposta.total ?? 0),
      mensagem: resposta.mensagem ? String(resposta.mensagem) : null,
      job: resposta.job ? mapJob(resposta.job as NfeRow) : undefined,
    }
  },

  async getJob(jobId: string): Promise<NfeEmitidaJob> {
    return mapJob(await apiRequest<NfeRow>(`/nfe/emitidas/consultas/${jobId}`))
  },

  async cancelJob(jobId: string): Promise<void> {
    await apiRequest(`/nfe/emitidas/consultas/${jobId}/cancel`, { method: 'POST' })
  },

  async resumeJob(jobId: string): Promise<void> {
    await apiRequest(`/nfe/emitidas/consultas/${jobId}/run`, { method: 'POST' })
  },

  async downloadXml(noteId: string): Promise<void> {
    await apiDownload(`/nfe/emitidas/notes/${noteId}/xml`, `NF-e-emitida-${noteId}.xml`)
  },

  async downloadDanfe(noteId: string): Promise<void> {
    await apiDownload(`/nfe/emitidas/notes/${noteId}/danfe?download=1`, `DANFE-${noteId}.pdf`)
  },

  async check(noteId: string): Promise<{ ok: boolean; resumo: 'ok'|'atencao'|'erro'; itens: { item: string; status: 'ok'|'atencao'|'erro'; detalhe: string }[] }> {
    return apiRequest(`/nfe/emitidas/notes/${noteId}/check`)
  },

  /** Busca o PDF autenticado e devolve uma URL de blob para visualização inline. */
  async getDanfeBlobUrl(noteId: string): Promise<{ url: string; revoke: () => void }> {
    const { apiBaseUrl, isMockMode } = await import('./config')
    const { supabase } = await import('./supabase')
    const headers: Record<string, string> = {}
    if (!isMockMode && supabase) {
      const { data } = await supabase.auth.getSession()
      const token = data.session?.access_token
      if (token) headers.Authorization = `Bearer ${token}`
    }
    const resp = await fetch(`${apiBaseUrl}/nfe/emitidas/notes/${noteId}/danfe`, { headers })
    if (!resp.ok) {
      const body = await resp.json().catch(() => null)
      throw new Error((body && (body.detail || body.message)) || 'Não foi possível abrir o DANFE.')
    }
    const url = URL.createObjectURL(await resp.blob())
    return { url, revoke: () => URL.revokeObjectURL(url) }
  },

  async openDanfe(noteId: string): Promise<void> {
    // Abre a aba ainda no gesto do usuário para não ser bloqueada pelo navegador.
    const win = window.open('', '_blank', 'noopener,noreferrer')
    if (!win) throw new Error('Permita pop-ups para abrir o DANFE.')
    try {
      const { url } = await this.getDanfeBlobUrl(noteId)
      win.location.href = url
      setTimeout(() => URL.revokeObjectURL(url), 60_000)
    } catch (error) {
      win.close()
      throw error
    }
  },
}

export { formatarChaveNfe, formatarDataNfe }
