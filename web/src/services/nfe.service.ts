/* NF-e recebida (Ambiente Nacional) — somente consulta/download. */

import { formatDate } from '@/lib/masks'
import { apiDownload, apiRequest } from './api.client'
import { isApiConfigured } from './config'

export interface NfeNote {
  id: string
  companyId: string
  nsu: number
  chave: string
  numero: string
  serie: string
  emitidaEm: string | null
  valor: number
  situacao: 'autorizada' | 'cancelada'
  emitenteCnpj: string
  destinatarioCnpj: string
  storagePath: string | null
  eventos: string | null
}

export interface NfeJob {
  id: string
  status: 'executando' | 'concluido' | 'com_erros' | 'falhou' | 'interrompido'
  progresso: number
  baixadas: number
  ja_existiam: number
  erros: number
  mensagem: string | null
  log: string | null
  nsuIni: number
  nsuFim: number
}

export interface NfeThrottleState {
  liberadoEm: string | null
  liberadoAs: string | null
  bloqueado: boolean
  ultimoCstat: string | null
  consecutive656: number
  motivo: string | null
  pausado: boolean
}

type NfeRow = Record<string, unknown>

function mapNote(row: NfeRow): NfeNote {
  return {
    id: String(row.id),
    companyId: String(row.company_id),
    nsu: Number(row.nsu),
    chave: String(row.chave ?? ''),
    numero: String(row.numero ?? ''),
    serie: String(row.serie ?? ''),
    emitidaEm: row.emitida_em ? String(row.emitida_em) : null,
    valor: Number(row.valor ?? 0),
    situacao: String(row.situacao ?? 'autorizada') as NfeNote['situacao'],
    emitenteCnpj: String(row.emitente_cnpj ?? ''),
    destinatarioCnpj: String(row.destinatario_cnpj ?? ''),
    storagePath: row.storage_path ? String(row.storage_path) : null,
    eventos: row.eventos ? String(row.eventos) : null,
  }
}

function mapJob(resposta: NfeRow): NfeJob {
  return {
    id: String(resposta.id),
    status: String(resposta.status ?? 'executando') as NfeJob['status'],
    progresso: Number(resposta.progresso ?? 0),
    baixadas: Number(resposta.baixadas ?? 0),
    ja_existiam: Number(resposta.ja_existiam ?? 0),
    erros: Number(resposta.erros ?? 0),
    mensagem: resposta.mensagem ? String(resposta.mensagem) : null,
    log: resposta.log ? String(resposta.log) : null,
    nsuIni: Number(resposta.nsu_ini ?? 0),
    nsuFim: Number(resposta.nsu_fim ?? 0),
  }
}

export function formatarChaveNfe(chave: string): string {
  return chave.replace(/(\d{4})(\d{3})(\d{3})(\d{4})(\d{4})(\d{4})(\d{4})/, '$1 $2 $3 $4 $5 $6 $7')
}

export function formatarDataNfe(data: string | null): string {
  return data ? formatDate(data) : '—'
}

export const nfeService = {
  async config(): Promise<{ habilitado: boolean; ambiente: string }> {
    if (!isApiConfigured) return { habilitado: false, ambiente: 'homologacao' }
    return apiRequest('/nfe/config')
  },

  async throttle(companyId: string): Promise<NfeThrottleState> {
    if (!isApiConfigured || !companyId) {
      return { liberadoEm: null, liberadoAs: null, bloqueado: false, ultimoCstat: null, consecutive656: 0, motivo: null, pausado: false }
    }
    const r = await apiRequest<Record<string, unknown>>(`/nfe/throttle?company_id=${encodeURIComponent(companyId)}`)
    return {
      liberadoEm: (r.liberado_em as string | null) ?? null,
      liberadoAs: (r.liberado_as as string | null) ?? null,
      bloqueado: Boolean(r.bloqueado),
      ultimoCstat: (r.ultimo_cstat as string | null) ?? null,
      consecutive656: Number(r.consecutive_656 ?? 0),
      motivo: (r.motivo as string | null) ?? null,
      pausado: Boolean(r.pausado),
    }
  },

  async list(companyId?: string): Promise<NfeNote[]> {
    if (!isApiConfigured) return []
    const sufixo = companyId ? `?company_id=${encodeURIComponent(companyId)}` : ''
    const resposta = await apiRequest<{ items: NfeRow[] }>(`/nfe/notes${sufixo}`)
    return (resposta.items ?? []).map(mapNote)
  },

  async startDownload(companyId: string, nsuIni?: number, nsuFim?: number): Promise<NfeJob> {
    const resposta = await apiRequest<NfeRow>('/nfe/downloads', {
      method: 'POST',
      body: JSON.stringify({
        company_id: companyId,
        nsu_ini: nsuIni ?? 0,
        nsu_fim: nsuFim ?? 0,
      }),
    })
    return mapJob(resposta)
  },

  async getJob(jobId: string): Promise<NfeJob> {
    return mapJob(await apiRequest<NfeRow>(`/nfe/downloads/${jobId}`))
  },

  async cancelJob(jobId: string): Promise<void> {
    await apiRequest(`/nfe/downloads/${jobId}/cancel`, { method: 'POST' })
  },

  async resumeJob(jobId: string): Promise<void> {
    await apiRequest(`/nfe/downloads/${jobId}/run`, { method: 'POST' })
  },

  async downloadXml(noteId: string): Promise<void> {
    await apiDownload(`/nfe/notes/${noteId}/xml`, `NF-e-${noteId}.xml`)
  },
}
