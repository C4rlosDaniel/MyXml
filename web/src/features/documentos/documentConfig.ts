import type { DocumentType } from '@/services/tags.service'

export type FieldKey = 'conteudo' | 'nome_cnpj' | 'chave' | 'numero'

export type FilterSection = 'principais' | 'avancados' | 'etiquetas'

export type FilterKey =
  | 'status'
  | 'numero'
  | 'serie'
  | 'valor'
  | 'chave'
  | 'origem'
  | 'consumidor_documento'
  | 'forma_pagamento'
  | 'emitente'
  | 'destinatario'
  | 'cfop'
  | 'finalidade'
  | 'tipo_operacao'
  | 'natureza_operacao'
  | 'eventos'
  | 'nivel'
  | 'modalidade_frete'
  | 'transportador'
  | 'citada_como'
  | 'manifestacao'
  | 'prestador'
  | 'tomador'
  | 'intermediario'
  | 'municipio'
  | 'codigo_servico'
  | 'iss_retido'
  | 'aliquota'
  | 'tags'

export type FilterKind = 'multi' | 'select' | 'text' | 'masked' | 'number-range' | 'tags'

export interface FilterOption {
  value: string
  label: string
  count?: number
}

export type FacetKey =
  | 'statuses'
  | 'cfops'
  | 'eventos'
  | 'finalidades'
  | 'niveis'
  | 'formas_pagamento'
  | 'tipos_operacao'
  | 'naturezas'
  | 'modalidades_frete'
  | 'citadas_como'
  | 'municipios'
  | 'codigos_servico'
  | 'transportadores'

export interface FilterField {
  key: FilterKey
  label: string
  kind: FilterKind
  section: FilterSection
  options?: FilterOption[]
  optionsFrom?: FacetKey
  capability?: string
  placeholder?: string
  mask?: 'cpf_cnpj' | 'chave'
  hint?: string
}

export type DateFieldKey = 'emitida_em' | 'autorizada_em' | 'created_at' | 'competencia'

export interface DateFieldOption {
  value: DateFieldKey
  label: string
  capability?: string
}

export interface FilterValues {
  status: string[]
  numero: string
  serie: string
  valorMin: string
  valorMax: string
  chave: string
  origem: string
  consumidorDocumento: string
  formaPagamento: string
  emitente: string
  destinatario: string
  cfops: string[]
  finalidade: string
  tipoOperacao: string
  natureza: string
  eventos: string[]
  nivel: string
  modalidadeFrete: string
  transportador: string
  citadaComo: string[]
  manifestacao: string
  prestador: string
  tomador: string
  intermediario: string
  municipio: string
  codigoServico: string[]
  issRetido: '' | 'sim' | 'nao'
  aliquotaMin: string
  aliquotaMax: string
  tagIds: string[]
  tagMode: 'any' | 'all'
  untagged: boolean
}

export const EMPTY_FILTERS: FilterValues = {
  status: [],
  numero: '',
  serie: '',
  valorMin: '',
  valorMax: '',
  chave: '',
  origem: '',
  consumidorDocumento: '',
  formaPagamento: '',
  emitente: '',
  destinatario: '',
  cfops: [],
  finalidade: '',
  tipoOperacao: '',
  natureza: '',
  eventos: [],
  nivel: '',
  modalidadeFrete: '',
  transportador: '',
  citadaComo: [],
  manifestacao: '',
  prestador: '',
  tomador: '',
  intermediario: '',
  municipio: '',
  codigoServico: [],
  issRetido: '',
  aliquotaMin: '',
  aliquotaMax: '',
  tagIds: [],
  tagMode: 'any',
  untagged: false,
}

export interface DocumentTypeConfig {
  fieldLabels: Record<FieldKey, string>
  originOptions: FilterOption[]
  filters: FilterField[]
  dateFields: DateFieldOption[]
  danfeAvailable: boolean
  defaultColumns: string[]
}

const nfeFields: Record<FieldKey, string> = {
  conteudo: 'Conteúdo da NF-e',
  nome_cnpj: 'Nome/CNPJ da Empresa',
  chave: 'Chave de Acesso',
  numero: 'Número da NF-e',
}

const genericFields: Record<FieldKey, string> = {
  conteudo: 'Conteúdo',
  nome_cnpj: 'Nome/CNPJ',
  chave: 'Chave de Acesso',
  numero: 'Número',
}

const ORIGINS = {
  nfce: [
    { value: 'sefaz_nfce', label: 'SEFAZ NFC-e' },
    { value: 'sefaz_consulta_chave', label: 'Consulta por chave' },
    { value: 'upload_manual', label: 'Upload manual' },
  ],
  nfe_recebida: [
    { value: 'sefaz_distdfe', label: 'Distribuição DFe' },
    { value: 'sefaz_consulta_chave', label: 'Consulta por chave' },
    { value: 'upload_manual', label: 'Upload manual' },
  ],
  nfe_emitida: [
    { value: 'sefaz_consulta_chave', label: 'Consulta por chave' },
    { value: 'upload_manual', label: 'Upload manual' },
  ],
  nfse: [
    { value: 'adn_nfse', label: 'ADN NFS-e' },
    { value: 'upload_manual', label: 'Upload manual' },
  ],
}

const DEFAULT_COLUMNS = [
  'emissao',
  'numero',
  'valor',
  'chave',
  'situacao',
  'etiquetas',
  'emitente',
  'destinatario',
]

const STATUS_NF = [
  { value: 'autorizada', label: 'Autorizada' },
  { value: 'cancelada', label: 'Cancelada' },
  { value: 'denegada', label: 'Denegada' },
  { value: 'pendente_xml', label: 'XML pendente' },
]

const STATUS_NFSE = [
  { value: 'autorizada', label: 'Normal' },
  { value: 'cancelada', label: 'Cancelada' },
  { value: 'substituida', label: 'Substituída' },
]

const NIVEL = [
  { value: 'completo', label: 'Completa' },
  { value: 'resumo', label: 'Resumo' },
]

const TIPO_OPERACAO = [
  { value: 'entrada', label: 'Entrada' },
  { value: 'saida', label: 'Saída' },
]

const ISS = [
  { value: 'sim', label: 'Retido' },
  { value: 'nao', label: 'Não retido' },
]

const FINALIDADE = [
  { value: 'normal', label: 'Normal' },
  { value: 'complementar', label: 'Complementar' },
  { value: 'ajuste', label: 'Ajuste' },
  { value: 'devolucao', label: 'Devolução' },
]

function baseFilters(tipo: DocumentType): FilterField[] {
  return [
    { key: 'status', label: 'Status', kind: 'multi', section: 'principais', options: tipo === 'nfse' ? STATUS_NFSE : STATUS_NF },
    { key: 'numero', label: 'Número', kind: 'text', section: 'principais', placeholder: 'Ex.: 1234' },
    ...(tipo === 'nfse' ? [] : [{ key: 'serie' as const, label: 'Série', kind: 'text' as const, section: 'principais' as const, placeholder: 'Ex.: 1' }]),
    { key: 'valor', label: 'Faixa de valor', kind: 'number-range', section: 'principais' },
  ]
}

const NFCE_FILTERS: FilterField[] = [
  ...baseFilters('nfce'),
  { key: 'chave', label: 'Chave de acesso', kind: 'masked', section: 'avancados', mask: 'chave', placeholder: '44 dígitos' },
  { key: 'consumidor_documento', label: 'CPF/CNPJ do consumidor', kind: 'masked', section: 'avancados', mask: 'cpf_cnpj', capability: 'consumidor_documento' },
  { key: 'forma_pagamento', label: 'Forma de pagamento', kind: 'select', section: 'avancados', optionsFrom: 'formas_pagamento', capability: 'formas_pagamento' },
  { key: 'origem', label: 'Origem', kind: 'select', section: 'avancados', options: ORIGINS.nfce },
  { key: 'tags', label: 'Etiquetas', kind: 'tags', section: 'etiquetas' },
]

const NFE_BASE_FILTERS: FilterField[] = [
  ...baseFilters('nfe_recebida'),
  { key: 'emitente', label: 'Emitente (CNPJ/nome)', kind: 'text', section: 'principais', placeholder: 'CNPJ ou nome' },
  { key: 'destinatario', label: 'Destinatário (CNPJ/nome)', kind: 'text', section: 'principais', placeholder: 'CNPJ ou nome' },
  { key: 'chave', label: 'Chave de acesso', kind: 'masked', section: 'avancados', mask: 'chave', placeholder: '44 dígitos' },
  { key: 'cfop', label: 'CFOP', kind: 'multi', section: 'avancados', optionsFrom: 'cfops', capability: 'cfop' },
  { key: 'finalidade', label: 'Finalidade', kind: 'select', section: 'avancados', options: FINALIDADE, optionsFrom: 'finalidades', capability: 'finalidade' },
  { key: 'tipo_operacao', label: 'Tipo de operação', kind: 'select', section: 'avancados', options: TIPO_OPERACAO, capability: 'tipo_operacao' },
  { key: 'natureza_operacao', label: 'Natureza da operação', kind: 'text', section: 'avancados', placeholder: 'Ex.: Venda de mercadoria', capability: 'natureza_operacao' },
  { key: 'eventos', label: 'Eventos da nota', kind: 'multi', section: 'avancados', optionsFrom: 'eventos', capability: 'eventos' },
  { key: 'nivel', label: 'Nível do documento', kind: 'select', section: 'avancados', options: NIVEL, capability: 'nivel' },
  { key: 'modalidade_frete', label: 'Modalidade do frete', kind: 'select', section: 'avancados', optionsFrom: 'modalidades_frete', capability: 'modalidade_frete' },
  { key: 'origem', label: 'Origem', kind: 'select', section: 'avancados', options: ORIGINS.nfe_recebida },
  { key: 'tags', label: 'Etiquetas', kind: 'tags', section: 'etiquetas' },
]

const NFSE_FILTERS: FilterField[] = [
  ...baseFilters('nfse'),
  { key: 'chave', label: 'Chave/código de verificação', kind: 'text', section: 'avancados', placeholder: 'Chave ou código' },
  { key: 'prestador', label: 'Prestador (CNPJ/nome)', kind: 'text', section: 'avancados', placeholder: 'CNPJ ou nome', capability: 'prestador' },
  { key: 'tomador', label: 'Tomador (CNPJ/nome)', kind: 'text', section: 'avancados', placeholder: 'CNPJ ou nome', capability: 'tomador' },
  { key: 'intermediario', label: 'Intermediário (CNPJ/nome)', kind: 'text', section: 'avancados', placeholder: 'CNPJ ou nome', capability: 'intermediario' },
  { key: 'municipio', label: 'Município de incidência', kind: 'select', section: 'avancados', optionsFrom: 'municipios', capability: 'municipio' },
  { key: 'codigo_servico', label: 'Código do serviço', kind: 'multi', section: 'avancados', optionsFrom: 'codigos_servico', capability: 'codigo_servico' },
  { key: 'iss_retido', label: 'ISS retido', kind: 'select', section: 'avancados', options: ISS, capability: 'iss_retido' },
  { key: 'aliquota', label: 'Faixa de alíquota (%)', kind: 'number-range', section: 'avancados', capability: 'aliquota' },
  { key: 'tags', label: 'Etiquetas', kind: 'tags', section: 'etiquetas' },
]

const DATE_FIELDS: Record<DocumentType, DateFieldOption[]> = {
  nfce: [
    { value: 'emitida_em', label: 'Emissão' },
    { value: 'autorizada_em', label: 'Autorização', capability: 'autorizada_em' },
    { value: 'created_at', label: 'Importação' },
  ],
  nfe_recebida: [
    { value: 'emitida_em', label: 'Emissão' },
    { value: 'created_at', label: 'Importação' },
  ],
  nfe_emitida: [
    { value: 'emitida_em', label: 'Emissão' },
    { value: 'created_at', label: 'Importação' },
  ],
  nfse: [
    { value: 'emitida_em', label: 'Emissão' },
    { value: 'competencia', label: 'Competência', capability: 'competencia' },
    { value: 'created_at', label: 'Importação' },
  ],
}

export const documentConfig: Record<DocumentType, DocumentTypeConfig> = {
  nfe_recebida: {
    fieldLabels: nfeFields,
    originOptions: ORIGINS.nfe_recebida,
    filters: NFE_BASE_FILTERS,
    dateFields: DATE_FIELDS.nfe_recebida,
    danfeAvailable: false,
    defaultColumns: DEFAULT_COLUMNS,
  },
  nfe_emitida: {
    fieldLabels: nfeFields,
    originOptions: ORIGINS.nfe_emitida,
    filters: NFE_BASE_FILTERS.map((field) =>
      field.key === 'origem' ? { ...field, options: ORIGINS.nfe_emitida } : field,
    ),
    dateFields: DATE_FIELDS.nfe_emitida,
    danfeAvailable: true,
    defaultColumns: DEFAULT_COLUMNS,
  },
  nfce: {
    fieldLabels: genericFields,
    originOptions: ORIGINS.nfce,
    filters: NFCE_FILTERS,
    dateFields: DATE_FIELDS.nfce,
    danfeAvailable: false,
    defaultColumns: DEFAULT_COLUMNS,
  },
  nfse: {
    fieldLabels: genericFields,
    originOptions: ORIGINS.nfse,
    filters: NFSE_FILTERS,
    dateFields: DATE_FIELDS.nfse,
    danfeAvailable: false,
    defaultColumns: DEFAULT_COLUMNS,
  },
}

/** Campos por tipo e aba. Filtros de aba não aparecem fora do contexto. */
/** Chave interna (FilterValues) correspondente a um campo exibido. */
export function filterValueKey(key: FilterKey): keyof FilterValues {
  switch (key) {
    case 'consumidor_documento': return 'consumidorDocumento'
    case 'forma_pagamento': return 'formaPagamento'
    case 'cfop': return 'cfops'
    case 'natureza_operacao': return 'natureza'
    case 'tipo_operacao': return 'tipoOperacao'
    case 'modalidade_frete': return 'modalidadeFrete'
    case 'citada_como': return 'citadaComo'
    case 'codigo_servico': return 'codigoServico'
    case 'iss_retido': return 'issRetido'
    case 'aliquota': return 'aliquotaMin'
    case 'valor': return 'valorMin'
    case 'tags': return 'tagIds'
    default: return key as keyof FilterValues
  }
}

/** Remove estado de URL/filtros que não pertence ao tipo/taba ativa. */
export function sanitizeFilterValues(values: FilterValues, fields: FilterField[]): FilterValues {
  const permitidos = new Set<keyof FilterValues>()
  for (const field of fields) {
    if (field.key === 'valor') {
      permitidos.add('valorMin')
      permitidos.add('valorMax')
    } else if (field.key === 'aliquota') {
      permitidos.add('aliquotaMin')
      permitidos.add('aliquotaMax')
    } else if (field.key === 'tags') {
      permitidos.add('tagIds')
      permitidos.add('tagMode')
      permitidos.add('untagged')
    } else {
      permitidos.add(filterValueKey(field.key))
    }
  }
  const saida = { ...values }
  for (const key of Object.keys(values) as Array<keyof FilterValues>) {
    if (!permitidos.has(key)) saida[key] = EMPTY_FILTERS[key] as never
  }
  return saida
}

export function filterFieldsFor(
  tipo: DocumentType,
  aba: string,
  manifestacaoEnabled: boolean,
): FilterField[] {
  const campos = documentConfig[tipo].filters
  if (tipo === 'nfe_recebida' && aba === 'recebida' && manifestacaoEnabled) {
    return [
      ...campos,
      { key: 'manifestacao', label: 'Manifestação', kind: 'select', section: 'avancados', options: [
        { value: 'confirmada', label: 'Confirmada' },
        { value: 'ciencia', label: 'Ciência da operação' },
        { value: 'desconhecimento', label: 'Desconhecimento' },
        { value: 'nao_realizada', label: 'Operação não realizada' },
      ], capability: 'manifestacao' },
    ]
  }
  if (tipo === 'nfe_recebida' && aba === 'transporte') {
    return [
      ...campos,
      { key: 'transportador', label: 'Transportador (CNPJ/nome)', kind: 'text', section: 'principais', placeholder: 'CNPJ ou nome', capability: 'transportador' },
    ]
  }
  if (tipo === 'nfe_recebida' && aba === 'citada') {
    return [
      ...campos,
      { key: 'citada_como', label: 'Citada como', kind: 'multi', section: 'principais', optionsFrom: 'citadas_como', capability: 'citada_como' },
    ]
  }
  return campos
}

export const COLUMN_LABELS: Record<string, string> = {
  emissao: 'Emissão',
  numero: 'Número',
  valor: 'Valor',
  chave: 'Chave de acesso',
  situacao: 'Status',
  etiquetas: 'Etiquetas',
  emitente: 'CNPJ/CPF emitente',
  destinatario: 'CNPJ/CPF destinatário',
  nome: 'Nome do emitente/destinatário',
  tipo: 'Tipo',
  chaveCompacta: 'Chave compacta',
}

export const COLUMN_GROUPS: Record<string, string> = {
  emissao: 'Dados da nota',
  numero: 'Dados da nota',
  valor: 'Dados da nota',
  chave: 'Dados da nota',
  situacao: 'Dados da nota',
  chaveCompacta: 'Dados da nota',
  emitente: 'Partes',
  destinatario: 'Partes',
  nome: 'Partes',
  etiquetas: 'Organização',
  tipo: 'Organização',
}

export const TAG_PALETTE = [
  '#ef4444',
  '#f97316',
  '#eab308',
  '#22c55e',
  '#14b8a6',
  '#3b82f6',
  '#6366f1',
  '#a855f7',
  '#ec4899',
  '#64748b',
  '#0ea5e9',
  '#f43f5e',
]
