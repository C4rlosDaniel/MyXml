/* NF-e emitida pelo CNPJ — consulta por chave, somente leitura. */

import { apiDownload, apiRequest, apiUpload } from './api.client'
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
  modo: 'por_chaves' | 'por_periodo' | 'automatico'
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

export interface NfeEmitidaLoteResultado {
  ok: boolean
  recebidas: number
  validas: number
  novas: number
  duplicadas: number
  rejeitadas: number
  restantes: number
  emAndamento: boolean
  mensagem: string | null
  job: NfeEmitidaJob | null
  detalhes: { chave: string; motivo: string }[]
}

export interface NfeEmitidaIntegracaoToken {
  id: string
  prefixo: string
  label: string | null
  criadoEm: string | null
  ultimoUsoEm: string | null
}

export interface NfeEmitidaUltimaIngestao {
  id: string
  origem: string
  nomeArquivo: string | null
  recebidas: number
  validas: number
  novas: number
  duplicadas: number
  rejeitadas: number
  mensagem: string | null
  criadoEm: string | null
}

export interface NfeEmitidaIntegracao {
  token: NfeEmitidaIntegracaoToken | null
  ultimaIngestao: NfeEmitidaUltimaIngestao | null
  endpoint: string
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

function mapLote(resposta: NfeRow): NfeEmitidaLoteResultado {
  const detalhes = Array.isArray(resposta.detalhes)
    ? resposta.detalhes.map((item) => {
        const linha = item as NfeRow
        return { chave: String(linha.chave ?? ''), motivo: String(linha.motivo ?? '') }
      })
    : []
  return {
    ok: Boolean(resposta.ok),
    recebidas: Number(resposta.recebidas ?? 0),
    validas: Number(resposta.validas ?? 0),
    novas: Number(resposta.novas ?? 0),
    duplicadas: Number(resposta.duplicadas ?? 0),
    rejeitadas: Number(resposta.rejeitadas ?? 0),
    restantes: Number(resposta.restantes ?? 0),
    emAndamento: Boolean(resposta.em_andamento),
    mensagem: resposta.mensagem ? String(resposta.mensagem) : null,
    job: resposta.job ? mapJob(resposta.job as NfeRow) : null,
    detalhes,
  }
}

function mapIntegracao(resposta: NfeRow): NfeEmitidaIntegracao {
  const brutoToken = resposta.token as NfeRow | null
  const brutoUltima = resposta.ultima_ingestao as NfeRow | null
  return {
    token: brutoToken
      ? {
          id: String(brutoToken.id),
          prefixo: String(brutoToken.token_prefix ?? ''),
          label: brutoToken.label ? String(brutoToken.label) : null,
          criadoEm: brutoToken.created_at ? String(brutoToken.created_at) : null,
          ultimoUsoEm: brutoToken.last_used_at ? String(brutoToken.last_used_at) : null,
        }
      : null,
    ultimaIngestao: brutoUltima
      ? {
          id: String(brutoUltima.id),
          origem: String(brutoUltima.origem ?? ''),
          nomeArquivo: brutoUltima.nome_arquivo ? String(brutoUltima.nome_arquivo) : null,
          recebidas: Number(brutoUltima.total_recebidas ?? 0),
          validas: Number(brutoUltima.total_validas ?? 0),
          novas: Number(brutoUltima.total_novas ?? 0),
          duplicadas: Number(brutoUltima.total_duplicadas ?? 0),
          rejeitadas: Number(brutoUltima.total_rejeitadas ?? 0),
          mensagem: brutoUltima.mensagem ? String(brutoUltima.mensagem) : null,
          criadoEm: brutoUltima.created_at ? String(brutoUltima.created_at) : null,
        }
      : null,
    endpoint: String(resposta.endpoint ?? '/nfe/emitidas/ingest'),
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

  async importarLote(companyId: string, arquivo: File): Promise<NfeEmitidaLoteResultado> {
    const form = new FormData()
    form.set('company_id', companyId)
    form.set('arquivo', arquivo)
    return mapLote(await apiUpload<NfeRow>('/nfe/emitidas/importar-lote', form))
  },

  async integracao(companyId: string): Promise<NfeEmitidaIntegracao> {
    return mapIntegracao(
      await apiRequest<NfeRow>(
        `/nfe/emitidas/integracao?company_id=${encodeURIComponent(companyId)}`,
      ),
    )
  },

  async gerarToken(
    companyId: string,
    label?: string,
  ): Promise<{ token: string; prefixo: string; aviso: string }> {
    const resposta = await apiRequest<NfeRow>('/nfe/emitidas/integracao/token', {
      method: 'POST',
      body: JSON.stringify({ company_id: companyId, label }),
    })
    return {
      token: String(resposta.token ?? ''),
      prefixo: String(resposta.prefixo ?? ''),
      aviso: String(resposta.aviso ?? ''),
    }
  },

  async revogarToken(companyId: string): Promise<void> {
    await apiRequest(
      `/nfe/emitidas/integracao/token?company_id=${encodeURIComponent(companyId)}`,
      { method: 'DELETE' },
    )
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
