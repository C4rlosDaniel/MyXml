import type { DocumentType } from '@/services/tags.service'

export type FieldKey = 'conteudo' | 'nome_cnpj' | 'chave' | 'numero'
export type DrawerFieldKey =
  | 'status'
  | 'serie'
  | 'origem'
  | 'valor'
  | 'tags'
  | 'numero'
  | 'imported'
  | 'cfops'
  | 'finalidade'
  | 'eventos'
  | 'nivel'

export interface DocumentTypeConfig {
  fieldLabels: Record<FieldKey, string>
  originOptions: { value: string; label: string }[]
  drawerFields: DrawerFieldKey[]
  /** Campos que só filtram de verdade quando a consulta indexada (/documents/query) está ativa. */
  indexOnlyFields: DrawerFieldKey[]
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

const BASE_DRAWER: DrawerFieldKey[] = ['status', 'serie', 'origem', 'valor', 'tags']
const INDEX_ONLY: DrawerFieldKey[] = ['numero', 'imported', 'cfops', 'finalidade', 'eventos', 'nivel']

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

export const documentConfig: Record<DocumentType, DocumentTypeConfig> = {
  nfe_recebida: {
    fieldLabels: nfeFields,
    originOptions: ORIGINS.nfe_recebida,
    drawerFields: [...BASE_DRAWER, ...INDEX_ONLY],
    indexOnlyFields: INDEX_ONLY,
    danfeAvailable: false,
    defaultColumns: DEFAULT_COLUMNS,
  },
  nfe_emitida: {
    fieldLabels: nfeFields,
    originOptions: ORIGINS.nfe_emitida,
    drawerFields: [...BASE_DRAWER, ...INDEX_ONLY],
    indexOnlyFields: INDEX_ONLY,
    danfeAvailable: true,
    defaultColumns: DEFAULT_COLUMNS,
  },
  nfce: {
    fieldLabels: genericFields,
    originOptions: ORIGINS.nfce,
    drawerFields: [...BASE_DRAWER, 'numero', 'cfops', 'finalidade'],
    indexOnlyFields: ['numero', 'cfops', 'finalidade'],
    danfeAvailable: false,
    defaultColumns: DEFAULT_COLUMNS,
  },
  nfse: {
    fieldLabels: genericFields,
    originOptions: ORIGINS.nfse,
    drawerFields: [...BASE_DRAWER, 'numero'],
    indexOnlyFields: ['numero'],
    danfeAvailable: false,
    defaultColumns: DEFAULT_COLUMNS,
  },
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
