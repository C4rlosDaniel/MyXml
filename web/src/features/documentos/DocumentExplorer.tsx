import * as DropdownMenu from '@radix-ui/react-dropdown-menu'
import {
  ChevronDown,
  Copy,
  Download,
  Eye,
  FileText,
  Info,
  RefreshCw,
  Search,
  SlidersHorizontal,
  Tag as TagIcon,
  X,
} from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router-dom'
import { Button, Card, Input, Modal, StatusBadge, Table, useToast, type Column, type ColumnDropSide } from '@/design-system'
import {
  TagChip,
  TagDropdown,
  TagFormModal,
  TagManager,
  useTagJob,
  useTagsQuery,
} from '@/features/tags'
import { aplicarTagsLocalmente } from '@/features/tags'
import type { ApplyTagsPayload, ApplyTagsResult, DocumentRef, Tag } from '@/services/tags.service'
import { useAuth } from '@/features/auth/AuthProvider'
import { useCompany } from '@/features/empresas/CompanyProvider'
import {
  documentsService,
  type DocumentItem,
  type DocumentsFilters,
  type DocumentsResponse,
  type FacetsResponse,
} from '@/services/documents.service'
import { nfeService, type NfeThrottleState } from '@/services/nfe.service'
import { danfeService, type DanfeTipo } from '@/services/danfe.service'
import { tagsService, type DocumentType } from '@/services/tags.service'
import {
  COLUMN_GROUPS,
  COLUMN_LABELS,
  EMPTY_FILTERS,
  documentConfig,
  filterFieldsFor,
  sanitizeFilterValues,
  type DateFieldKey,
  type FieldKey,
  type FilterOption,
  type FilterValues,
} from './documentConfig'
import {
  countActiveFilters,
  formatDateBR,
  isoDaysAgo,
  parseFilterValues,
  toDateInput,
  writeFilterValues,
} from './filterValues'
import { FilterDrawer, type PeriodPreset } from './FilterDrawer'
import { DanfeViewer } from './DanfeViewer'

import { useSelecaoDocumentos } from './useSelecaoDocumentos'

const EXPORT_MAX_ROWS = 1000

export interface DocumentTab {
  key: string
  label: string
  types: DocumentType[]
  href?: string
  /** Papel derivado do documento (recebida | emitida | transporte | citada). */
  aba?: string
}

interface Props {
  title: string
  types: DocumentType[]
  tabs?: DocumentTab[]
  activeTab?: string
  onTabChange?: (key: string) => void
  consultaHref?: string
}

const OWNED_PARAMS = [
  'q', 'q_field', 'status', 'period', 'issue_from', 'issue_to', 'date_field',
  'serie', 'numero', 'chave', 'origem', 'valor_min', 'valor_max',
  'cfop', 'finalidade', 'evento', 'nivel', 'tipo_operacao', 'natureza_operacao',
  'modalidade_frete', 'transportador', 'citada_como', 'manifestacao',
  'consumidor_documento', 'forma_pagamento', 'emitente', 'destinatario',
  'prestador', 'tomador', 'intermediario', 'municipio', 'codigo_servico',
  'iss_retido', 'aliquota_min', 'aliquota_max',
  'tag_ids', 'tag', 'tag_mode', 'untagged', 'page', 'page_size', 'sort',
]

const selectCls = 'field h-10 rounded-sm px-3 text-sm text-txt-primary bg-transparent'

function money(v: number) {
  return v.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' })
}

function fmtDate(v: string | null | undefined) {
  if (!v) return '-'
  const d = new Date(v)
  if (Number.isNaN(d.getTime())) return '-'
  return d.toLocaleDateString('pt-BR')
}

function fmtDateTime(v: string | null) {
  if (!v) return 'nunca'
  const d = new Date(v)
  if (Number.isNaN(d.getTime())) return 'nunca'
  return d.toLocaleDateString('pt-BR') + ' ' + d.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })
}

function formatCnpjCpf(value: string | null | undefined) {
  const digits = String(value ?? '').replace(/\D/g, '')
  if (digits.length === 14) return digits.replace(/^(\d{2})(\d{3})(\d{3})(\d{4})(\d{2})$/, '$1.$2.$3/$4-$5')
  if (digits.length === 11) return digits.replace(/^(\d{3})(\d{3})(\d{3})(\d{2})$/, '$1.$2.$3-$4')
  return String(value ?? '') || '-'
}

const COLUMN_DEFAULT_WIDTHS: Record<string, number> = {
  sel: 48,
  ver: 110,
  emissao: 138,
  numero: 140,
  valor: 132,
  chave: 400,
  situacao: 144,
  etiquetas: 200,
  emitente: 220,
  destinatario: 220,
  nome: 250,
  tipo: 130,
  tagAction: 104,
}

const COLUMN_ORDER_KEYS = new Set(['ver', 'tagAction', ...Object.keys(COLUMN_LABELS)])

function normalizeColumnOrder(raw: unknown, defaultOrder: string[]): string[] {
  const fromStorage = Array.isArray(raw)
    ? raw.filter((key): key is string => typeof key === 'string' && COLUMN_ORDER_KEYS.has(key))
    : []
  const base = fromStorage.length ? fromStorage : defaultOrder
  const next = base.filter((key, index) => base.indexOf(key) === index)
  if (!next.includes('ver')) next.unshift('ver')
  if (!next.includes('tagAction')) next.push('tagAction')
  return next
}

function loadSavedColumns(storageKey: string, defaultOrder: string[]): string[] {
  try {
    const raw = JSON.parse(localStorage.getItem(storageKey) || 'null')
    return normalizeColumnOrder(raw, defaultOrder)
  } catch {
    return normalizeColumnOrder(null, defaultOrder)
  }
}

function loadSavedWidths(storageKey: string): Record<string, number> {
  try {
    const raw = JSON.parse(localStorage.getItem(`${storageKey}:widths`) || 'null')
    if (!raw || typeof raw !== 'object') return {}
    const next: Record<string, number> = {}
    for (const [key, value] of Object.entries(raw)) {
      if (key in COLUMN_DEFAULT_WIDTHS && typeof value === 'number' && Number.isFinite(value) && value >= 40) {
        next[key] = value
      }
    }
    return next
  } catch {
    return {}
  }
}

type SortState = 'issue_desc' | 'issue_asc' | 'valor_desc' | 'valor_asc'

const SORT_FLOW: Record<'emissao' | 'valor', (SortState | '')[]> = {
  emissao: ['issue_desc', 'issue_asc', ''],
  valor: ['valor_desc', 'valor_asc', ''],
}

const PRESET_LABEL: Record<PeriodPreset, string> = {
  padrao: 'Últimos 90 dias',
  hoje: 'Hoje',
  ontem: 'Ontem',
  '7d': 'Últimos 7 dias',
  mes_atual: 'Mês atual',
  mes_anterior: 'Mês anterior',
  personalizado: 'Personalizado',
}

function presetRange(preset: PeriodPreset, defaultFrom: string): { from: string; to: string } {
  const hoje = new Date()
  hoje.setHours(12, 0, 0, 0)
  const iso = (d: Date) => toDateInput(d)
  if (preset === 'padrao') return { from: defaultFrom, to: '' }
  if (preset === 'hoje') return { from: iso(hoje), to: iso(hoje) }
  if (preset === 'ontem') {
    const ontem = new Date(hoje)
    ontem.setDate(ontem.getDate() - 1)
    return { from: iso(ontem), to: iso(ontem) }
  }
  if (preset === '7d') {
    const inicio = new Date(hoje)
    inicio.setDate(inicio.getDate() - 6)
    return { from: iso(inicio), to: iso(hoje) }
  }
  if (preset === 'mes_atual') {
    return { from: iso(new Date(hoje.getFullYear(), hoje.getMonth(), 1, 12)), to: iso(hoje) }
  }
  const inicio = new Date(hoje.getFullYear(), hoje.getMonth() - 1, 1, 12)
  const fim = new Date(hoje.getFullYear(), hoje.getMonth(), 0, 12)
  return { from: iso(inicio), to: iso(fim) }
}

function initialPreset(raw: string | null, hasCustomRange = false): PeriodPreset {
  if (
    raw === 'padrao'
    || raw === 'hoje'
    || raw === 'ontem'
    || raw === '7d'
    || raw === 'mes_atual'
    || raw === 'mes_anterior'
    || raw === 'personalizado'
  ) return raw
  if (raw === '30' || raw === '60' || raw === '90' || raw === 'all') return 'personalizado'
  if (hasCustomRange) return 'personalizado'
  return 'hoje'
}

function optionLabel(options: FilterOption[] | undefined, value: string): string {
  return options?.find((o) => o.value === value)?.label ?? value
}

export function DocumentExplorer({ title, types, tabs, activeTab, onTabChange, consultaHref }: Props) {
  const { selectedCompanyId } = useCompany()
  const { profile } = useAuth()
  const toast = useToast()
  const [sp, setSp] = useSearchParams()
  const cfg = documentConfig[types[0] ?? 'nfce']
  // NFS-e do ADN é um acervo histórico e a NF-e pode ser baixada/importada com
  // emissão anterior à janela de 90 dias (ex.: primeiro retorno do NSU traz
  // notas com mais de 90 dias). Abrir sem corte para que as notas baixadas
  // apareçam na Consulta assim que forem indexadas.
  const semCortePadrao = types[0] === 'nfse' || types[0] === 'nfe_recebida' || types[0] === 'nfe_emitida' || types[0] === 'nfce'
  const defaultFrom = useMemo(() => (semCortePadrao ? '' : isoDaysAgo(90)), [semCortePadrao])
  const defaultTodayRange = useMemo(() => presetRange('hoje', defaultFrom), [defaultFrom])
  const defaultPeriodLabel = semCortePadrao ? 'Todo o período' : PRESET_LABEL.padrao
  const defaultDateField: DateFieldKey = 'emitida_em'
  const activeAba = tabs?.find((t) => t.key === activeTab)?.aba
    ?? (types[0] === 'nfe_recebida' ? 'recebida' : types[0] === 'nfe_emitida' ? 'emitida' : undefined)

  const { data: tags = [], isLoading: tagsLoading } = useTagsQuery(selectedCompanyId, '', '')
  const aplicarTags = useMutation({ mutationFn: (payload: ApplyTagsPayload) => tagsService.apply(payload) })
  // Criação/gestão de etiquetas é restrita a ADM e GESTOR (backend também valida).
  const canManage = profile?.role === 'admin' || profile?.role === 'gestor'

  const [q, setQ] = useState(sp.get('q') ?? '')
  const [qField, setQField] = useState<FieldKey>((sp.get('q_field') as FieldKey) || 'conteudo')
  const [filters, setFilters] = useState<FilterValues>(() => parseFilterValues(sp))
  const [dateField, setDateField] = useState<DateFieldKey>(() => {
    const raw = sp.get('date_field') as DateFieldKey | null
    return raw && ['emitida_em', 'autorizada_em', 'created_at', 'competencia'].includes(raw) ? raw : defaultDateField
  })
  const [issueFrom, setIssueFrom] = useState(() => {
    const fromParam = sp.get('issue_from')
    if (fromParam !== null) return fromParam
    const period = initialPreset(sp.get('period'), Boolean(fromParam !== null || sp.get('issue_to') !== null))
    if (period === 'padrao' || period === 'personalizado') return defaultFrom
    return presetRange(period, defaultFrom).from
  })
  const [issueTo, setIssueTo] = useState(() => {
    const toParam = sp.get('issue_to')
    if (toParam !== null) return toParam
    const period = initialPreset(sp.get('period'), Boolean(sp.get('issue_from') !== null || toParam !== null))
    if (period === 'padrao' || period === 'personalizado') return ''
    return presetRange(period, defaultFrom).to
  })
  const [periodPreset, setPeriodPreset] = useState<PeriodPreset>(() =>
    initialPreset(sp.get('period'), Boolean(sp.get('issue_from') !== null || sp.get('issue_to') !== null)),
  )
  const [page, setPage] = useState(Number(sp.get('page') ?? '1') || 1)
  const [pageSize, setPageSize] = useState(Number(sp.get('page_size') ?? '15') || 15)
  const [sort, setSort] = useState<SortState>(() => {
    const raw = sp.get('sort')
    if (raw === 'issue_asc' || raw === 'valor_desc' || raw === 'valor_asc') return raw
    return 'issue_desc'
  })

  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [items, setItems] = useState<DocumentItem[]>([])
  const [total, setTotal] = useState(0)
  const [valorTotal, setValorTotal] = useState<number | null>(null)
  const [source, setSource] = useState('legacy')
  const [lastSync, setLastSync] = useState<string | null>(null)
  const [lastSyncLoading, setLastSyncLoading] = useState(true)
  const [throttle, setThrottle] = useState<NfeThrottleState | null>(null)
  const selecao = useSelecaoDocumentos()
  const [exportingReport, setExportingReport] = useState<null | 'selecionadas' | 'todas'>(null)
  const [detailItem, setDetailItem] = useState<DocumentItem | null>(null)
  const [danfeViewer, setDanfeViewer] = useState<{ documentType: DanfeTipo; documentKey: string } | null>(null)

  const [facets, setFacets] = useState<FacetsResponse | null>(null)
  const [facetsLoading, setFacetsLoading] = useState(false)
  const [facetsError, setFacetsError] = useState<string | null>(null)
  const [facetsRetry, setFacetsRetry] = useState(0)

  const [drawerOpen, setDrawerOpen] = useState(false)
  const [draft, setDraft] = useState<FilterValues>(filters)
  const [draftDateField, setDraftDateField] = useState<DateFieldKey>(dateField)
  const [draftFrom, setDraftFrom] = useState(issueFrom)
  const [draftTo, setDraftTo] = useState(issueTo)
  const [draftPreset, setDraftPreset] = useState<PeriodPreset>(periodPreset)

  const [tagMenuOpen, setTagMenuOpen] = useState(false)
  const [tagManagerOpen, setTagManagerOpen] = useState(false)
  const [tagFormOpen, setTagFormOpen] = useState(false)
  const [tagEditando, setTagEditando] = useState<Tag | null>(null)
  const [formInitialName, setFormInitialName] = useState('')
  const [jobId, setJobId] = useState<string | null>(null)
  const [tagOverlay, setTagOverlay] = useState<Record<string, { tags: Tag[]; pending: boolean }>>({})
  const [selectionTagCounts, setSelectionTagCounts] = useState<Record<string, number> | null>(null)
  const [selectionVersion, setSelectionVersion] = useState(0)
  const { data: job } = useTagJob(jobId)

  const defaultColumnOrder = useMemo(
    () => normalizeColumnOrder(null, ['ver', ...cfg.defaultColumns, 'tagAction']),
    [cfg],
  )
  const colStorageKey = `myxml-cols-v3-${profile?.id ?? 'anon'}-${types.join('-')}-${activeTab ?? 'all'}`
  const columnStorageKeyRef = useRef(colStorageKey)
  const skipColumnSaveRef = useRef(false)
  const skipWidthSaveRef = useRef(false)
  const [visibleCols, setVisibleCols] = useState<string[]>(() => loadSavedColumns(colStorageKey, defaultColumnOrder))
  const [colWidths, setColWidths] = useState<Record<string, number>>(() => loadSavedWidths(colStorageKey))
  const [colManagerOpen, setColManagerOpen] = useState(false)
  const [colSearch, setColSearch] = useState('')
  const colManagerRef = useRef<HTMLDivElement | null>(null)
  const filtrosBtnRef = useRef<HTMLButtonElement | null>(null)
  const columnHintStorageKey = `myxml-col-hint-dismissed-${profile?.id ?? 'anon'}`
  const [columnHintDismissed, setColumnHintDismissed] = useState(() => {
    try {
      return localStorage.getItem(columnHintStorageKey) === '1'
    } catch {
      return false
    }
  })

  const filtersKey = JSON.stringify(filters)
  const manifestacaoEnabled = Boolean(facets?.manifestacao_enabled)
  const fields = useMemo(
    () => filterFieldsFor(types[0] ?? 'nfce', activeAba ?? '', manifestacaoEnabled),
    [types, activeAba, manifestacaoEnabled],
  )
  const capabilities = facets?.capabilities ?? {}

  useEffect(() => {
    setFilters((atuais) => sanitizeFilterValues(atuais, fields))
  }, [fields])

  useEffect(() => {
    if (!selectedCompanyId || !types.includes('nfe_recebida')) {
      setThrottle(null)
      return
    }
    let alive = true
    nfeService
      .throttle(selectedCompanyId)
      .then((s) => { if (alive) setThrottle(s) })
      .catch(() => { if (alive) setThrottle(null) })
    return () => { alive = false }
  }, [selectedCompanyId, types.join(',')])

  useEffect(() => {
    if (!selectedCompanyId) return
    let alive = true
    setFacetsLoading(true)
    setFacetsError(null)
    documentsService.facets(selectedCompanyId, types, activeAba)
      .then((res) => { if (alive) setFacets(res) })
      .catch((e: unknown) => {
        if (!alive) return
        setFacets(null)
      setFacetsError(e instanceof Error ? e.message : 'Não foi possível carregar as opções.')
      })
      .finally(() => { if (alive) setFacetsLoading(false) })
    return () => { alive = false }
  }, [selectedCompanyId, types.join(','), activeAba, facetsRetry])

  useEffect(() => {
    if (!colManagerOpen) return
    const aoClicarFora = (event: MouseEvent) => {
      if (colManagerRef.current && !colManagerRef.current.contains(event.target as Node)) {
        setColManagerOpen(false)
      }
    }
    document.addEventListener('mousedown', aoClicarFora)
    return () => document.removeEventListener('mousedown', aoClicarFora)
  }, [colManagerOpen])

  useEffect(() => {
    if (columnStorageKeyRef.current === colStorageKey) return
    columnStorageKeyRef.current = colStorageKey
    skipColumnSaveRef.current = true
    skipWidthSaveRef.current = true
    setVisibleCols(loadSavedColumns(colStorageKey, defaultColumnOrder))
    setColWidths(loadSavedWidths(colStorageKey))
  }, [colStorageKey, defaultColumnOrder])

  useEffect(() => {
    if (skipColumnSaveRef.current) {
      skipColumnSaveRef.current = false
      return
    }
    if (columnStorageKeyRef.current !== colStorageKey) return
    try {
      localStorage.setItem(colStorageKey, JSON.stringify(visibleCols))
    } catch {
      // storage indisponível: ignora
    }
  }, [colStorageKey, visibleCols])

  useEffect(() => {
    if (skipWidthSaveRef.current) {
      skipWidthSaveRef.current = false
      return
    }
    if (columnStorageKeyRef.current !== colStorageKey) return
    try {
      localStorage.setItem(`${colStorageKey}:widths`, JSON.stringify(colWidths))
    } catch {
      // storage indisponível: ignora
    }
  }, [colStorageKey, colWidths])

  useEffect(() => {
    setPage(1)
  }, [selectedCompanyId, q, qField, filtersKey, dateField, issueFrom, issueTo, pageSize, sort, types.join(',')])

  useEffect(() => {
    selecao.limpar()
    setTagOverlay({})
  }, [selectedCompanyId, types.join(','), filtersKey, activeAba, q, qField, dateField, issueFrom, issueTo, sort])

  useEffect(() => {
    if (!selectedCompanyId) {
      setLastSync(null)
      setLastSyncLoading(false)
      return
    }
    let alive = true
    setLastSyncLoading(true)
    documentsService.getSyncState(selectedCompanyId, types[0])
      .then((r) => { if (alive) setLastSync(r.lastFullSyncAt) })
      .catch(() => { if (alive) setLastSync(null) })
      .finally(() => { if (alive) setLastSyncLoading(false) })
    return () => { alive = false }
  }, [selectedCompanyId, types])

  useEffect(() => {
    setSp((prev) => {
      const next = new URLSearchParams(prev)
      for (const key of OWNED_PARAMS) next.delete(key)
      if (q) next.set('q', q)
      if (q && qField !== 'conteudo') next.set('q_field', qField)
      writeFilterValues(next, filters)
      if (dateField !== defaultDateField) next.set('date_field', dateField)
      const isDefaultToday =
        periodPreset === 'hoje'
        && issueFrom === defaultTodayRange.from
        && issueTo === defaultTodayRange.to
      if (!isDefaultToday) {
        if (issueFrom) next.set('issue_from', issueFrom)
        if (issueTo) next.set('issue_to', issueTo)
        if (periodPreset !== 'personalizado') next.set('period', periodPreset)
      }
      if (page > 1) next.set('page', String(page))
      if (pageSize !== 15) next.set('page_size', String(pageSize))
      if (sort !== 'issue_desc') next.set('sort', sort)
      return next
    })
  }, [q, qField, filtersKey, dateField, issueFrom, issueTo, periodPreset, page, pageSize, sort, defaultTodayRange, setSp])

  const load = async () => {
    if (!selectedCompanyId) return
    setLoading(true)
    setError(null)
    const apiFilters: DocumentsFilters = {
      companyId: selectedCompanyId,
      types,
      aba: activeAba,
      q: q.trim() || undefined,
      qField,
      status: filters.status.length ? filters.status : undefined,
      issueFrom: issueFrom || undefined,
      issueTo: issueTo || undefined,
      dateField,
      serie: filters.serie || undefined,
      numero: filters.numero || undefined,
      chave: filters.chave || undefined,
      origem: filters.origem || undefined,
      valorMin: filters.valorMin ? Number(filters.valorMin) : undefined,
      valorMax: filters.valorMax ? Number(filters.valorMax) : undefined,
      cfops: filters.cfops.length ? filters.cfops : undefined,
      finalidade: filters.finalidade || undefined,
      eventos: filters.eventos.length ? filters.eventos : undefined,
      nivel: filters.nivel || undefined,
      tipoOperacao: filters.tipoOperacao || undefined,
      natureza: filters.natureza || undefined,
      modalidadeFrete: filters.modalidadeFrete || undefined,
      transportador: filters.transportador || undefined,
      citadaComo: filters.citadaComo.length ? filters.citadaComo : undefined,
      manifestacao: filters.manifestacao || undefined,
      municipio: filters.municipio || undefined,
      codigoServico: filters.codigoServico.length ? filters.codigoServico : undefined,
      issRetido: filters.issRetido ? filters.issRetido === 'sim' : undefined,
      aliquotaMin: filters.aliquotaMin ? Number(filters.aliquotaMin) : undefined,
      aliquotaMax: filters.aliquotaMax ? Number(filters.aliquotaMax) : undefined,
      consumidorDocumento: filters.consumidorDocumento || undefined,
      formaPagamento: filters.formaPagamento || undefined,
      emitente: filters.emitente || undefined,
      destinatario: filters.destinatario || undefined,
      prestador: filters.prestador || undefined,
      tomador: filters.tomador || undefined,
      intermediario: filters.intermediario || undefined,
      tagIds: filters.tagIds.length ? filters.tagIds : undefined,
      tagMode: filters.tagMode,
      untagged: filters.untagged,
      page,
      pageSize,
      sort,
    }
    try {
      let res: DocumentsResponse
      try {
        res = await documentsService.listQuery(apiFilters)
      } catch {
        res = await documentsService.list(apiFilters)
      }
      setItems(res.items)
      setTotal(res.total)
      setValorTotal(res.valorTotal ?? null)
      setSource(res.source ?? 'legacy')
    } catch (e: unknown) {
      const message = e instanceof Error ? e.message : 'Não foi possível carregar os documentos.'
      setError(message)
      setItems([])
      setTotal(0)
      setValorTotal(null)
      toast.error('Falha ao carregar documentos', message)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedCompanyId, q, qField, filtersKey, dateField, issueFrom, issueTo, page, pageSize, sort, types.join(','), activeAba])

  useEffect(() => {
    if (!detailItem) return
    const atualizado = items.find((item) => `${item.documentType}:${item.chave}` === `${detailItem.documentType}:${detailItem.chave}`)
    if (atualizado && atualizado !== detailItem) setDetailItem(atualizado)
  }, [items, detailItem])

  useEffect(() => {
    if (!job) return
    if (job.status === 'completed') {
      setJobId(null)
      setTagOverlay({})
      void load()
      setSelectionVersion((v) => v + 1)
      toast.success('Lote concluído', `${job.affected} alteração(ões) em ${job.total} notas.`)
    } else if (job.status === 'failed') {
      setJobId(null)
      setTagOverlay({})
      toast.error('Falha no lote', job.error ?? 'Tente novamente.')
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [job?.status])

  const keyOf = (item: DocumentItem) => `${item.documentType}:${item.chave}`
  const refOf = (item: DocumentItem): DocumentRef => ({ document_type: item.documentType, document_key: item.chave })
  const selectedItems = items.filter((i) => selecao.isSelected(keyOf(i)))
  const pageSelectionCount = selectedItems.length
  const selectionCount = selecao.selectedCount(total)
  const selectionKey = `${selecao.state.modo}:${selectionCount}:${pageSelectionCount}:${total}`
  const canExportReport = selectionCount > 0
  const hasServerTotal = valorTotal != null && source === 'document_index'
  const allSelected = total > 0 && selectionCount >= total
  const someSelected = selectionCount > 0 && !allSelected

  useEffect(() => {
    if (!selectedCompanyId || selectedItems.length === 0) {
      setSelectionTagCounts(null)
      return
    }
    // Contagem de tags usa apenas notas selecionadas na página carregada.
    let alive = true
    tagsService.selectionState(selectedCompanyId, selectedItems.map(refOf))
      .then((res) => {
        if (!alive) return
        setSelectionTagCounts(Object.fromEntries(res.tags.map((t) => [t.tagId, t.count])))
      })
      .catch(() => { if (alive) setSelectionTagCounts(null) })
    return () => { alive = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedCompanyId, selectionVersion, selectionKey])

  async function copy(text: string, label: string) {
    try {
      await navigator.clipboard.writeText(text)
      toast.success(`${label} copiada`)
    } catch {
      toast.info(`Copie manualmente: ${text}`)
    }
  }

  async function downloadSelectedXml() {
    if (!selectedCompanyId || !canExportReport) return
    try {
      await documentsService.downloadZip(selectedCompanyId, selectedItems.map((i) => ({ document_type: i.documentType, document_key: i.chave })))
      toast.success('ZIP gerado', `${selectedItems.length} item(ns).`)
    } catch (e: unknown) {
      toast.error('Falha ao gerar ZIP', e instanceof Error ? e.message : 'Tente novamente.')
    }
  }

  function abrirDanfe(item: DocumentItem) {
    if (!['nfce', 'nfe_recebida', 'nfe_emitida', 'nfse'].includes(item.documentType)) return
    setDetailItem(null)
    setDanfeViewer({ documentType: item.documentType as DanfeTipo, documentKey: item.chave })
  }

  function buildExportFilters() {
    return {
      company_id: selectedCompanyId,
      tipo: types[0],
      types,
      aba: activeAba,
      q: q.trim() || undefined,
      q_field: qField,
      status: filters.status.length ? filters.status : undefined,
      issue_from: issueFrom || undefined,
      issue_to: issueTo || undefined,
      date_field: dateField,
      serie: filters.serie || undefined,
      numero: filters.numero || undefined,
      chave: filters.chave || undefined,
      origem: filters.origem || undefined,
      valor_min: filters.valorMin ? Number(filters.valorMin) : undefined,
      valor_max: filters.valorMax ? Number(filters.valorMax) : undefined,
      cfop: filters.cfops.length ? filters.cfops : undefined,
      finalidade: filters.finalidade || undefined,
      evento: filters.eventos.length ? filters.eventos : undefined,
      nivel: filters.nivel || undefined,
      tipo_operacao: filters.tipoOperacao || undefined,
      natureza: filters.natureza || undefined,
      modalidade_frete: filters.modalidadeFrete || undefined,
      transportador: filters.transportador || undefined,
      citada_como: filters.citadaComo.length ? filters.citadaComo : undefined,
      manifestacao: filters.manifestacao || undefined,
      municipio: filters.municipio || undefined,
      codigo_servico: filters.codigoServico.length ? filters.codigoServico : undefined,
      iss_retido: filters.issRetido ? filters.issRetido === 'sim' : undefined,
      aliquota_min: filters.aliquotaMin ? Number(filters.aliquotaMin) : undefined,
      aliquota_max: filters.aliquotaMax ? Number(filters.aliquotaMax) : undefined,
      consumidor_documento: filters.consumidorDocumento || undefined,
      forma_pagamento: filters.formaPagamento || undefined,
      emitente: filters.emitente || undefined,
      destinatario: filters.destinatario || undefined,
      prestador: filters.prestador || undefined,
      tomador: filters.tomador || undefined,
      intermediario: filters.intermediario || undefined,
      tag_ids: filters.tagIds.length ? filters.tagIds : undefined,
      tag_mode: filters.tagMode,
      untagged: filters.untagged,
      sort,
    }
  }

  async function exportarRelatorio(escopoColunas: 'selecionadas' | 'todas') {
    if (!selectedCompanyId || !canExportReport) return
    if (selectionCount > EXPORT_MAX_ROWS) {
      toast.error('Exporta??o muito grande', `Esta exporta??o tem ${selectionCount} notas. O limite ? ${EXPORT_MAX_ROWS}. Refine o per?odo ou os filtros.`)
      return
    }
    const colunasSelecionadas = visibleCols
      .map((c) => ({ emissao: 'emissao', numero: 'numero', valor: 'valor', chave: 'chave', situacao: 'situacao', etiquetas: 'etiquetas', emitente: 'emitente_cnpj', destinatario: 'destinatario_cnpj', nome: 'nome_partes', tipo: 'tipo', chaveCompacta: 'chave' } as Record<string,string>)[c])
      .filter(Boolean)
    const payload: Record<string, unknown> = {
      ...buildExportFilters(),
      modo: selecao.state.modo,
      ids_excluidos: selecao.state.modo === 'todas' ? Array.from(selecao.state.idsExcluidos).map((k) => k.split(':').slice(1).join(':')) : undefined,
      ids: selecao.state.modo === 'manual' ? Array.from(selecao.state.idsSelecionados).map((k) => k.split(':').slice(1).join(':')) : undefined,
      colunas: escopoColunas === 'selecionadas' ? colunasSelecionadas : undefined,
      escopo_colunas: escopoColunas,
    }
    setExportingReport(escopoColunas)
    try {
      await documentsService.exportReport(payload)
      toast.success('Relatório gerado', `${selectionCount} nota(s) exportada(s).`)
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : 'Não foi possível gerar o relatório.'
      toast.error('Falha ao gerar relatório', msg)
    } finally {
      setExportingReport(null)
    }
  }

  interface RawChange {
    tagId: string
    action: 'add' | 'remove'
    documentIds?: DocumentRef[]
  }

  function aplicarMudancasLocais(
    base: DocumentItem[],
    changes: RawChange[],
    refs: DocumentRef[],
  ): DocumentItem[] {
    let atual = base
    for (const change of changes) {
      const alvo = change.documentIds ?? refs
      atual = aplicarTagsLocalmente(
        atual,
        alvo,
        tags,
        change.action === 'add' ? [change.tagId] : [],
        change.action === 'remove' ? [change.tagId] : [],
      )
    }
    return atual
  }

  async function aplicarChanges(
    changes: RawChange[],
    options: { refs?: DocumentRef[]; total?: number; title?: string; description?: string } = {},
  ) {
    if (!selectedCompanyId || changes.length === 0) return
    const refs = options.refs ?? selectedItems.map(refOf)
    const total = options.total ?? refs.length
    const payload: ApplyTagsPayload = {
      companyId: selectedCompanyId,
      changes: changes.map((c) => ({ tagId: c.tagId, action: c.action, documentIds: c.documentIds ?? refs })),
      documentIds: refs,
      total,
    }
    const anterior = tagOverlay
    const atualizados = aplicarMudancasLocais(items, changes, refs)
    setTagOverlay(Object.fromEntries(atualizados.map((item) => [keyOf(item), { tags: item.tags, pending: true }])))
    setDetailItem((atual) => {
      if (!atual) return atual
      const atualizado = atualizados.find((item) => keyOf(item) === keyOf(atual))
      return atualizado ? { ...atual, tags: atualizado.tags } : atual
    })

    try {
      const res = (await aplicarTags.mutateAsync(payload)) as ApplyTagsResult
      if (res.jobId) {
        setJobId(res.jobId)
        toast.toast({ kind: 'info', title: 'Processando em lote', description: `${res.total ?? total} notas serão atualizadas.` })
        return
      }
      setTagOverlay({})
      await load()
      setSelectionVersion((v) => v + 1)
      const undo = Array.isArray(res.undo) ? res.undo : []
      toast.toast({
        kind: 'success',
        title: options.title ?? 'Etiquetas atualizadas',
        description: options.description ?? res.message ?? 'Alterações aplicadas.',
        duration: 8000,
        actions: undo.length
          ? [{ label: 'Desfazer', onClick: () => void aplicarChanges(undo, { refs: [], total: 0 }) }]
          : undefined,
      })
    } catch (e: unknown) {
      setTagOverlay(anterior)
      toast.toast({
        kind: 'error',
      title: 'Não foi possível alterar as etiquetas',
        description: e instanceof Error ? e.message : 'Tente novamente.',
        actions: [{ label: 'Tentar novamente', onClick: () => void aplicarChanges(changes, options) }],
      })
      throw e
    }
  }

  async function toggleRowTag(item: DocumentItem, tagId: string, checked: boolean) {
    try {
      await aplicarChanges(
        [{ tagId, action: checked ? 'add' : 'remove' }],
        {
          refs: [refOf(item)],
          total: 1,
          title: checked ? 'Etiqueta aplicada' : 'Etiqueta removida',
          description: `${tags.find((t) => t.id === tagId)?.name ?? 'Etiqueta'} ${checked ? 'aplicada' : 'removida'} na nota ${item.numero || item.chave}.`,
        },
      )
    } catch {
      // `aplicarChanges` já exibiu toast de erro com "Tentar novamente".
    }
  }

  async function removerTagDaLinha(item: DocumentItem, tag: Tag) {
    try {
      await aplicarChanges(
        [{ tagId: tag.id, action: 'remove' }],
        {
          refs: [refOf(item)],
          total: 1,
          title: 'Etiqueta removida',
          description: `${tag.name} removida da nota ${item.numero || item.chave}.`,
        },
      )
    } catch {
      // erro tratado
    }
  }

  async function adicionarTagNaLinha(item: DocumentItem, tag: Tag) {
    try {
      await aplicarChanges(
        [{ tagId: tag.id, action: 'add' }],
        {
          refs: [refOf(item)],
          total: 1,
          title: 'Etiqueta aplicada',
          description: `${tag.name} aplicada na nota ${item.numero || item.chave}.`,
        },
      )
    } catch {
      // erro tratado
    }
  }

  function abrirNovaEtiqueta(term = '') {
    setTagEditando(null)
    setFormInitialName(term)
    setTagFormOpen(true)
  }

  function abrirEdicao(tag: Tag) {
    setTagEditando(tag)
    setFormInitialName('')
    setTagFormOpen(true)
  }

  const activeCount = countActiveFilters(filters, {
    dateField,
    defaultDateField,
    issueFrom,
    issueTo,
    defaultFrom,
    defaultTo: '',
  })
  const isDefaultPeriod =
    periodPreset === 'hoje'
    && issueFrom === defaultTodayRange.from
    && issueTo === defaultTodayRange.to
    && dateField === defaultDateField
  const hasNonDefault = Boolean(q) || activeCount > 0 || !isDefaultPeriod
  const dateFieldLabel = cfg.dateFields.find((d) => d.value === dateField)?.label ?? 'Emissão'

  const chips: { label: string; clear: () => void }[] = []
  if (q) chips.push({ label: `Busca: ${q}`, clear: () => setQ('') })
  if (filters.status.length) {
    chips.push({
      label: `Status: ${filters.status.map((s) => optionLabel(fields.find((f) => f.key === 'status')?.options, s)).join(', ')}`,
      clear: () => setFilters((f) => ({ ...f, status: [] })),
    })
  }
  if (filters.numero) chips.push({ label: `Número: ${filters.numero}`, clear: () => setFilters((f) => ({ ...f, numero: '' })) })
  if (filters.serie) chips.push({ label: `Série: ${filters.serie}`, clear: () => setFilters((f) => ({ ...f, serie: '' })) })
  if (filters.chave) chips.push({ label: `Chave: ${filters.chave}`, clear: () => setFilters((f) => ({ ...f, chave: '' })) })
  if (filters.origem) chips.push({ label: `Origem: ${optionLabel(cfg.originOptions, filters.origem)}`, clear: () => setFilters((f) => ({ ...f, origem: '' })) })
  if (filters.valorMin) chips.push({ label: `Valor a partir de: ${filters.valorMin}`, clear: () => setFilters((f) => ({ ...f, valorMin: '' })) })
  if (filters.valorMax) chips.push({ label: `Valor até: ${filters.valorMax}`, clear: () => setFilters((f) => ({ ...f, valorMax: '' })) })
  if (filters.consumidorDocumento) chips.push({ label: `Consumidor: ${filters.consumidorDocumento}`, clear: () => setFilters((f) => ({ ...f, consumidorDocumento: '' })) })
  if (filters.formaPagamento) {
    const opcoes = (facets?.formas_pagamento ?? []) as FilterOption[]
    chips.push({ label: `Pagamento: ${optionLabel(opcoes, filters.formaPagamento)}`, clear: () => setFilters((f) => ({ ...f, formaPagamento: '' })) })
  }
  if (filters.emitente) chips.push({ label: `Emitente: ${filters.emitente}`, clear: () => setFilters((f) => ({ ...f, emitente: '' })) })
  if (filters.destinatario) chips.push({ label: `Destinatário: ${filters.destinatario}`, clear: () => setFilters((f) => ({ ...f, destinatario: '' })) })
  if (filters.cfops.length) chips.push({ label: `CFOPs: ${filters.cfops.join(', ')}`, clear: () => setFilters((f) => ({ ...f, cfops: [] })) })
  if (filters.finalidade) {
    const opcoes = (facets?.finalidades ?? []) as FilterOption[]
    chips.push({ label: `Finalidade: ${optionLabel(opcoes, filters.finalidade)}`, clear: () => setFilters((f) => ({ ...f, finalidade: '' })) })
  }
  if (filters.tipoOperacao) chips.push({ label: `Operação: ${filters.tipoOperacao === 'entrada' ? 'Entrada' : 'Saída'}`, clear: () => setFilters((f) => ({ ...f, tipoOperacao: '' })) })
  if (filters.natureza) chips.push({ label: `Natureza: ${filters.natureza}`, clear: () => setFilters((f) => ({ ...f, natureza: '' })) })
  if (filters.eventos.length) chips.push({ label: `Eventos: ${filters.eventos.join(', ')}`, clear: () => setFilters((f) => ({ ...f, eventos: [] })) })
  if (filters.nivel) chips.push({ label: `Nível: ${filters.nivel === 'resumo' ? 'Resumo' : 'Completo'}`, clear: () => setFilters((f) => ({ ...f, nivel: '' })) })
  if (filters.modalidadeFrete) {
    const opcoes = (facets?.modalidades_frete ?? []) as FilterOption[]
    chips.push({ label: `Frete: ${optionLabel(opcoes, filters.modalidadeFrete)}`, clear: () => setFilters((f) => ({ ...f, modalidadeFrete: '' })) })
  }
  if (filters.transportador) chips.push({ label: `Transportador: ${filters.transportador}`, clear: () => setFilters((f) => ({ ...f, transportador: '' })) })
  if (filters.citadaComo.length) chips.push({ label: `Citada como: ${filters.citadaComo.join(', ')}`, clear: () => setFilters((f) => ({ ...f, citadaComo: [] })) })
  if (filters.manifestacao) chips.push({ label: `Manifestação: ${filters.manifestacao}`, clear: () => setFilters((f) => ({ ...f, manifestacao: '' })) })
  if (filters.prestador) chips.push({ label: `Prestador: ${filters.prestador}`, clear: () => setFilters((f) => ({ ...f, prestador: '' })) })
  if (filters.tomador) chips.push({ label: `Tomador: ${filters.tomador}`, clear: () => setFilters((f) => ({ ...f, tomador: '' })) })
  if (filters.intermediario) chips.push({ label: `Intermediário: ${filters.intermediario}`, clear: () => setFilters((f) => ({ ...f, intermediario: '' })) })
  if (filters.municipio) chips.push({ label: `Município: ${filters.municipio}`, clear: () => setFilters((f) => ({ ...f, municipio: '' })) })
  if (filters.codigoServico.length) chips.push({ label: `Serviço: ${filters.codigoServico.join(', ')}`, clear: () => setFilters((f) => ({ ...f, codigoServico: [] })) })
  if (filters.issRetido) chips.push({ label: `ISS: ${filters.issRetido === 'sim' ? 'Retido' : 'Não retido'}`, clear: () => setFilters((f) => ({ ...f, issRetido: '' })) })
  if (filters.aliquotaMin) chips.push({ label: `Alíquota a partir de: ${filters.aliquotaMin}%`, clear: () => setFilters((f) => ({ ...f, aliquotaMin: '' })) })
  if (filters.aliquotaMax) chips.push({ label: `Alíquota até: ${filters.aliquotaMax}%`, clear: () => setFilters((f) => ({ ...f, aliquotaMax: '' })) })
  if (filters.tagIds.length) {
    chips.push({
      label: `Etiquetas (${filters.tagMode === 'all' ? 'E' : 'OU'}): ${filters.tagIds.map((id) => tags.find((t) => t.id === id)?.name ?? id).join(', ')}`,
      clear: () => setFilters((f) => ({ ...f, tagIds: [], tagMode: 'any' })),
    })
  }
  if (filters.untagged) chips.push({ label: 'Sem etiqueta', clear: () => setFilters((f) => ({ ...f, untagged: false })) })
  if (!isDefaultPeriod) {
    const label = issueFrom || issueTo
      ? issueFrom && issueTo
        ? `${dateFieldLabel}: ${formatDateBR(issueFrom)} a ${formatDateBR(issueTo)}`
        : issueFrom ? `${dateFieldLabel}: a partir de ${formatDateBR(issueFrom)}` : `${dateFieldLabel}: até ${formatDateBR(issueTo)}`
      : `${dateFieldLabel}: ${periodPreset === 'padrao' ? defaultPeriodLabel : PRESET_LABEL[periodPreset]}`
    chips.push({ label, clear: () => applyPeriod('hoje') })
  }

  function applyPeriod(preset: PeriodPreset) {
    setPeriodPreset(preset)
    if (preset === 'personalizado') return
    const range = presetRange(preset, defaultFrom)
    setIssueFrom(range.from)
    setIssueTo(range.to)
  }

  function clearAll() {
    setQ('')
    setQField('conteudo')
    setFilters({ ...EMPTY_FILTERS })
    setDateField(defaultDateField)
    setPeriodPreset('hoje')
    setIssueFrom(defaultTodayRange.from)
    setIssueTo(defaultTodayRange.to)
    setPage(1)
  }

  function openDrawer() {
    setDraft(sanitizeFilterValues(filters, fields))
    setDraftDateField(dateField)
    setDraftFrom(issueFrom)
    setDraftTo(issueTo)
    setDraftPreset(periodPreset)
    setDrawerOpen(true)
  }

  function applyDrawer() {
    setFilters(sanitizeFilterValues(draft, fields))
    setDateField(draftDateField)
    setIssueFrom(draftFrom)
    setIssueTo(draftTo)
    setPeriodPreset(draftPreset)
    setDrawerOpen(false)
  }

  function clearDrawer() {
    setDraft({ ...EMPTY_FILTERS })
    setDraftDateField(defaultDateField)
    setDraftFrom(defaultTodayRange.from)
    setDraftTo(defaultTodayRange.to)
    setDraftPreset('hoje')
  }

  function draftPresetChange(preset: PeriodPreset) {
    setDraftPreset(preset)
    if (preset === 'personalizado') return
    const range = presetRange(preset, defaultFrom)
    setDraftFrom(range.from)
    setDraftTo(range.to)
  }

  const draftCount = countActiveFilters(sanitizeFilterValues(draft, fields), {
    dateField: draftDateField,
    defaultDateField,
    issueFrom: draftFrom,
    issueTo: draftTo,
    defaultFrom,
    defaultTo: '',
  })

  const visible = (key: string) => visibleCols.includes(key)
  const compactKey = visible('chaveCompacta')

  const colKeys = Object.keys(COLUMN_LABELS)
  const hiddenCols = colKeys.filter((key) => !visibleCols.includes(key))

  function toggleColumn(key: string, show: boolean) {
    setVisibleCols((prev) => {
      if (show) {
        if (prev.includes(key)) return prev
        const next = [...prev]
        const tagActionIndex = next.indexOf('tagAction')
        if (tagActionIndex >= 0) next.splice(tagActionIndex, 0, key)
        else next.push(key)
        return next
      }
      return prev.filter((k) => k !== key)
    })
  }

  function moveColumn(from: string, to: string, side: ColumnDropSide) {
    setVisibleCols((prev) => {
      if (from === to || !prev.includes(from) || !prev.includes(to)) return prev
      const next = prev.filter((key) => key !== from)
      const targetIndex = next.indexOf(to)
      if (targetIndex < 0) return prev
      next.splice(side === 'before' ? targetIndex : targetIndex + 1, 0, from)
      if (next.length === prev.length && next.every((key, index) => key === prev[index])) return prev
      return next
    })
  }

  function restoreDefaultColumns() {
    setVisibleCols(defaultColumnOrder)
    setColWidths({})
  }

  function dismissColumnHint() {
    setColumnHintDismissed(true)
    try {
      localStorage.setItem(columnHintStorageKey, '1')
    } catch {
      // storage indisponível: ignora
    }
  }

  function cycleSort(key: 'emissao' | 'valor') {
    const fluxo = SORT_FLOW[key]
    const atual = fluxo.indexOf(sort)
    const proximo = fluxo[(atual + 1) % fluxo.length]
    setSort(proximo || 'issue_desc')
  }

  const columns = useMemo<Column<DocumentItem>[]>(() => {
    const cols: Column<DocumentItem>[] = [
      {
        key: 'sel',
        header: '',
        headerRender: () => (
          <input
            aria-label="Selecionar todas"
            type="checkbox"
            checked={allSelected}
            ref={(el) => { if (el) el.indeterminate = someSelected }}
            onChange={() => selecao.toggleAll(total)}
          />
        ),
        render: (r) => (
          <input aria-label={`Selecionar ${r.numero || r.chave}`} type="checkbox" checked={selecao.isSelected(keyOf(r))}
            onChange={(e) => selecao.toggleOne(keyOf(r), e.target.checked)} />
        ),
      },
      {
        key: 'ver',
        header: 'Ver nota',
        render: (r) => (
          <button type="button" aria-label={`Ver nota ${r.numero || r.chave}`} title="Detalhes da nota"
            className="inline-flex rounded-sm p-1 text-txt-secondary hover:bg-hover focus-ring"
            onClick={() => setDetailItem(r)}>
            <Eye className="h-4 w-4" />
          </button>
        ),
      },
    ]
    if (visible('emissao')) cols.push({
      key: 'emissao',
      header: 'Emissão',
      headerRender: () => (
        <button type="button" className="font-semibold focus-ring"
          onClick={() => cycleSort('emissao')}>
          {sort === 'issue_desc' ? 'Emissão ↓' : sort === 'issue_asc' ? 'Emissão ↑' : 'Emissão'}
        </button>
      ),
      render: (r) => <span className="whitespace-nowrap">{fmtDate(r.emitidaEm)}</span>,
    })
    if (visible('numero')) cols.push({
      key: 'numero', header: 'Número',
      render: (r) => <span className="whitespace-nowrap">{r.numero || '-'}{r.serie ? ` / ${r.serie}` : ''}</span>,
    })
    if (visible('valor')) cols.push({
      key: 'valor', header: 'Valor',
      headerRender: () => (
        <button type="button" className="font-semibold focus-ring"
          disabled={source !== 'document_index'}
          aria-description={source !== 'document_index' ? 'Ordenação por valor requer a consulta indexada' : undefined}
          onClick={() => cycleSort('valor')}>
          {sort === 'valor_desc' ? 'Valor ↓' : sort === 'valor_asc' ? 'Valor ↑' : 'Valor'}
        </button>
      ),
      render: (r) => <span className="whitespace-nowrap">{money(r.valor)}</span>,
    })
    if (visible('chave')) cols.push({
      key: 'chave', header: 'Chave de acesso',
      render: (r) => {
        const shown = compactKey && r.chave.length > 20 ? `${r.chave.slice(0, 10)}...${r.chave.slice(-6)}` : r.chave
        return (
          <div className="flex items-center gap-1">
            <span title={r.chave} className="whitespace-nowrap font-mono text-xs">{shown}</span>
            <button type="button" aria-label={`Copiar chave ${r.numero || ''}`} title="Copiar chave"
              className="rounded-sm p-0.5 text-txt-muted hover:bg-hover focus-ring"
              onClick={() => void copy(r.chave, 'Chave')}>
              <Copy className="h-3 w-3" />
            </button>
          </div>
        )
      },
    })
    if (visible('situacao')) cols.push({
      key: 'situacao', header: 'Status',
      render: (r) => <StatusBadge status={r.situacao as never} />,
    })
    if (visible('etiquetas')) cols.push({
      key: 'etiquetas', header: 'Etiquetas',
      render: (r) => {
        const aplicando = Boolean(tagOverlay[keyOf(r)]?.pending)
        const tagsAtuais = tagOverlay[keyOf(r)]?.tags ?? r.tags ?? []
        const filtrar = (id: string) => setFilters((f) => ({ ...f, tagIds: f.tagIds.includes(id) ? f.tagIds : [...f.tagIds, id] }))
        const visiveis = tagsAtuais.slice(0, 2)
        return (
          <div className={`flex flex-wrap items-center gap-1 ${aplicando ? 'animate-pulse opacity-70' : ''}`}
            aria-busy={aplicando}>
            {visiveis.map((t) => (
              <TagChip
                key={t.id}
                tag={t}
                pending={aplicando}
                onClick={filtrar}
                onRemove={(id) => {
                  const tag = tagsAtuais.find((item) => item.id === id)
                  if (tag) void removerTagDaLinha(r, tag)
                }}
                removeLabel={`Remover etiqueta ${t.name} da nota ${r.numero || r.chave}`}
              />
            ))}
            {tagsAtuais.length > 2 && (
              <DropdownMenu.Root>
                <DropdownMenu.Trigger asChild>
                  <button type="button" aria-label={`Ver mais ${tagsAtuais.length - 2} etiquetas`}
                    className="focus-ring rounded-full border px-1.5 text-[10px] text-[var(--ink-muted)]">
                    +{tagsAtuais.length - 2}
                  </button>
                </DropdownMenu.Trigger>
                <DropdownMenu.Portal>
                  <DropdownMenu.Content sideOffset={4} className="surface-raised z-40 flex max-w-[320px] flex-wrap gap-1 rounded-sm p-2 shadow">
                    {tagsAtuais.map((t) => (
                      <TagChip
                        key={t.id}
                        tag={t}
                        onClick={filtrar}
                        onRemove={(id) => {
                          const tag = tagsAtuais.find((item) => item.id === id)
                          if (tag) void removerTagDaLinha(r, tag)
                        }}
                        removeLabel={`Remover etiqueta ${t.name} da nota ${r.numero || r.chave}`}
                      />
                    ))}
                  </DropdownMenu.Content>
                </DropdownMenu.Portal>
              </DropdownMenu.Root>
            )}
            {!tagsAtuais.length && <span className="text-[var(--ink-muted)]">-</span>}
          </div>
        )
      },
    })
    if (visible('emitente')) cols.push({
      key: 'emitente', header: 'CNPJ/CPF emitente',
      render: (r) => (
        <div className="min-w-[170px] whitespace-nowrap">
          <div className="text-xs text-[var(--ink-primary)]">{formatCnpjCpf(r.emitenteCnpj) || '?'}</div>
          {r.emitenteNome && <div className="truncate text-[11px] text-[var(--ink-muted)]" title={r.emitenteNome}>{r.emitenteNome}</div>}
        </div>
      ),
    })
    if (visible('destinatario')) cols.push({
      key: 'destinatario', header: 'CNPJ/CPF destinatário',
      render: (r) => (
        <div className="min-w-[170px] whitespace-nowrap">
          <div className="text-xs text-[var(--ink-primary)]">{formatCnpjCpf(r.destinatarioCnpj) || '?'}</div>
          {r.destinatarioNome && <div className="truncate text-[11px] text-[var(--ink-muted)]" title={r.destinatarioNome}>{r.destinatarioNome}</div>}
        </div>
      ),
    })
    if (visible('nome')) cols.push({
      key: 'nome', header: 'Nome do emitente/destinatário',
      render: (r) => <span className="whitespace-nowrap text-xs">{r.emitenteNome || r.destinatarioNome || '-'}</span>,
    })
    if (visible('tipo')) cols.push({
      key: 'tipo', header: 'Tipo',
      render: (r) => <span className="whitespace-nowrap">{r.tipoLabel}</span>,
    })
    cols.push({
      key: 'tagAction', header: 'Etiquetar',
      render: (r) => {
        const tagsAtuais = tagOverlay[keyOf(r)]?.tags ?? r.tags ?? []
        return (
          <DropdownMenu.Root>
            <DropdownMenu.Trigger asChild>
              <button type="button" aria-label={`Etiquetar nota ${r.numero || r.chave}`} title="Etiquetar"
                className="inline-flex rounded-sm p-1 text-txt-secondary hover:bg-hover focus-ring">
                <TagIcon className="h-4 w-4" />
              </button>
            </DropdownMenu.Trigger>
            <DropdownMenu.Portal>
              <DropdownMenu.Content align="end" sideOffset={4} className="surface-raised z-40 w-56 p-2 shadow">
                {tags.length === 0 && <DropdownMenu.Item disabled className="text-xs text-[var(--ink-muted)]">Nenhuma etiqueta</DropdownMenu.Item>}
                {tags.map((t) => (
                  <DropdownMenu.CheckboxItem key={t.id} checked={tagsAtuais.some((x) => x.id === t.id)}
                    onCheckedChange={(checked) => void toggleRowTag(r, t.id, checked === true)}
                    className="flex cursor-pointer items-center gap-2 rounded-sm px-2 py-1.5 text-sm outline-none data-[highlighted]:bg-hover">
                    <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: t.color || '#64748b' }} />
                    {t.name}
                  </DropdownMenu.CheckboxItem>
                ))}
              </DropdownMenu.Content>
            </DropdownMenu.Portal>
          </DropdownMenu.Root>
        )
      },
    })
    const orderIndex = (key: string) => {
      const index = visibleCols.indexOf(key)
      return index < 0 ? Number.MAX_SAFE_INTEGER : index
    }
    const ordenadas = [...cols].sort((a, b) => {
      if (a.key === 'sel') return -1
      if (b.key === 'sel') return 1
      return orderIndex(a.key) - orderIndex(b.key)
    })
    return ordenadas.map((col) => ({
      ...col,
      ariaLabel: col.key === 'sel'
        ? 'Seleção'
        : col.key === 'ver'
          ? 'Ver nota'
          : col.key === 'tagAction'
            ? 'Etiquetar'
            : COLUMN_LABELS[col.key] ?? col.header,
      size: colWidths[col.key] ?? COLUMN_DEFAULT_WIDTHS[col.key],
      minSize: col.key === 'sel' ? 48 : 80,
      maxSize: 640,
      draggable: col.key !== 'sel',
      resizable: true,
    }))
  }, [items, selecao.state, visibleCols, colWidths, sort, compactKey, tags, tagOverlay, source, tagMenuOpen, total, allSelected, someSelected])

  const totalPages = Math.max(1, Math.ceil(total / pageSize))
  const tagsAtuaisDetalhe = detailItem
    ? (tagOverlay[keyOf(detailItem)]?.tags ?? detailItem.tags ?? [])
    : []
  const tagsDisponiveisDetalhe = detailItem
    ? tags.filter((t) => !tagsAtuaisDetalhe.some((atual) => atual.id === t.id))
    : []

  return (
    <>
      <div className="space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold">{title}</h1>
            <p className="mt-1 flex items-center gap-1.5 text-xs text-[var(--ink-muted)]">
              <span>Última consulta completa:</span>
              {lastSync ? (
                <span>{fmtDateTime(lastSync)}</span>
              ) : lastSyncLoading ? (
                <span className="inline-flex items-center gap-1">
                  <RefreshCw className="h-3 w-3 animate-spin" />
                  Carregando...
                </span>
              ) : (
                <span>nunca</span>
              )}
            </p>
          </div>
          <div className="flex items-center gap-2">
            {consultaHref && (() => {
              const bloqueado = Boolean(throttle?.bloqueado || throttle?.pausado)
              const label = bloqueado && throttle?.liberadoAs
                ? `Próxima consulta liberada às ${throttle.liberadoAs}`
                : 'Consulta completa'
              if (bloqueado) {
                return (
                  <Button disabled title={label}>
                    <RefreshCw className="mr-2 h-4 w-4" />{label}
                  </Button>
                )
              }
              return (
                <Link to={consultaHref}>
                  <Button><RefreshCw className="mr-2 h-4 w-4" />Consulta completa</Button>
                </Link>
              )
            })()}
          </div>
        </div>

        <div className="rounded-md border bg-[var(--surface-muted,#f6f7f9)] px-3 pb-3 pt-3 dark:bg-[var(--surface-muted)]">
          {tabs && tabs.length > 0 && (
            <div role="tablist" aria-label="Tipo de NF-e" className="mb-3 flex gap-4 border-b">
              {tabs.map((tab) => (
                <button key={tab.key} type="button" role="tab" aria-selected={activeTab === tab.key}
                  onClick={() => onTabChange?.(tab.key)}
                  className={`border-b-2 pb-2 text-sm font-medium focus-ring ${activeTab === tab.key
                    ? 'border-accent text-txt-primary' : 'border-transparent text-txt-muted hover:text-txt-primary'}`}>
                  {tab.label}
                </button>
              ))}
            </div>
          )}

          <div className="flex flex-col gap-3 md:flex-row md:items-end">
            <div className="md:w-[210px]">
              <label className="sr-only" htmlFor="qfield">Campo da busca</label>
              <select id="qfield" aria-label="Campo da busca" className={`${selectCls} w-full`}
                value={qField} onChange={(e) => setQField(e.target.value as FieldKey)}>
                {(Object.keys(cfg.fieldLabels) as FieldKey[]).map((key) => {
                  const enabled = key === 'conteudo' || source === 'document_index'
                  return (
                    <option key={key} value={key} disabled={!enabled}
                      title={!enabled ? 'Disponível quando a consulta por índice estiver ativa' : undefined}>
                      {cfg.fieldLabels[key]}
                    </option>
                  )
                })}
              </select>
            </div>
            <div className="min-w-0 flex-1">
              <Input label="Busca" labelHidden icon={<Search className="h-4 w-4" />}
                value={q} onChange={(e) => setQ(e.target.value)} placeholder="Buscar..."
                aria-label="Buscar documentos" />
            </div>
            <Button ref={filtrosBtnRef} variant="secondary" aria-label="Abrir filtros avançados" className="h-10 shrink-0" onClick={openDrawer}>
              <SlidersHorizontal className="mr-2 h-4 w-4" />Filtros{activeCount > 0 ? ` · ${activeCount}` : ''}
            </Button>
          </div>

          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t pt-3 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[var(--ink-muted)]">Período de emissão:</span>
              <select aria-label="Período de emissão" className={`${selectCls} w-auto`}
                value={periodPreset} onChange={(e) => applyPeriod(e.target.value as PeriodPreset)}>
                {(Object.keys(PRESET_LABEL) as PeriodPreset[]).map((preset) => (
                  <option key={preset} value={preset}>
                    {preset === 'padrao' ? defaultPeriodLabel : PRESET_LABEL[preset]}
                  </option>
                ))}
              </select>
              {periodPreset === 'personalizado' && (
                <>
                  <input aria-label="Emissão de" type="date" className={selectCls} value={issueFrom} onChange={(e) => setIssueFrom(e.target.value)} />
                  <span className="text-[var(--ink-muted)]">até</span>
                  <input aria-label="Emissão até" type="date" className={selectCls} value={issueTo} onChange={(e) => setIssueTo(e.target.value)} />
                </>
              )}
            </div>
            <div className="font-medium" data-testid="valor-total">
              {hasServerTotal ? (
                <>Valor total das {total} notas: {money(valorTotal!)}</>
              ) : (
                <>{total} notas</>
              )}
            </div>
          </div>
        </div>

        {hasNonDefault && (
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs text-[var(--ink-muted)]">Filtrando por:</span>
            {chips.map((chip, i) => (
              <button key={i} type="button" onClick={chip.clear}
                className="inline-flex items-center gap-1 rounded-full border px-2 py-1 text-xs focus-ring">
                {chip.label}<X className="h-3 w-3" />
              </button>
            ))}
            <button type="button" onClick={clearAll} className="text-xs underline focus-ring">Limpar filtros</button>
          </div>
        )}

        <div className="flex flex-col gap-2 lg:flex-row lg:items-center lg:justify-between">
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <div className="relative" ref={colManagerRef}>
              <Button variant="secondary" aria-expanded={colManagerOpen} aria-haspopup="dialog"
                onClick={() => setColManagerOpen((aberto) => !aberto)}>
                Colunas <ChevronDown className="ml-1 h-4 w-4" />
              </Button>
              {colManagerOpen && (
                <div role="dialog" aria-label="Colunas" aria-modal={false}
                  className="surface-raised absolute left-0 top-full z-40 mt-2 w-72 rounded-sm border p-3 shadow"
                  onKeyDown={(event) => {
                    if (event.key === 'Escape') {
                      event.stopPropagation()
                      setColManagerOpen(false)
                    }
                  }}>
                  <label className="mb-1 block text-xs font-medium text-[var(--ink-muted)]" htmlFor="col-search">
                    Buscar coluna
                  </label>
                  <input id="col-search" autoFocus value={colSearch}
                    onChange={(event) => setColSearch(event.target.value)}
                    placeholder="Buscar coluna..."
                    className="field h-9 w-full rounded-sm px-2 text-sm" />
                  <div className="mt-2 max-h-64 space-y-1 overflow-y-auto">
                    {(() => {
                      const termo = colSearch.trim().toLowerCase()
                      const grupos = [...new Set(colKeys.map((key) => COLUMN_GROUPS[key] ?? 'Outras'))]
                      return grupos.map((grupo) => {
                        const itens = colKeys.filter((key) =>
                          (COLUMN_GROUPS[key] ?? 'Outras') === grupo &&
                          (!termo || COLUMN_LABELS[key].toLowerCase().includes(termo)),
                        )
                        if (!itens.length) return null
                        return (
                          <div key={grupo} role="group" aria-label={grupo}>
                            <p className="px-1 pt-2 text-[10px] font-semibold uppercase tracking-wide text-[var(--ink-muted)]">
                              {grupo}
                            </p>
                            {itens.map((key) => (
                              <label key={key}
                                className="flex cursor-pointer items-center gap-2 rounded-sm px-1 py-1 text-sm hover:bg-hover">
                                <input type="checkbox" aria-label={COLUMN_LABELS[key]}
                                  checked={visibleCols.includes(key)}
                                  onChange={(event) => toggleColumn(key, event.target.checked)} />
                                <span>{COLUMN_LABELS[key]}</span>
                              </label>
                            ))}
                          </div>
                        )
                      })
                    })()}
                  </div>
                  {hiddenCols.length > 0 && (
                    <div className="mt-2 border-t pt-2 text-xs text-[var(--ink-muted)]">
                      <span>{hiddenCols.length} oculta(s)</span>
                      <div className="mt-1 flex flex-wrap gap-1">
                        {hiddenCols.map((key) => (
                          <button key={key} type="button" onClick={() => toggleColumn(key, true)}
                            className="rounded-full border px-2 py-0.5 text-xs focus-ring"
                            aria-label={`Mostrar coluna ${COLUMN_LABELS[key]}`}>
                            + {COLUMN_LABELS[key]}
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                  <div className="mt-3 flex items-center justify-between border-t pt-2">
                    <button type="button" className="text-xs underline focus-ring"
                      onClick={restoreDefaultColumns}>
                      Restaurar colunas padrão
                    </button>
                    <Button variant="secondary" size="sm" onClick={() => setColManagerOpen(false)}>Fechar</Button>
                  </div>
                </div>
              )}
            </div>

            <TagDropdown
              open={tagMenuOpen}
              onOpenChange={setTagMenuOpen}
              tags={tags}
              loading={tagsLoading}
              docs={selectedItems}
              selectionCount={pageSelectionCount}
              tagCounts={selectionTagCounts ?? undefined}
              canManage={canManage}
              applying={aplicarTags.isPending}
              error={aplicarTags.isError ? (aplicarTags.error as Error).message : null}
              job={job}
              onApply={(changes) => aplicarChanges(changes, {
                refs: selectedItems.map(refOf),
                total: pageSelectionCount,
                title: 'Etiquetas atualizadas',
              })}
              onManage={() => setTagManagerOpen(true)}
              onCreate={abrirNovaEtiqueta}
              onClearSelection={() => selecao.limpar()}
            />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs text-[var(--ink-muted)]" aria-live="polite">
              {`Selecionadas: ${selectionCount} / ${total}`}
            </span>

            <DropdownMenu.Root>
              <DropdownMenu.Trigger asChild>
                <Button variant="secondary" disabled={!!exportingReport} aria-label="Relatórios">
                  {exportingReport ? 'Gerando relatório...' : 'Relatórios'} <ChevronDown className="ml-1 h-4 w-4" />
                </Button>
              </DropdownMenu.Trigger>
              <DropdownMenu.Portal>
                <DropdownMenu.Content align="end" sideOffset={6} className="surface-raised z-40 w-72 p-2 shadow">
                  <DropdownMenu.Item disabled={!canExportReport || !!exportingReport} onSelect={() => void exportarRelatorio('selecionadas')}
                    className="cursor-pointer rounded-sm px-2 py-1.5 text-sm outline-none data-[highlighted]:bg-hover">
                    Exportar colunas selecionadas
                  </DropdownMenu.Item>
                  <DropdownMenu.Item disabled={!canExportReport || !!exportingReport} onSelect={() => void exportarRelatorio('todas')}
                    className="cursor-pointer rounded-sm px-2 py-1.5 text-sm outline-none data-[highlighted]:bg-hover">
                    Exportar todas as colunas
                  </DropdownMenu.Item>
                </DropdownMenu.Content>
              </DropdownMenu.Portal>
            </DropdownMenu.Root>

            <DropdownMenu.Root>
              <DropdownMenu.Trigger asChild>
                <Button variant="secondary">Baixar e compartilhar <ChevronDown className="ml-1 h-4 w-4" /></Button>
              </DropdownMenu.Trigger>
              <DropdownMenu.Portal>
                <DropdownMenu.Content align="end" sideOffset={6} className="surface-raised z-40 w-60 p-2 shadow">
                  <DropdownMenu.Item disabled={selectedItems.length === 0} onSelect={() => void downloadSelectedXml()}
                    className="cursor-pointer rounded-sm px-2 py-1.5 text-sm outline-none data-[highlighted]:bg-hover">
                    <Download className="mr-2 inline h-4 w-4" />XML (ZIP)
                  </DropdownMenu.Item>
                  <DropdownMenu.Item
                    disabled={selectedItems.length === 0 || !selectedItems.every((i) => ['nfce', 'nfe_recebida', 'nfe_emitida', 'nfse'].includes(i.documentType) && i.xmlDisponivel && i.documentoNivel !== 'resumo')}
                    title="DANFE dispon??vel para notas com XML autorizado (m?x. 50 por lote)"
                    onSelect={() => {
                      const itens = selectedItems.filter((i) => ['nfce', 'nfe_recebida', 'nfe_emitida', 'nfse'].includes(i.documentType))
                      if (!selectedCompanyId || itens.length === 0) return
                      void danfeService.downloadZip(selectedCompanyId, itens.map((i) => ({
                        documentType: i.documentType as DanfeTipo,
                        documentKey: i.chave,
                      }))).catch((e: unknown) => toast.error('Falha ao gerar DANFEs', e instanceof Error ? e.message : undefined))
                    }}
                    className="cursor-pointer rounded-sm px-2 py-1.5 text-sm outline-none data-[highlighted]:bg-hover disabled:text-[var(--ink-muted)]">
                    DANFE (ZIP de PDFs)
                  </DropdownMenu.Item>
                </DropdownMenu.Content>
              </DropdownMenu.Portal>
            </DropdownMenu.Root>
          </div>
        </div>

        {!columnHintDismissed && (
          <div
            role="note"
            className="flex items-center gap-2 rounded-sm border border-line bg-subtle px-3 py-1.5 text-xs text-txt-muted"
          >
            <Info className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            <span className="min-w-0 flex-1">Arraste os títulos das colunas para reorganizá-las.</span>
            <button
              type="button"
              onClick={dismissColumnHint}
              aria-label="Fechar dica"
              title="Fechar dica"
              className="rounded-sm px-1 text-sm leading-none text-txt-muted hover:bg-hover hover:text-txt-primary focus-ring"
            >
              <span aria-hidden="true">×</span>
            </button>
          </div>
        )}

        {error ? (
          <Card className="p-8 text-center">
            <p className="text-sm font-medium text-txt-primary">Não foi possível carregar os documentos.</p>
            <p className="mt-1 text-xs text-[var(--ink-muted)]">{error}</p>
            <Button className="mt-4" onClick={() => void load()}>
              <RefreshCw className="mr-2 h-4 w-4" />Tentar novamente
            </Button>
          </Card>
        ) : (
          <Card className="overflow-hidden p-0">
            <Table<DocumentItem>
              columns={columns}
              data={items}
              rowKey={keyOf}
              isLoading={loading}
              onColumnReorder={moveColumn}
              onColumnResize={(key, width) => setColWidths((prev) => ({ ...prev, [key]: width }))}
              empty={
                <div className="p-8 text-center text-sm text-[var(--ink-muted)]">
                  <p>Nenhum documento no período.</p>
                  {consultaHref && (
                    <Link to={consultaHref} className="mt-2 inline-block underline">Usar Consulta completa para buscar na SEFAZ</Link>
                  )}
                </div>
              }
            />
          </Card>
        )}

        <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
          <div className="flex items-center gap-2">
            <span className="text-[var(--ink-muted)]">Itens por página</span>
            <select aria-label="Itens por página" className={`${selectCls} w-[88px]`} value={pageSize}
              onChange={(e) => setPageSize(Number(e.target.value))}>
              {[15, 30, 50].map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-[var(--ink-muted)]">Página {page} de {totalPages}</span>
            <Button variant="secondary" disabled={page <= 1 || loading} onClick={() => setPage((p) => Math.max(1, p - 1))}>Anterior</Button>
            <Button variant="secondary" disabled={page >= totalPages || loading} onClick={() => setPage((p) => Math.min(totalPages, p + 1))}>Próxima</Button>
          </div>
        </div>
      </div>

      <FilterDrawer
        open={drawerOpen}
        onOpenChange={(open) => {
          setDrawerOpen(open)
          if (!open) {
            window.setTimeout(() => filtrosBtnRef.current?.focus(), 0)
          }
        }}
        fields={fields}
        values={draft}
        onChange={(patch) => setDraft((atual) => ({ ...atual, ...patch }))}
        dateFields={cfg.dateFields}
        dateField={draftDateField}
        onDateFieldChange={setDraftDateField}
        issueFrom={draftFrom}
        issueTo={draftTo}
        onIssueFromChange={(value) => { setDraftFrom(value); setDraftPreset('personalizado') }}
        onIssueToChange={(value) => { setDraftTo(value); setDraftPreset('personalizado') }}
        periodPreset={draftPreset}
        onPeriodPreset={draftPresetChange}
        activeCount={draftCount}
        onClear={clearDrawer}
        onApply={applyDrawer}
        facets={facets}
        facetsLoading={facetsLoading}
        facetsError={facetsError}
        onRetryFacets={() => setFacetsRetry((v) => v + 1)}
        capabilities={capabilities}
        tags={tags}
        canManageTags={canManage}
        onCreateTag={() => { setDrawerOpen(false); abrirNovaEtiqueta() }}
        onManageTags={() => { setDrawerOpen(false); setTagManagerOpen(true) }}
      />

      <Modal open={detailItem !== null} onOpenChange={(open) => { if (!open) setDetailItem(null) }}
        title="Detalhes da nota" description={detailItem?.tipoLabel}>
        {detailItem && (
          <div className="space-y-4 text-sm">
            <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div><dt className="text-xs text-[var(--ink-muted)]">Chave de acesso</dt>
                <dd className="flex items-center gap-2 font-mono text-xs">
                  <span className="break-all">{detailItem.chave}</span>
                  <button type="button" aria-label="Copiar chave" className="focus-ring rounded-sm p-1 hover:bg-hover"
                    onClick={() => void copy(detailItem.chave, 'Chave')}><Copy className="h-3.5 w-3.5" /></button>
                </dd>
              </div>
              <div><dt className="text-xs text-[var(--ink-muted)]">Número / Série</dt><dd>{detailItem.numero || '-'} / {detailItem.serie || '-'}</dd></div>
              <div><dt className="text-xs text-[var(--ink-muted)]">Emissão</dt><dd>{fmtDate(detailItem.emitidaEm)}</dd></div>
              <div><dt className="text-xs text-[var(--ink-muted)]">Valor</dt><dd>{money(detailItem.valor)}</dd></div>
              <div><dt className="text-xs text-[var(--ink-muted)]">Situação</dt><dd>{detailItem.situacao || 'Desconhecida'}</dd></div>
              <div><dt className="text-xs text-[var(--ink-muted)]">Origem</dt><dd>{detailItem.origem || '-'}</dd></div>
              <div><dt className="text-xs text-[var(--ink-muted)]">Nível</dt><dd>{detailItem.documentoNivel === 'resumo' ? 'Resumo' : 'Completo'}</dd></div>
              <div><dt className="text-xs text-[var(--ink-muted)]">Emitente</dt><dd>{formatCnpjCpf(detailItem.emitenteCnpj)}{detailItem.emitenteNome ? ` · ${detailItem.emitenteNome}` : ''}</dd></div>
              <div><dt className="text-xs text-[var(--ink-muted)]">Destinatário</dt><dd>{formatCnpjCpf(detailItem.destinatarioCnpj)}{detailItem.destinatarioNome ? ` · ${detailItem.destinatarioNome}` : ''}</dd></div>
            </dl>
            <div>
              <p className="text-xs text-[var(--ink-muted)]">Etiquetas</p>
              <div className="mt-1 flex flex-wrap items-center gap-1">
                {tagsAtuaisDetalhe.length
                  ? tagsAtuaisDetalhe.map((t) => (
                    <TagChip
                      key={t.id}
                      tag={t}
                      onRemove={(id) => {
                        const tag = tagsAtuaisDetalhe.find((item) => item.id === id)
                        if (tag) void removerTagDaLinha(detailItem, tag)
                      }}
                      removeLabel={`Remover etiqueta ${t.name} da nota ${detailItem.numero || detailItem.chave}`}
                    />
                  ))
                  : <span className="text-[var(--ink-muted)]">-</span>}
                <DropdownMenu.Root>
                  <DropdownMenu.Trigger asChild>
                    <button type="button" className="focus-ring rounded-full border px-2 py-0.5 text-[11px]">
                      + Etiqueta
                    </button>
                  </DropdownMenu.Trigger>
                  <DropdownMenu.Portal>
                    <DropdownMenu.Content align="start" sideOffset={4} className="surface-raised z-40 w-56 p-2 shadow">
                      {tagsDisponiveisDetalhe.length === 0 && (
                        <DropdownMenu.Item disabled className="text-xs text-[var(--ink-muted)]">Todas as etiquetas já estão na nota</DropdownMenu.Item>
                      )}
                      {tagsDisponiveisDetalhe.map((t) => (
                        <DropdownMenu.Item key={t.id} onSelect={() => void adicionarTagNaLinha(detailItem, t)}
                          className="flex cursor-pointer items-center gap-2 rounded-sm px-2 py-1.5 text-sm outline-none data-[highlighted]:bg-hover">
                          <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: t.color || '#64748b' }} />
                          {t.name}
                        </DropdownMenu.Item>
                      ))}
                    </DropdownMenu.Content>
                  </DropdownMenu.Portal>
                </DropdownMenu.Root>
              </div>
            </div>
            <div className="flex flex-wrap gap-2 border-t pt-4">
              <Button disabled={!detailItem.xmlDisponivel || !selectedCompanyId}
                title={detailItem.xmlDisponivel ? 'Baixar XML' : 'XML indisponível (retenção ou resumo)'}
                onClick={() => {
                  if (!selectedCompanyId) return
                  void documentsService.downloadZip(selectedCompanyId, [{ document_type: detailItem.documentType, document_key: detailItem.chave }])
                    .then(() => toast.success('XML baixado'))
                    .catch((e: unknown) => toast.error('Falha ao baixar XML', e instanceof Error ? e.message : ''))
                }}>
                <Download className="mr-2 h-4 w-4" />Baixar XML
              </Button>
              <Button variant="secondary"
                disabled={!detailItem.xmlDisponivel || !['nfce', 'nfe_recebida', 'nfe_emitida', 'nfse'].includes(detailItem.documentType) || detailItem.documentoNivel === 'resumo'}
                title={detailItem.documentoNivel === 'resumo'
                  ? 'DANFE indisponível: nota em resumo, sem XML completo'
                  : !detailItem.xmlDisponivel
                    ? 'DANFE indisponível: XML não armazenado (retenção de 100 dias)'
                    : 'Abrir DANFE (requer XML autorizado)'}
                onClick={() => abrirDanfe(detailItem)}>
                <FileText className="mr-2 h-4 w-4" />{detailItem.documentType === 'nfse' ? 'Visualizar DANFSe' : 'Visualizar DANFE'}
              </Button>
            </div>
          </div>
        )}
      </Modal>

      {canManage && (
        <>
          <TagManager
            open={tagManagerOpen}
            onOpenChange={setTagManagerOpen}
            companyId={selectedCompanyId ?? ''}
            tags={tags}
            onCreate={() => { setTagManagerOpen(false); abrirNovaEtiqueta() }}
            onEdit={abrirEdicao}
          />
          <TagFormModal
            open={tagFormOpen}
            onOpenChange={setTagFormOpen}
            companyId={selectedCompanyId ?? ''}
            tag={tagEditando}
            existing={tags}
            initialName={formInitialName}
          />
        </>
      )}

      {danfeViewer && (
        <DanfeViewer
          open={danfeViewer !== null}
          onOpenChange={(open) => { if (!open) setDanfeViewer(null) }}
          documentType={danfeViewer.documentType}
          documentKey={danfeViewer.documentKey}
        />
      )}
    </>
  )
}
