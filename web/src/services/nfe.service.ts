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
  documentoNivel: 'completo' | 'resumo'
  origem: string | null
  statusSefaz: string | null
  motivoSefaz: string | null
  protocoloSefaz: string | null
  contingenciaTipo: string | null
  xmlDisponivel: boolean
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

export interface NfeImportResult {
  ok: boolean
  tabela: string
  chave: string
  storage_path: string
  avisos?: string[]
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
    documentoNivel: String(row.documento_nivel ?? 'completo') as NfeNote['documentoNivel'],
    origem: row.origem ? String(row.origem) : null,
    statusSefaz: row.status_sefaz ? String(row.status_sefaz) : null,
    motivoSefaz: row.motivo_sefaz ? String(row.motivo_sefaz) : null,
    protocoloSefaz: row.protocolo_sefaz ? String(row.protocolo_sefaz) : null,
    contingenciaTipo: row.contingencia_tipo ? String(row.contingencia_tipo) : null,
    xmlDisponivel: Boolean(row.xml_disponivel ?? row.storage_path),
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

  async certificateCheck(companyId: string): Promise<{
    cadastrado: boolean
    valido: boolean
    podeConsultar: boolean
    podeConsultarEmitidas: boolean
    cnpj?: string
    titular?: string
    emissor?: string
    validoAte?: string
    diasParaVencer?: number
    vencido?: boolean
    ambienteConfigurado?: string
    ambienteDetectado?: string
    ambienteCompativel?: boolean
    comunicaComSefaz?: boolean
    mensagemSefaz?: string
    mensagem?: string
  }> {
    const r = await apiRequest<Record<string, unknown>>(`/nfe/certificate-check?company_id=${encodeURIComponent(companyId)}`)
    return {
      cadastrado: Boolean(r.cadastrado),
      valido: Boolean(r.valido),
      podeConsultar: Boolean(r.pode_consultar),
      podeConsultarEmitidas: Boolean(r.pode_consultar_emitidas),
      cnpj: r.cnpj ? String(r.cnpj) : undefined,
      titular: r.titular ? String(r.titular) : undefined,
      emissor: r.emissor ? String(r.emissor) : undefined,
      validoAte: r.valido_ate ? String(r.valido_ate) : undefined,
      diasParaVencer: r.dias_para_vencer != null ? Number(r.dias_para_vencer) : undefined,
      vencido: Boolean(r.vencido),
      ambienteConfigurado: r.ambiente_configurado ? String(r.ambiente_configurado) : undefined,
      ambienteDetectado: r.ambiente_detectado ? String(r.ambiente_detectado) : undefined,
      ambienteCompativel: Boolean(r.ambiente_compativel),
      comunicaComSefaz: Boolean(r.comunica_com_sefaz),
      mensagemSefaz: r.mensagem_sefaz ? String(r.mensagem_sefaz) : undefined,
      mensagem: r.mensagem ? String(r.mensagem) : undefined,
    }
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

  async list(companyId?: string, period?: string): Promise<NfeNote[]> {
    if (!isApiConfigured) return []
    const params = new URLSearchParams()
    if (companyId) params.set('company_id', companyId)
    if (period) params.set('period', period)
    const sufixo = params.toString() ? `?${params.toString()}` : ''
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

  async importXml(companyId: string, xml: string): Promise<NfeImportResult> {
    return apiRequest<NfeImportResult>('/nfe/import-xml', {
      method: 'POST',
      body: JSON.stringify({ company_id: companyId, xml }),
    })
  },

  async manifestar(companyId: string, chave: string, tpEvento: string, justificativa?: string) {
    return apiRequest('/nfe/manifestacao', {
      method: 'POST',
      body: JSON.stringify({ company_id: companyId, chave, tp_evento: tpEvento, justificativa: justificativa || undefined }),
    })
  },

  async reconsultarPendencia(companyId: string, chave: string) {
    return apiRequest('/nfe/pendencias/reconsultar', {
      method: 'POST',
      body: JSON.stringify({ company_id: companyId, chave }),
    })
  },
}
