import * as Dialog from '@radix-ui/react-dialog'
import * as DropdownMenu from '@radix-ui/react-dropdown-menu'
import {
  Check,
  ChevronDown,
  Copy,
  Download,
  Eye,
  FileText,
  Filter,
  RefreshCw,
  Search,
  SlidersHorizontal,
  Tag as TagIcon,
  X,
} from 'lucide-react'
import { useEffect, useMemo, useRef, useState, type DragEvent as ReactDragEvent, type PointerEvent as ReactPointerEvent } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router-dom'
import { Button, Card, Input, Modal, StatusBadge, Table, useToast, type Column } from '@/design-system'
import {
  BulkSelectionBanner, TagChip, TagDropdown, TagFilter, TagFormModal, TagManager,
  useTagJob, useTagsQuery, type TagFilterValue,
} from '@/features/tags'
import { aplicarTagsLocalmente, type TriState } from '@/features/tags'
import type { ApplyTagsPayload, ApplyTagsResult, TagJob } from '@/services/tags.service'
import { useAuth } from '@/features/auth/AuthProvider'
import { useCompany } from '@/features/empresas/CompanyProvider'
import { documentsService, type DocumentItem, type DocumentsFilters, type DocumentsResponse } from '@/services/documents.service'
import { nfeEmitidasService } from '@/services/nfeEmitidas.service'
import { nfeService, type NfeThrottleState } from '@/services/nfe.service'
import { danfeService, type DanfeTipo } from '@/services/danfe.service'
import { tagsService, type DocumentType, type Tag } from '@/services/tags.service'
import {
  COLUMN_GROUPS,
  COLUMN_LABELS,
  TAG_PALETTE,
  documentConfig,
  type DrawerFieldKey,
  type FieldKey,
} from './documentConfig'
import { DanfeViewer } from './DanfeViewer'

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
  'q', 'q_field', 'status', 'period', 'issue_from', 'issue_to', 'serie', 'numero', 'origem',
  'valor_min', 'valor_max', 'imported_from', 'imported_to', 'cfop', 'finalidade', 'evento',
  'nivel', 'tag_ids', 'tag', 'tag_mode', 'untagged', 'page', 'page_size', 'sort',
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

function fmtDateBR(iso: string) {
  if (!iso) return ''
  const [y, m, d] = iso.split('-')
  return y && m && d ? `${d}/${m}/${y}` : iso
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

function isoDateDaysAgo(days: number) {
  const d = new Date()
  d.setDate(d.getDate() - days)
  return d.toISOString().slice(0, 10)
}

type SortState = 'issue_desc' | 'issue_asc' | 'valor_desc' | 'valor_asc'

const SORT_FLOW: Record<'emissao' | 'valor', (SortState | '')[]> = {
  emissao: ['issue_desc', 'issue_asc', ''],
  valor: ['valor_desc', 'valor_asc', ''],
}

export function DocumentExplorer({ title, types, tabs, activeTab, onTabChange, consultaHref }: Props) {
  const { selectedCompanyId } = useCompany()
  const { profile } = useAuth()
  const toast = useToast()
  const [sp, setSp] = useSearchParams()
  const cfg = documentConfig[types[0] ?? 'nfce']
  const defaultPeriod = '90'
  const activeAba = tabs?.find((t) => t.key === activeTab)?.aba ?? undefined

  const { data: tags = [], isLoading: tagsLoading } = useTagsQuery(selectedCompanyId, '', '')
  const aplicarTags = useMutation({ mutationFn: (payload: ApplyTagsPayload) => tagsService.apply(payload) })
  const canManage = profile?.role !== 'contador'

  const [q, setQ] = useState(sp.get('q') ?? '')
  const [qField, setQField] = useState<FieldKey>((sp.get('q_field') as FieldKey) || 'conteudo')
  const [status, setStatus] = useState(sp.get('status') ?? '')
  const [issueFrom, setIssueFrom] = useState(sp.get('issue_from') ?? isoDateDaysAgo(90))
  const [issueTo, setIssueTo] = useState(sp.get('issue_to') ?? '')
  const [periodPreset, setPeriodPreset] = useState(sp.get('period') ?? defaultPeriod)
  const [serie, setSerie] = useState(sp.get('serie') ?? '')
  const [numero, setNumero] = useState(sp.get('numero') ?? '')
  const [origem, setOrigem] = useState(sp.get('origem') ?? '')
  const [valorMin, setValorMin] = useState(sp.get('valor_min') ?? '')
  const [valorMax, setValorMax] = useState(sp.get('valor_max') ?? '')
  const [importedFrom, setImportedFrom] = useState(sp.get('imported_from') ?? '')
  const [importedTo, setImportedTo] = useState(sp.get('imported_to') ?? '')
  const [cfops, setCfops] = useState<string[]>(sp.getAll('cfop'))
  const [finalidade, setFinalidade] = useState(sp.get('finalidade') ?? '')
  const [eventos, setEventos] = useState<string[]>(sp.getAll('evento'))
  const [nivel, setNivel] = useState(sp.get('nivel') ?? '')
  const [tagFilter, setTagFilter] = useState<string[]>(() =>
    [...new Set([...sp.getAll('tag_ids'), ...sp.getAll('tag')])],
  )
  const [tagMode, setTagMode] = useState<'and' | 'or'>(sp.get('tag_mode') === 'and' ? 'and' : 'or')
  const [untagged, setUntagged] = useState(sp.get('untagged') === 'true')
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
  const [throttle, setThrottle] = useState<NfeThrottleState | null>(null)
  const [selected, setSelected] = useState<Record<string, boolean>>({})
  const [detailItem, setDetailItem] = useState<DocumentItem | null>(null)
  const [danfeViewer, setDanfeViewer] = useState<{ documentType: DanfeTipo; documentKey: string } | null>(null)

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

  const [drawerOpen, setDrawerOpen] = useState(false)
  const [dStatus, setDStatus] = useState(status)
  const [dSerie, setDSerie] = useState(serie)
  const [dNumero, setDNumero] = useState(numero)
  const [dOrigem, setDOrigem] = useState(origem)
  const [dValorMin, setDValorMin] = useState(valorMin)
  const [dValorMax, setDValorMax] = useState(valorMax)
  const [dImportedFrom, setDImportedFrom] = useState(importedFrom)
  const [dImportedTo, setDImportedTo] = useState(importedTo)
  const [dCfops, setDCfops] = useState<string[]>(cfops)
  const [dFinalidade, setDFinalidade] = useState(finalidade)
  const [dEventos, setDEventos] = useState<string[]>(eventos)
  const [dNivel, setDNivel] = useState(nivel)
  const [dTags, setDTags] = useState<string[]>(tagFilter)
  const [dTagMode, setDTagMode] = useState<'and' | 'or'>(tagMode)
  const [dUntagged, setDUntagged] = useState(untagged)

  const [tagMenuOpen, setTagMenuOpen] = useState(false)
  const [tagManagerOpen, setTagManagerOpen] = useState(false)
  const [tagFormOpen, setTagFormOpen] = useState(false)
  const [tagEditando, setTagEditando] = useState<Tag | null>(null)
  const [formInitialName, setFormInitialName] = useState('')
  const [allFiltered, setAllFiltered] = useState(false)
  const [jobId, setJobId] = useState<string | null>(null)
  const [tagOverlay, setTagOverlay] = useState<Record<string, { tags: Tag[]; pending: boolean }>>({})
  const { data: job } = useTagJob(jobId)

  const colStorageKey = `myxml-cols-v3-${profile?.id ?? 'anon'}-${types.join('-')}-${activeTab ?? 'all'}`
  const [visibleCols, setVisibleCols] = useState<string[]>(() => {
    try {
      const raw = JSON.parse(localStorage.getItem(colStorageKey) || 'null')
      return Array.isArray(raw) && raw.length ? raw : cfg.defaultColumns
    } catch {
      return cfg.defaultColumns
    }
  })
  const [colWidths, setColWidths] = useState<Record<string, number>>(() => {
    try {
      const raw = JSON.parse(localStorage.getItem(`${colStorageKey}:widths`) || 'null')
      return raw && typeof raw === 'object' ? (raw as Record<string, number>) : {}
    } catch {
      return {}
    }
  })

  useEffect(() => {
    setPage(1)
  }, [selectedCompanyId, q, qField, status, issueFrom, issueTo, serie, numero, origem, valorMin, valorMax,
    importedFrom, importedTo, cfops.join(','), finalidade, eventos.join(','), nivel, tagFilter.join(','),
    tagMode, untagged, pageSize, sort, types.join(',')])

  useEffect(() => {
    setSelected({})
    setAllFiltered(false)
    setTagOverlay({})
  }, [selectedCompanyId, page, types.join(','), tagFilter.join(','), tagMode, untagged])

  const [colManagerOpen, setColManagerOpen] = useState(false)
  const [colSearch, setColSearch] = useState('')
  const colManagerRef = useRef<HTMLDivElement | null>(null)
  const [dragColKey, setDragColKey] = useState<string | null>(null)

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
    localStorage.setItem(colStorageKey, JSON.stringify(visibleCols))
  }, [colStorageKey, visibleCols])

  useEffect(() => {
    try {
      localStorage.setItem(`${colStorageKey}:widths`, JSON.stringify(colWidths))
    } catch {
      // storage indisponível: ignora
    }
  }, [colStorageKey, colWidths])

  useEffect(() => {
    if (periodPreset === '30' || periodPreset === '60' || periodPreset === '90') {
      setIssueFrom(isoDateDaysAgo(Number(periodPreset)))
      setIssueTo('')
    } else if (periodPreset === 'all') {
      setIssueFrom('')
      setIssueTo('')
    }
  }, [periodPreset])

  useEffect(() => {
    setSp((prev) => {
      const next = new URLSearchParams(prev)
      for (const key of OWNED_PARAMS) next.delete(key)
      if (q) next.set('q', q)
      if (q && qField !== 'conteudo') next.set('q_field', qField)
      if (status) next.set('status', status)
      if (periodPreset !== defaultPeriod) next.set('period', periodPreset)
      if (issueFrom && !(periodPreset === '90' && issueFrom === isoDateDaysAgo(90))) next.set('issue_from', issueFrom)
      if (issueTo) next.set('issue_to', issueTo)
      if (serie) next.set('serie', serie)
      if (numero) next.set('numero', numero)
      if (origem) next.set('origem', origem)
      if (valorMin) next.set('valor_min', valorMin)
      if (valorMax) next.set('valor_max', valorMax)
      if (importedFrom) next.set('imported_from', importedFrom)
      if (importedTo) next.set('imported_to', importedTo)
      for (const c of cfops) next.append('cfop', c)
      if (finalidade) next.set('finalidade', finalidade)
      for (const e of eventos) next.append('evento', e)
      if (nivel) next.set('nivel', nivel)
      for (const t of tagFilter) next.append('tag_ids', t)
      if (tagMode === 'and') next.set('tag_mode', 'and')
      if (untagged) next.set('untagged', 'true')
      if (page > 1) next.set('page', String(page))
      if (pageSize !== 15) next.set('page_size', String(pageSize))
      if (sort !== 'issue_desc') next.set('sort', sort)
      return next
    })
  }, [q, qField, status, issueFrom, issueTo, periodPreset, serie, numero, origem, valorMin, valorMax,
    importedFrom, importedTo, cfops, finalidade, eventos, nivel, tagFilter, tagMode, untagged, page, pageSize, sort, setSp])

  useEffect(() => {
    if (!selectedCompanyId || !types[0]) {
      setLastSync(null)
      return
    }
    let alive = true
    documentsService.getSyncState(selectedCompanyId, types[0])
      .then((r) => { if (alive) setLastSync(r.lastFullSyncAt) })
      .catch(() => { if (alive) setLastSync(null) })
    return () => { alive = false }
  }, [selectedCompanyId, types])

  const load = async () => {
    if (!selectedCompanyId) return
    setLoading(true)
    setError(null)
    const filters: DocumentsFilters = {
      companyId: selectedCompanyId,
      types,
      aba: activeAba,
      q: q.trim() || undefined,
      qField,
      status: status || undefined,
      issueFrom: issueFrom || undefined,
      issueTo: issueTo || undefined,
      serie: serie || undefined,
      numero: numero || undefined,
      origem: origem || undefined,
      valorMin: valorMin ? Number(valorMin) : undefined,
      valorMax: valorMax ? Number(valorMax) : undefined,
      importedFrom: importedFrom || undefined,
      importedTo: importedTo || undefined,
      cfops: cfops.length ? cfops : undefined,
      finalidade: finalidade || undefined,
      eventos: eventos.length ? eventos : undefined,
      nivel: nivel || undefined,
      tagIds: tagFilter.length ? tagFilter : undefined,
      tagMode: tagMode === 'and' ? 'all' : 'any',
      untagged,
      page,
      pageSize,
      sort,
    }
    try {
      let res: DocumentsResponse
      try {
        res = await documentsService.listQuery(filters)
      } catch {
        res = await documentsService.list(filters)
      }
      setItems(res.items)
      setTotal(res.total)
      // Nunca inventar total: sem valor_total do servidor, manter null.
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
  }, [selectedCompanyId, q, qField, status, issueFrom, issueTo, serie, numero, origem, valorMin, valorMax,
    importedFrom, importedTo, cfops.join(','), finalidade, eventos.join(','), nivel, tagFilter.join(','),
    tagMode, untagged, page, pageSize, sort, types.join(','), activeAba])

  useEffect(() => {
    if (!job) return
    if (job.status === 'completed') {
      setJobId(null)
      setTagOverlay({})
      void load()
      toast.success('Lote concluído', `${job.affected} alteração(ões) em ${job.total} notas.`)
    } else if (job.status === 'failed') {
      setJobId(null)
      setTagOverlay({})
      toast.error('Falha no lote', job.error ?? 'Tente novamente.')
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [job?.status])

  const keyOf = (item: DocumentItem) => `${item.documentType}:${item.chave}`
  const allSelected = items.length > 0 && items.every((i) => selected[keyOf(i)])
  const selectedItems = items.filter((i) => selected[keyOf(i)])
  const canExport = selectedItems.length > 0
  const hasServerTotal = valorTotal != null && source === 'document_index'

  async function copy(text: string, label: string) {
    try {
      await navigator.clipboard.writeText(text)
      toast.success(`${label} copiada`)
    } catch {
      toast.info(`Copie manualmente: ${text}`)
    }
  }

  async function downloadSelectedXml() {
    if (!selectedCompanyId || !canExport) return
    try {
      await documentsService.downloadZip(selectedCompanyId, selectedItems.map((i) => ({ document_type: i.documentType, document_key: i.chave })))
      toast.success('ZIP gerado', `${selectedItems.length} item(ns).`)
    } catch (e: unknown) {
      toast.error('Falha ao gerar ZIP', e instanceof Error ? e.message : 'Tente novamente.')
    }
  }

  function abrirDanfe(item: DocumentItem) {
    if (!['nfce', 'nfe_recebida', 'nfe_emitida'].includes(item.documentType)) return
    // Fecha o modal de detalhes para o DANFE abrir por cima, sem sobreposição.
    setDetailItem(null)
    setDanfeViewer({ documentType: item.documentType as DanfeTipo, documentKey: item.chave })
  }

  async function exportXlsx() {
    if (!selectedCompanyId || !canExport) return
    try {
      await documentsService.exportXlsx(selectedCompanyId, selectedItems.map((i) => ({ document_type: i.documentType, document_key: i.chave })))
      toast.success('Excel gerado', `${selectedItems.length} item(ns).`)
    } catch (e: unknown) {
      toast.error('Falha ao gerar Excel', e instanceof Error ? e.message : 'Tente novamente.')
    }
  }

  const refOf = (item: DocumentItem) => ({ document_type: item.documentType, document_key: item.chave })
  const selectionCount = allFiltered ? total : selectedItems.length

  function filtroAtual(): Record<string, unknown> {
    return {
      types, q: q.trim() || undefined, qField, status: status || undefined,
      issueFrom: issueFrom || undefined, issueTo: issueTo || undefined,
      serie: serie || undefined, numero: numero || undefined, origem: origem || undefined,
      cfops, finalidade: finalidade || undefined, eventos, nivel: nivel || undefined,
      tagIds: tagFilter, tagMode, untagged,
    }
  }

  const payloadBase: Omit<ApplyTagsPayload, 'companyId' | 'tagIdsToAdd' | 'tagIdsToRemove'> = allFiltered
    ? {
        filter: filtroAtual(),
        excludeIds: items.filter((i) => !selected[keyOf(i)]).map(refOf),
        total,
      }
    : { documentIds: selectedItems.map(refOf), total: selectedItems.length }

  async function desfazer(payload: ApplyTagsPayload, add: string[], remove: string[]) {
    try {
      const res = (await tagsService.apply({ ...payload, tagIdsToAdd: remove, tagIdsToRemove: add })) as ApplyTagsResult
      if (res.jobId) {
        setJobId(res.jobId)
        toast.info('Desfazendo em lote…')
      } else {
        setTagOverlay({})
        await load()
        toast.success('Aplicação desfeita')
      }
    } catch (e: unknown) {
      toast.error('Não foi possível desfazer', e instanceof Error ? e.message : undefined)
    }
  }

  async function aplicar(add: string[], remove: string[], override?: Partial<ApplyTagsPayload>) {
    if (!selectedCompanyId) return
    const payload: ApplyTagsPayload = {
      companyId: selectedCompanyId, tagIdsToAdd: add, tagIdsToRemove: remove, ...payloadBase, ...override,
    }
    const anterior = tagOverlay
    const alvo = override?.documentIds ? items.filter((i) => override.documentIds?.some((r) => r.document_key === i.chave)) : (allFiltered ? items : selectedItems)
    const novos = aplicarTagsLocalmente(alvo, alvo.map(refOf), tags, add, remove)
    setTagOverlay(Object.fromEntries(novos.map((item) => [keyOf(item), { tags: item.tags, pending: true }])))

    try {
      const res = (await aplicarTags.mutateAsync(payload)) as ApplyTagsResult
      if (res.jobId) {
        setJobId(res.jobId)
        toast.toast({ kind: 'info', title: 'Processando em lote', description: `${res.total ?? selectionCount} notas serão atualizadas.` })
      } else {
        setTagOverlay({})
        await load()
        const nome = tags.find((t) => t.id === add[0] || t.id === remove[0])?.name ?? 'Etiqueta'
        const acao = add.length ? 'aplicada' : 'removida'
        toast.toast({
          kind: 'success',
          title: `${nome} ${acao} em ${selectionCount} ${selectionCount === 1 ? 'nota' : 'notas'}.`,
          duration: 8000,
          actions: [{ label: 'Desfazer', onClick: () => void desfazer(payload, add, remove) }],
        })
      }
    } catch (e: unknown) {
      setTagOverlay(anterior)
      toast.toast({
        kind: 'error',
        title: 'Não foi possível aplicar as etiquetas',
        description: e instanceof Error ? e.message : 'Tente novamente.',
        actions: [{ label: 'Tentar novamente', onClick: () => void aplicar(add, remove, override) }],
      })
      throw e
    }
  }

  async function toggleRowTag(item: DocumentItem, tagId: string, checked: boolean) {
    try {
      await aplicar(checked ? [tagId] : [], checked ? [] : [tagId], {
        documentIds: [refOf(item)], filter: undefined, excludeIds: [], total: 1,
      })
    } catch {
      // `aplicar` já exibiu toast de erro com "Tentar novamente".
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

  const isDefaultPeriod = periodPreset === defaultPeriod && issueFrom === isoDateDaysAgo(90) && !issueTo
  const drawerCount = [
    status, serie, numero, origem, valorMin, valorMax, importedFrom, importedTo,
    cfops.length ? '1' : '', finalidade, eventos.length ? '1' : '', nivel, tagFilter.length ? '1' : '',
    tagMode === 'and' && tagFilter.length > 1 ? '1' : '', untagged ? '1' : '',
  ].filter(Boolean).length
  const hasNonDefault = Boolean(q) || drawerCount > 0 || !isDefaultPeriod

  const chips: { label: string; clear: () => void }[] = []
  if (q) chips.push({ label: `Busca: ${q}`, clear: () => setQ('') })
  if (status) chips.push({ label: `Status: ${status === 'autorizada' ? 'Autorizada' : status === 'cancelada' ? 'Cancelada' : status}`, clear: () => setStatus('') })
  if (serie) chips.push({ label: `Série: ${serie}`, clear: () => setSerie('') })
  if (numero) chips.push({ label: `Número: ${numero}`, clear: () => setNumero('') })
  if (origem) chips.push({ label: `Origem: ${origem}`, clear: () => setOrigem('') })
  if (valorMin) chips.push({ label: `Valor a partir de: ${valorMin}`, clear: () => setValorMin('') })
  if (valorMax) chips.push({ label: `Valor até: ${valorMax}`, clear: () => setValorMax('') })
  if (importedFrom || importedTo) {
    chips.push({
      label: `Importadas: ${importedFrom ? fmtDateBR(importedFrom) : '...'} a ${importedTo ? fmtDateBR(importedTo) : '...'}`,
      clear: () => { setImportedFrom(''); setImportedTo('') },
    })
  }
  if (cfops.length) chips.push({ label: `CFOPs: ${cfops.join(', ')}`, clear: () => setCfops([]) })
  if (finalidade) chips.push({ label: `Finalidade: ${finalidade}`, clear: () => setFinalidade('') })
  if (eventos.length) chips.push({ label: `Eventos: ${eventos.join(', ')}`, clear: () => setEventos([]) })
  if (nivel) chips.push({ label: `Nível: ${nivel === 'resumo' ? 'Resumo' : 'Completo'}`, clear: () => setNivel('') })
  if (tagFilter.length) {
    chips.push({
      label: `Etiquetas (${tagMode === 'and' ? 'E' : 'OU'}): ${tagFilter.map((id) => tags.find((t) => t.id === id)?.name ?? id).join(', ')}`,
      clear: () => { setTagFilter([]); setTagMode('or') },
    })
  }
  if (untagged) chips.push({ label: 'Sem etiqueta', clear: () => setUntagged(false) })
  if (!isDefaultPeriod && (issueFrom || issueTo)) {
    const label = issueFrom && issueTo
      ? `Emissão: ${fmtDateBR(issueFrom)} a ${fmtDateBR(issueTo)}`
      : issueFrom ? `Emissão: a partir de ${fmtDateBR(issueFrom)}` : `Emissão: até ${fmtDateBR(issueTo)}`
    chips.push({ label, clear: () => setPeriodPreset(defaultPeriod) })
  }

  function clearAll() {
    setQ(''); setQField('conteudo'); setStatus(''); setSerie(''); setNumero(''); setOrigem('')
    setValorMin(''); setValorMax(''); setImportedFrom(''); setImportedTo(''); setCfops([])
    setFinalidade(''); setEventos([]); setNivel(''); setTagFilter([]); setTagMode('or'); setUntagged(false)
    setPeriodPreset(defaultPeriod); setPage(1)
  }

  function openDrawer() {
    setDStatus(status); setDSerie(serie); setDNumero(numero); setDOrigem(origem)
    setDValorMin(valorMin); setDValorMax(valorMax); setDImportedFrom(importedFrom); setDImportedTo(importedTo)
    setDCfops(cfops); setDFinalidade(finalidade); setDEventos(eventos); setDNivel(nivel); setDTags(tagFilter)
    setDTagMode(tagMode); setDUntagged(untagged)
    setDrawerOpen(true)
  }

  function applyDrawer() {
    setStatus(dStatus); setSerie(dSerie); setNumero(dNumero); setOrigem(dOrigem)
    setValorMin(dValorMin); setValorMax(dValorMax); setImportedFrom(dImportedFrom); setImportedTo(dImportedTo)
    setCfops(dCfops); setFinalidade(dFinalidade); setEventos(dEventos); setNivel(dNivel); setTagFilter(dTags)
    setTagMode(dTagMode); setUntagged(dUntagged)
    setDrawerOpen(false)
  }

  function clearDrawer() {
    setDStatus(''); setDSerie(''); setDNumero(''); setDOrigem(''); setDValorMin(''); setDValorMax('')
    setDImportedFrom(''); setDImportedTo(''); setDCfops([]); setDFinalidade(''); setDEventos([]); setDNivel(''); setDTags([])
    setDTagMode('or'); setDUntagged(false)
  }

  const indexFieldDisabled = (key: DrawerFieldKey) => cfg.indexOnlyFields.includes(key) && source !== 'document_index'
  const visible = (key: string) => visibleCols.includes(key)
  const compactKey = visible('chaveCompacta')

  const colKeys = Object.keys(COLUMN_LABELS)
  const hiddenCols = colKeys.filter((key) => !visibleCols.includes(key))

  function toggleColumn(key: string, show: boolean) {
    setVisibleCols((prev) => {
      if (show) return prev.includes(key) ? prev : [...prev, key]
      return prev.filter((k) => k !== key)
    })
  }

  function moveColumn(from: string, to: string) {
    setVisibleCols((prev) => {
      const fromIdx = prev.indexOf(from)
      const toIdx = prev.indexOf(to)
      if (fromIdx < 0 || toIdx < 0 || fromIdx === toIdx) return prev
      const next = [...prev]
      next.splice(fromIdx, 1)
      next.splice(toIdx, 0, from)
      return next
    })
  }

  function cycleSort(key: 'emissao' | 'valor') {
    const fluxo = SORT_FLOW[key]
    const atual = fluxo.indexOf(sort)
    const proximo = fluxo[(atual + 1) % fluxo.length]
    setSort(proximo || 'issue_desc')
  }

  function iniciarResize(key: string, event: ReactPointerEvent<HTMLSpanElement>) {
    event.preventDefault()
    event.stopPropagation()
    const inicioX = event.clientX
    const larguraInicial = colWidths[key] ?? 160
    const aoMover = (e: PointerEvent) => {
      const largura = Math.max(80, Math.min(640, larguraInicial + (e.clientX - inicioX)))
      setColWidths((prev) => ({ ...prev, [key]: largura }))
    }
    const aoSoltar = () => {
      window.removeEventListener('pointermove', aoMover)
      window.removeEventListener('pointerup', aoSoltar)
    }
    window.addEventListener('pointermove', aoMover)
    window.addEventListener('pointerup', aoSoltar)
  }

  function dragStartColumn(key: string) {
    return (event: ReactDragEvent<HTMLTableCellElement>) => {
      setDragColKey(key)
      event.dataTransfer.effectAllowed = 'move'
      try {
        event.dataTransfer.setData('text/plain', key)
      } catch {
        // alguns navegadores bloqueiam setData fora de dragstart confiável
      }
    }
  }

  function dragOverColumn(event: ReactDragEvent<HTMLTableCellElement>) {
    event.preventDefault()
    event.dataTransfer.dropEffect = 'move'
  }

  function dropOnColumn(key: string) {
    return (event: ReactDragEvent<HTMLTableCellElement>) => {
      event.preventDefault()
      const origem = dragColKey ?? event.dataTransfer.getData('text/plain')
      if (origem) moveColumn(origem, key)
      setDragColKey(null)
    }
  }

  const columns = useMemo<Column<DocumentItem>[]>(() => {
    const cols: Column<DocumentItem>[] = [
      {
        key: 'sel',
        header: '',
        headerRender: () => (
          <input aria-label="Selecionar todas" type="checkbox" checked={allSelected}
            onChange={(e) => {
              const next: Record<string, boolean> = { ...selected }
              for (const it of items) next[keyOf(it)] = e.target.checked
              setSelected(next)
            }} />
        ),
        render: (r) => (
          <input aria-label={`Selecionar ${r.numero || r.chave}`} type="checkbox" checked={!!selected[keyOf(r)]}
            onChange={(e) => setSelected((s) => ({ ...s, [keyOf(r)]: e.target.checked }))} />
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
          onClick={() => cycleSort('emissao')}
          title="Ordenar por emissão">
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
          title="Ordenação por valor requer a consulta indexada"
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
      render: (r) => <StatusBadge status={(r.situacao === 'cancelada' ? 'cancelada' : 'autorizada') as never} />,
    })
    if (visible('etiquetas')) cols.push({
      key: 'etiquetas', header: 'Etiquetas',
      render: (r) => {
        const pendente = Boolean(tagOverlay[keyOf(r)]?.pending)
        const filtrar = (id: string) => setTagFilter((prev) => (prev.includes(id) ? prev : [...prev, id]))
        const visiveis = r.tags?.slice(0, 2) ?? []
        return (
          <div className={`flex flex-wrap items-center gap-1 ${pendente ? 'animate-pulse opacity-70' : ''}`}
            aria-busy={pendente}>
            {visiveis.map((t) => <TagChip key={t.id} tag={t} pending={pendente} onClick={filtrar} />)}
            {(r.tags?.length ?? 0) > 2 && (
              <DropdownMenu.Root>
                <DropdownMenu.Trigger asChild>
                  <button type="button" aria-label={`Ver mais ${r.tags.length - 2} etiquetas`}
                    className="focus-ring rounded-full border px-1.5 text-[10px] text-[var(--ink-muted)]">
                    +{r.tags.length - 2}
                  </button>
                </DropdownMenu.Trigger>
                <DropdownMenu.Portal>
                  <DropdownMenu.Content sideOffset={4} className="surface-raised z-40 flex max-w-[280px] flex-wrap gap-1 rounded-sm p-2 shadow">
                    {r.tags.map((t) => <TagChip key={t.id} tag={t} onClick={filtrar} />)}
                  </DropdownMenu.Content>
                </DropdownMenu.Portal>
              </DropdownMenu.Root>
            )}
            {!r.tags?.length && <span className="text-[var(--ink-muted)]">-</span>}
          </div>
        )
      },
    })
    if (visible('emitente')) cols.push({
      key: 'emitente', header: 'CNPJ/CPF emitente',
      render: (r) => (
        <div className="min-w-[170px] whitespace-nowrap">
          <div className="text-xs">{formatCnpjCpf(r.emitenteCnpj)}</div>
          {r.emitenteNome && <div className="truncate text-[10px] text-[var(--ink-muted)]">{r.emitenteNome}</div>}
        </div>
      ),
    })
    if (visible('destinatario')) cols.push({
      key: 'destinatario', header: 'CNPJ/CPF destinatário',
      render: (r) => (
        <div className="min-w-[170px] whitespace-nowrap">
          <div className="text-xs">{formatCnpjCpf(r.destinatarioCnpj)}</div>
          {r.destinatarioNome && <div className="truncate text-[10px] text-[var(--ink-muted)]">{r.destinatarioNome}</div>}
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
      render: (r) => (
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
                <DropdownMenu.CheckboxItem key={t.id} checked={(r.tags ?? []).some((x) => x.id === t.id)}
                  onCheckedChange={(checked) => void toggleRowTag(r, t.id, checked === true)}
                  className="flex cursor-pointer items-center gap-2 rounded-sm px-2 py-1.5 text-sm outline-none data-[highlighted]:bg-hover">
                  <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: t.color || '#64748b' }} />
                  {t.name}
                </DropdownMenu.CheckboxItem>
              ))}
            </DropdownMenu.Content>
          </DropdownMenu.Portal>
        </DropdownMenu.Root>
      ),
    })
    const fixasIniciais = cols.filter((col) => col.key === 'sel' || col.key === 'ver')
    const acaoFinal = cols.filter((col) => col.key === 'tagAction')
    const usuario = cols
      .filter((col) => col.key in COLUMN_LABELS)
      .sort((a, b) => visibleCols.indexOf(a.key) - visibleCols.indexOf(b.key))
    return [...fixasIniciais, ...usuario, ...acaoFinal].map((col) => {
      if (!(col.key in COLUMN_LABELS)) return col
      const label = COLUMN_LABELS[col.key]
      return {
        ...col,
        size: colWidths[col.key],
        draggable: true,
        onDragStart: dragStartColumn(col.key),
        onDragOver: dragOverColumn,
        onDrop: dropOnColumn(col.key),
        onDragEnd: () => setDragColKey(null),
        headerClassName: `relative ${col.headerClassName ?? ''}`.trim(),
        headerRender: () => (
          <div className="flex items-center gap-1 pr-2">
            {col.headerRender ? col.headerRender() : col.header}
            <span
              role="separator"
              aria-orientation="vertical"
              aria-label={`Redimensionar coluna ${label}`}
              title="Arraste para redimensionar"
              onPointerDown={(e) => iniciarResize(col.key, e)}
              className="absolute right-0 top-0 h-full w-1.5 cursor-col-resize select-none hover:bg-accent/40"
            />
          </div>
        ),
      }
    })
  }, [allSelected, items, selected, visibleCols, colWidths, sort, compactKey, tags, copy, tagOverlay, source, dragColKey])

  const totalPages = Math.max(1, Math.ceil(total / pageSize))
  const periodLabel = periodPreset === '30' ? 'Últimos 30 dias'
    : periodPreset === '60' ? 'Últimos 60 dias'
      : periodPreset === '90' ? 'Últimos 90 dias'
        : periodPreset === 'all' ? 'Tudo' : 'Personalizado'

  function renderDrawerField(key: DrawerFieldKey) {
    const disabled = indexFieldDisabled(key)
    const note = disabled ? 'Disponível quando a consulta indexada for ativada.' : ''
    switch (key) {
      case 'status':
        return (
          <div key={key}>
            <label className="mb-1 block text-xs text-[var(--ink-muted)]">Status</label>
            <select aria-label="Status" className={`${selectCls} w-full`} value={dStatus} onChange={(e) => setDStatus(e.target.value)}>
              <option value="">Selecione</option>
              <option value="autorizada">Autorizada</option>
              <option value="cancelada">Cancelada</option>
            </select>
          </div>
        )
      case 'serie':
        return (
          <div key={key}>
            <label className="mb-1 block text-xs text-[var(--ink-muted)]">Série</label>
            <input aria-label="Série" className={`${selectCls} w-full`} value={dSerie} onChange={(e) => setDSerie(e.target.value)} placeholder="Série" />
          </div>
        )
      case 'numero':
        return (
          <div key={key}>
            <label className="mb-1 block text-xs text-[var(--ink-muted)]">Número</label>
            <input aria-label="Número" disabled={disabled} title={note} className={`${selectCls} w-full disabled:opacity-50`}
              value={dNumero} onChange={(e) => setDNumero(e.target.value)} placeholder="Número" />
          </div>
        )
      case 'origem':
        return (
          <div key={key}>
            <label className="mb-1 block text-xs text-[var(--ink-muted)]">Origem</label>
            <select aria-label="Origem" className={`${selectCls} w-full`} value={dOrigem} onChange={(e) => setDOrigem(e.target.value)}>
              <option value="">Selecione</option>
              {cfg.originOptions.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select>
          </div>
        )
      case 'valor':
        return (
          <div key={key} className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs text-[var(--ink-muted)]">Valor a partir de (R$)</label>
              <input aria-label="Valor a partir de" type="number" className={`${selectCls} w-full`} value={dValorMin} onChange={(e) => setDValorMin(e.target.value)} />
            </div>
            <div>
              <label className="mb-1 block text-xs text-[var(--ink-muted)]">Valor até (R$)</label>
              <input aria-label="Valor até" type="number" className={`${selectCls} w-full`} value={dValorMax} onChange={(e) => setDValorMax(e.target.value)} />
            </div>
          </div>
        )
      case 'imported':
        return (
          <div key={key} className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs text-[var(--ink-muted)]">Importadas a partir de</label>
              <input aria-label="Importadas a partir de" type="date" disabled={disabled} title={note}
                className={`${selectCls} w-full disabled:opacity-50`} value={dImportedFrom} onChange={(e) => setDImportedFrom(e.target.value)} />
            </div>
            <div>
              <label className="mb-1 block text-xs text-[var(--ink-muted)]">Importadas até</label>
              <input aria-label="Importadas até" type="date" disabled={disabled} title={note}
                className={`${selectCls} w-full disabled:opacity-50`} value={dImportedTo} onChange={(e) => setDImportedTo(e.target.value)} />
            </div>
          </div>
        )
      case 'tags':
        return (
          <TagFilter
            key={key}
            tags={tags}
            value={{ tagIds: dTags, tagMode: dTagMode, untagged: dUntagged }}
            onChange={(valor: TagFilterValue) => {
              setDTags(valor.tagIds)
              setDTagMode(valor.tagMode)
              setDUntagged(valor.untagged)
            }}
          />
        )
      case 'cfops':
        return (
          <div key={key} className="col-span-2">
            <label className="mb-1 block text-xs text-[var(--ink-muted)]">CFOPs</label>
            <select aria-label="CFOPs" multiple disabled={disabled} title={note}
              className={`${selectCls} h-24 w-full disabled:opacity-50`} value={dCfops}
              onChange={(e) => setDCfops(Array.from(e.target.selectedOptions).map((o) => o.value))}>
              {['5102', '5101', '1102', '1101', '5405', '1556'].map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </div>
        )
      case 'finalidade':
        return (
          <div key={key}>
            <label className="mb-1 block text-xs text-[var(--ink-muted)]">Finalidade da NF-e</label>
            <select aria-label="Finalidade" disabled={disabled} title={note}
              className={`${selectCls} w-full disabled:opacity-50`} value={dFinalidade} onChange={(e) => setDFinalidade(e.target.value)}>
              <option value="">Selecione</option>
              <option value="normal">Normal</option>
              <option value="complementar">Complementar</option>
              <option value="ajuste">Ajuste</option>
              <option value="devolucao">Devolução</option>
            </select>
          </div>
        )
      case 'eventos':
        return (
          <div key={key}>
            <label className="mb-1 block text-xs text-[var(--ink-muted)]">Eventos da Nota</label>
            <select aria-label="Eventos da Nota" multiple disabled={disabled} title={note}
              className={`${selectCls} h-24 w-full disabled:opacity-50`} value={dEventos}
              onChange={(e) => setDEventos(Array.from(e.target.selectedOptions).map((o) => o.value))}>
              <option value="cce">CCe</option>
              <option value="cancelamento">Cancelamento</option>
              <option value="manifesto">Manifestação</option>
            </select>
          </div>
        )
      case 'nivel':
        return (
          <div key={key}>
            <label className="mb-1 block text-xs text-[var(--ink-muted)]">Completas/Resumo</label>
            <select aria-label="Completas/Resumo" disabled={disabled} title={note}
              className={`${selectCls} w-full disabled:opacity-50`} value={dNivel} onChange={(e) => setDNivel(e.target.value)}>
              <option value="">Selecione</option>
              <option value="completo">Completa</option>
              <option value="resumo">Resumo</option>
            </select>
          </div>
        )
    }
  }

  return (
    <Dialog.Root open={drawerOpen} onOpenChange={setDrawerOpen}>
      <div className="space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold">{title}</h1>
            <p className="mt-1 text-xs text-[var(--ink-muted)]">Última consulta completa: {fmtDateTime(lastSync)}</p>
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
            <Dialog.Trigger asChild>
              <Button variant="secondary" aria-label="Abrir filtros avançados" className="h-10 shrink-0">
                <SlidersHorizontal className="mr-2 h-4 w-4" />Filtros{drawerCount > 0 ? ` · ${drawerCount}` : ''}
              </Button>
            </Dialog.Trigger>
          </div>

          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t pt-3 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[var(--ink-muted)]">Período de emissão:</span>
              <select aria-label="Período de emissão" className={`${selectCls} w-auto`}
                value={periodPreset} onChange={(e) => setPeriodPreset(e.target.value)}>
                <option value="30">Últimos 30 dias</option>
                <option value="60">Últimos 60 dias</option>
                <option value="90">Últimos 90 dias</option>
                <option value="all">Tudo</option>
                <option value="custom">Personalizado</option>
              </select>
              {periodPreset === 'custom' && (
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
            <button type="button" className="inline-flex items-center gap-2 focus-ring"
              onClick={() => {
                const next: Record<string, boolean> = { ...selected }
                const value = !allSelected
                for (const it of items) next[keyOf(it)] = value
                setSelected(next)
              }}>
              <input aria-label="Selecionar todas" type="checkbox" checked={allSelected} readOnly />
              <span>{allFiltered ? `${total} selecionadas` : `Selecionar todas ${selectedItems.length}/${total}`}</span>
            </button>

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
                      onClick={() => setVisibleCols(cfg.defaultColumns)}>
                      Restaurar padrões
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
              docs={allFiltered ? items : selectedItems}
              selectionCount={selectionCount}
              canManage={canManage}
              applying={aplicarTags.isPending}
              error={aplicarTags.isError ? (aplicarTags.error as Error).message : null}
              job={job}
              payloadBase={payloadBase}
              onApply={(add, remove) => aplicar(add, remove)}
              onManage={() => setTagManagerOpen(true)}
              onCreate={abrirNovaEtiqueta}
              onClearSelection={() => { setSelected({}); setAllFiltered(false) }}
            />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <DropdownMenu.Root>
              <DropdownMenu.Trigger asChild>
                <Button variant="secondary">Baixar e compartilhar <ChevronDown className="ml-1 h-4 w-4" /></Button>
              </DropdownMenu.Trigger>
              <DropdownMenu.Portal>
                <DropdownMenu.Content align="end" sideOffset={6} className="surface-raised z-40 w-60 p-2 shadow">
                  <DropdownMenu.Item disabled={!canExport} onSelect={() => void downloadSelectedXml()}
                    className="cursor-pointer rounded-sm px-2 py-1.5 text-sm outline-none data-[highlighted]:bg-hover">
                    <Download className="mr-2 inline h-4 w-4" />XML (ZIP)
                  </DropdownMenu.Item>
                  <DropdownMenu.Item disabled={!canExport} onSelect={() => void exportXlsx()}
                    className="cursor-pointer rounded-sm px-2 py-1.5 text-sm outline-none data-[highlighted]:bg-hover">
                    <FileText className="mr-2 inline h-4 w-4" />Excel
                  </DropdownMenu.Item>
                  <DropdownMenu.Item
                    disabled={!canExport || selectedItems.length === 0 || !selectedItems.every((i) => ['nfce', 'nfe_recebida', 'nfe_emitida'].includes(i.documentType) && i.xmlDisponivel && i.documentoNivel !== 'resumo')}
                    title="DANFE disponível para notas com XML autorizado (máx. 50 por lote)"
                    onSelect={() => {
                      const itens = selectedItems.filter((i) => ['nfce', 'nfe_recebida', 'nfe_emitida'].includes(i.documentType))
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

        <BulkSelectionBanner
          pageCount={items.length}
          total={total}
          active={allFiltered}
          onSelectAll={() => setAllFiltered(true)}
          onClear={() => { setAllFiltered(false); setSelected({}) }}
          job={job}
        />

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
            <Table<DocumentItem> columns={columns} data={items} rowKey={keyOf} isLoading={loading}
              empty={
                <div className="p-8 text-center text-sm text-[var(--ink-muted)]">
                  <p>Nenhum documento no período.</p>
                  {consultaHref && (
                    <Link to={consultaHref} className="mt-2 inline-block underline">Usar Consulta completa para buscar na SEFAZ</Link>
                  )}
                </div>
              } />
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

      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/30" />
        <Dialog.Content className="fixed right-0 top-0 z-50 h-full w-full max-w-md overflow-y-auto border-l bg-[var(--surface,#fff)] p-5 shadow-xl focus:outline-none">
          <div className="mb-4 flex items-center justify-between">
            <Dialog.Title className="text-lg font-semibold">Filtros avançados</Dialog.Title>
            <Dialog.Close asChild>
              <Button variant="ghost" size="icon" aria-label="Fechar filtros"><X className="h-4 w-4" /></Button>
            </Dialog.Close>
          </div>
          {cfg.drawerFields.some(indexFieldDisabled) && (
            <p className="mb-4 rounded-sm border border-line bg-subtle p-2 text-xs text-[var(--ink-muted)]">
              Campos acinzentados ficam disponíveis quando a consulta indexada for ativada.
            </p>
          )}
          <div className="grid grid-cols-2 gap-4">
            {cfg.drawerFields.map(renderDrawerField)}
          </div>
          <div className="mt-6 flex justify-between gap-2 border-t pt-4">
            <Button variant="ghost" onClick={clearDrawer}>Limpar filtros</Button>
            <Button onClick={applyDrawer}>Aplicar</Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>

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
              <div className="mt-1 flex flex-wrap gap-1">
                {detailItem.tags?.length
                  ? detailItem.tags.map((t) => (
                    <span key={t.id} className="rounded-full px-2 py-0.5 text-[10px] text-white" style={{ background: t.color || '#64748b' }}>{t.name}</span>
                  ))
                  : <span className="text-[var(--ink-muted)]">-</span>}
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
                disabled={!detailItem.xmlDisponivel || !['nfce', 'nfe_recebida', 'nfe_emitida'].includes(detailItem.documentType) || detailItem.documentoNivel === 'resumo'}
                title={detailItem.documentoNivel === 'resumo'
                  ? 'DANFE indisponível: nota em resumo, sem XML completo'
                  : !detailItem.xmlDisponivel
                    ? 'DANFE indisponível: XML não armazenado (retenção de 100 dias)'
                    : 'Abrir DANFE (requer XML autorizado)'}
                onClick={() => abrirDanfe(detailItem)}>
                <FileText className="mr-2 h-4 w-4" />Visualizar DANFE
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
    </Dialog.Root>
  )
}
