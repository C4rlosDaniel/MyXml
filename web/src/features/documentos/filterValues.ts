import { EMPTY_FILTERS, type DateFieldKey, type FilterValues } from './documentConfig'

const ARRAYS = {
  status: 'status',
  cfop: 'cfop',
  evento: 'evento',
  citada_como: 'citada_como',
  codigo_servico: 'codigo_servico',
  tag_ids: 'tag_ids',
} as const

export function toDateInput(date: Date): string {
  return date.toISOString().slice(0, 10)
}

export function isoDaysAgo(days: number): string {
  const data = new Date()
  data.setHours(12, 0, 0, 0)
  data.setDate(data.getDate() - days)
  return toDateInput(data)
}

export function formatDateBR(value: string | null | undefined): string {
  if (!value) return ''
  const iso = String(value).slice(0, 10)
  const [ano, mes, dia] = iso.split('-')
  return ano && mes && dia ? `${dia}/${mes}/${ano}` : String(value)
}

export function parseFilterValues(params: URLSearchParams): FilterValues {
  const lista = (campo: string) => params.getAll(campo).flatMap((v) => v.split(',')).map((v) => v.trim()).filter(Boolean)
  const texto = (campo: string) => (params.get(campo) ?? '').trim()
  return {
    status: lista(ARRAYS.status),
    numero: texto('numero'),
    serie: texto('serie'),
    valorMin: texto('valor_min'),
    valorMax: texto('valor_max'),
    chave: texto('chave'),
    origem: texto('origem'),
    consumidorDocumento: texto('consumidor_documento'),
    formaPagamento: texto('forma_pagamento'),
    emitente: texto('emitente'),
    destinatario: texto('destinatario'),
    cfops: lista(ARRAYS.cfop),
    finalidade: texto('finalidade'),
    tipoOperacao: texto('tipo_operacao'),
    natureza: texto('natureza_operacao'),
    eventos: lista(ARRAYS.evento),
    nivel: texto('nivel'),
    modalidadeFrete: texto('modalidade_frete'),
    transportador: texto('transportador'),
    citadaComo: lista(ARRAYS.citada_como),
    manifestacao: texto('manifestacao'),
    prestador: texto('prestador'),
    tomador: texto('tomador'),
    intermediario: texto('intermediario'),
    municipio: texto('municipio'),
    codigoServico: lista(ARRAYS.codigo_servico),
    issRetido: texto('iss_retido') === 'sim' ? 'sim' : texto('iss_retido') === 'nao' ? 'nao' : '',
    aliquotaMin: texto('aliquota_min'),
    aliquotaMax: texto('aliquota_max'),
    tagIds: lista(ARRAYS.tag_ids),
    tagMode: params.get('tag_mode') === 'all' ? 'all' : 'any',
    untagged: params.get('untagged') === 'true',
  }
}

export function writeFilterValues(params: URLSearchParams, values: FilterValues): void {
  const setTexto = (campo: string, valor: string) => {
    if (valor.trim()) params.set(campo, valor.trim())
    else params.delete(campo)
  }
  const setLista = (campo: string, valores: string[]) => {
    params.delete(campo)
    for (const valor of valores) if (valor.trim()) params.append(campo, valor.trim())
  }
  setLista(ARRAYS.status, values.status)
  setTexto('numero', values.numero)
  setTexto('serie', values.serie)
  setTexto('valor_min', values.valorMin)
  setTexto('valor_max', values.valorMax)
  setTexto('chave', values.chave)
  setTexto('origem', values.origem)
  setTexto('consumidor_documento', values.consumidorDocumento)
  setTexto('forma_pagamento', values.formaPagamento)
  setTexto('emitente', values.emitente)
  setTexto('destinatario', values.destinatario)
  setLista(ARRAYS.cfop, values.cfops)
  setTexto('finalidade', values.finalidade)
  setTexto('tipo_operacao', values.tipoOperacao)
  setTexto('natureza_operacao', values.natureza)
  setLista(ARRAYS.evento, values.eventos)
  setTexto('nivel', values.nivel)
  setTexto('modalidade_frete', values.modalidadeFrete)
  setTexto('transportador', values.transportador)
  setLista(ARRAYS.citada_como, values.citadaComo)
  setTexto('manifestacao', values.manifestacao)
  setTexto('prestador', values.prestador)
  setTexto('tomador', values.tomador)
  setTexto('intermediario', values.intermediario)
  setTexto('municipio', values.municipio)
  setLista(ARRAYS.codigo_servico, values.codigoServico)
  setTexto('iss_retido', values.issRetido)
  setTexto('aliquota_min', values.aliquotaMin)
  setTexto('aliquota_max', values.aliquotaMax)
  setLista(ARRAYS.tag_ids, values.tagIds)
  if (values.tagMode === 'all') params.set('tag_mode', 'all')
  else params.delete('tag_mode')
  if (values.untagged) params.set('untagged', 'true')
  else params.delete('untagged')
}

export function filterValuesAreEmpty(values: FilterValues): boolean {
  return JSON.stringify(values) === JSON.stringify(EMPTY_FILTERS)
}

interface ActiveOptions {
  dateField: DateFieldKey
  defaultDateField: DateFieldKey
  issueFrom: string
  issueTo: string
  defaultFrom: string
  defaultTo: string
}

/** Conta grupos de filtro ativos; o período padrão de 90 dias não conta. */
export function countActiveFilters(values: FilterValues, _options?: ActiveOptions): number {
  let total = 0
  for (const [chave, valor] of Object.entries(values)) {
    if (chave === 'tagMode') continue
    if (Array.isArray(valor)) {
      if (valor.length > 0) total += 1
    } else if (typeof valor === 'boolean') {
      if (valor) total += 1
    } else if (String(valor).trim()) {
      total += 1
    }
  }
  // O período é sempre exibido e não conta como filtro ativo (regra da UI).
  return total
}

export function normalizeDigits(value: string): string {
  return value.replace(/\D/g, '')
}

export function formatCpfCnpj(value: string): string {
  const d = normalizeDigits(value).slice(0, 14)
  if (d.length <= 11) {
    return d
      .replace(/^(\d{3})(\d)/, '$1.$2')
      .replace(/^(\d{3})\.(\d{3})(\d)/, '$1.$2.$3')
      .replace(/\.(\d{3})(\d)/, '.$1-$2')
  }
  return d
    .replace(/^(\d{2})(\d)/, '$1.$2')
    .replace(/^(\d{2})\.(\d{3})(\d)/, '$1.$2.$3')
    .replace(/\.(\d{3})(\d)/, '.$1/$2')
    .replace(/(\d{4})(\d)/, '$1-$2')
}

export function formatChave(value: string): string {
  return normalizeDigits(value).slice(0, 44).replace(/(\d{4})(?=\d)/g, '$1 ')
}
