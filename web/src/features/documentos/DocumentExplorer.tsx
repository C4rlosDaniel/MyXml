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
  Settings,
  SlidersHorizontal,
  Tag as TagIcon,
  X,
} from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Button, Card, Input, Modal, StatusBadge, Table, useToast, type Column } from '@/design-system'
import { useAuth } from '@/features/auth/AuthProvider'
import { useCompany } from '@/features/empresas/CompanyProvider'
import { documentsService, type DocumentItem, type DocumentsFilters, type DocumentsResponse } from '@/services/documents.service'
import { nfeEmitidasService } from '@/services/nfeEmitidas.service'
import { nfeService, type NfeThrottleState } from '@/services/nfe.service'
import { syncService, type SyncScheduleGroup, type SyncCertificate } from '@/services/sync.service'
import { tagsService, type DocumentType, type Tag } from '@/services/tags.service'
import {
  COLUMN_LABELS,
  TAG_PALETTE,
  documentConfig,
  type DrawerFieldKey,
  type FieldKey,
} from './documentConfig'

export interface DocumentTab {
  key: string
  label: string
  types: DocumentType[]
  href?: string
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
  'nivel', 'tag_ids', 'tag', 'page', 'page_size', 'sort',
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

export function DocumentExplorer({ title, types, tabs, activeTab, onTabChange, consultaHref }: Props) {
  const { selectedCompanyId } = useCompany()
  const { profile } = useAuth()
  const toast = useToast()
  const [sp, setSp] = useSearchParams()
  const cfg = documentConfig[types[0] ?? 'nfce']
  const defaultPeriod = '90'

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
  const [page, setPage] = useState(Number(sp.get('page') ?? '1') || 1)
  const [pageSize, setPageSize] = useState(Number(sp.get('page_size') ?? '15') || 15)
  const [sort, setSort] = useState<'issue_desc' | 'issue_asc'>(sp.get('sort') === 'issue_asc' ? 'issue_asc' : 'issue_desc')

  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [items, setItems] = useState<DocumentItem[]>([])
  const [total, setTotal] = useState(0)
  const [valorTotal, setValorTotal] = useState<number | null>(null)
  const [source, setSource] = useState('legacy')
  const [lastSync, setLastSync] = useState<string | null>(null)
  const [throttle, setThrottle] = useState<NfeThrottleState | null>(null)
  const [agendarOpen, setAgendarOpen] = useState(false)
  const [agendarMode, setAgendarMode] = useState<'completa' | 'resumo'>('completa')
  const [agendarLoading, setAgendarLoading] = useState(false)
  const [agendarGroup, setAgendarGroup] = useState<SyncScheduleGroup | null>(null)
  const [agendarCertificados, setAgendarCertificados] = useState<SyncCertificate[]>([])
  const [agendarCertificateFingerprint, setAgendarCertificateFingerprint] = useState<string | null>(null)
  const [manifestacaoEnabled, setManifestacaoEnabled] = useState(false)
  const [selected, setSelected] = useState<Record<string, boolean>>({})
  const [detailItem, setDetailItem] = useState<DocumentItem | null>(null)
  const [danfePreview, setDanfePreview] = useState<{ url: string; noteId: string } | null>(null)

  useEffect(() => () => {
    if (danfePreview) URL.revokeObjectURL(danfePreview.url)
  }, [danfePreview])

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
    syncService.config().then((c) => setManifestacaoEnabled(c.manifestacaoEnabled)).catch(() => setManifestacaoEnabled(false))
  }, [])

  const tipoAgendamento = (activeTab && tabs?.find((t) => t.key === activeTab)?.types[0]) || types[0]
  const resumoDisponivel = tipoAgendamento === 'nfe_recebida'

  async function abrirAgendamento() {
    if (!selectedCompanyId || !tipoAgendamento) return
    setAgendarLoading(true)
    try {
      const grupo = await syncService.getGroup(selectedCompanyId, tipoAgendamento)
      setAgendarGroup(grupo)
      const modoAtual = grupo.schedule?.enabled ? grupo.schedule.mode : 'completa'
      setAgendarMode(resumoDisponivel ? modoAtual : 'completa')
      // Carrega certificados disponíveis para o perfil escolher qual autorizar.
      const certs = await syncService.listCertificates()
      setAgendarCertificados(certs)
      // Preseleciona o certificado da empresa atual, se houver.
      const atual = certs.find((c) => c.companyId === selectedCompanyId)
      setAgendarCertificateFingerprint(atual?.fingerprintSha256 ?? null)
      setAgendarOpen(true)
    } catch (e: any) {
      toast.error('Falha ao abrir agendamento', e?.message || String(e))
    } finally {
      setAgendarLoading(false)
    }
  }

    async function salvarAgendamento() {
    if (!selectedCompanyId || !tipoAgendamento) return
    // MANIFESTACAO_ENABLED desligada (padrão): sem diálogo de Ciência e nenhuma transmissão.
    setAgendarLoading(true)
    try {
      const res: any = await syncService.upsertBulk(selectedCompanyId, tipoAgendamento, agendarMode, agendarCertificateFingerprint)
      const n = Number(res?.companies_count ?? agendarGroup?.companiesCount ?? 0)
      const enq = Number(res?.enqueued_count ?? 0)
      toast.success(
        enq > 0
          ? `Agendado para ${n} empresas. Busca imediata enfileirada (mes atual quando aplicavel).`
          : `Agendado para ${n} empresas do certificado`,
      )
      setAgendarOpen(false)
    } catch (e: any) {
      toast.error('Falha ao agendar', e?.message || String(e))
    } finally {
      setAgendarLoading(false)
    }
  }

  async function cancelarAgendamento() {
    if (!selectedCompanyId || !tipoAgendamento) return
    setAgendarLoading(true)
    try {
      await syncService.cancelBulk(selectedCompanyId, tipoAgendamento)
      toast.success('Agendamento cancelado')
      setAgendarOpen(false)
    } catch (e: any) {
      toast.error('Falha ao cancelar', e?.message || String(e))
    } finally {
      setAgendarLoading(false)
    }
  }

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

  const [tags, setTags] = useState<Tag[]>([])
  const [tagMenuOpen, setTagMenuOpen] = useState(false)
  const [bulkTagId, setBulkTagId] = useState('')
  const [tagManagerOpen, setTagManagerOpen] = useState(false)
  const [newTagName, setNewTagName] = useState('')
  const [newTagColor, setNewTagColor] = useState(TAG_PALETTE[5])
  const [edits, setEdits] = useState<Record<string, { name: string; color: string }>>({})

  const colKey = `myxml-cols-v2-${profile?.id ?? 'anon'}-${types.join('-')}`
  const [visibleCols, setVisibleCols] = useState<string[]>(() => {
    try {
      const raw = JSON.parse(localStorage.getItem(colKey) || 'null')
      return Array.isArray(raw) && raw.length ? raw : cfg.defaultColumns
    } catch {
      return cfg.defaultColumns
    }
  })

  useEffect(() => {
    setPage(1)
  }, [selectedCompanyId, q, qField, status, issueFrom, issueTo, serie, numero, origem, valorMin, valorMax,
    importedFrom, importedTo, cfops.join(','), finalidade, eventos.join(','), nivel, tagFilter.join(','),
    pageSize, sort, types.join(',')])

  useEffect(() => {
    setSelected({})
  }, [selectedCompanyId, page, types.join(',')])

  useEffect(() => {
    localStorage.setItem(colKey, JSON.stringify(visibleCols))
  }, [colKey, visibleCols])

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
      if (page > 1) next.set('page', String(page))
      if (pageSize !== 15) next.set('page_size', String(pageSize))
      if (sort !== 'issue_desc') next.set('sort', sort)
      return next
    })
  }, [q, qField, status, issueFrom, issueTo, periodPreset, serie, numero, origem, valorMin, valorMax,
    importedFrom, importedTo, cfops, finalidade, eventos, nivel, tagFilter, page, pageSize, sort, setSp])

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

  useEffect(() => {
    if (!selectedCompanyId) {
      setTags([])
      return
    }
    tagsService.list(selectedCompanyId).then(setTags).catch(() => setTags([]))
  }, [selectedCompanyId])

  useEffect(() => {
    if (bulkTagId && !tags.some((t) => t.id === bulkTagId)) setBulkTagId('')
  }, [bulkTagId, tags])

  const load = async () => {
    if (!selectedCompanyId) return
    setLoading(true)
    setError(null)
    const filters: DocumentsFilters = {
      companyId: selectedCompanyId,
      types,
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
    page, pageSize, sort, types.join(',')])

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

  async function previewDanfe(noteId: string) {
    try {
      const { url } = await nfeEmitidasService.getDanfeBlobUrl(noteId)
      setDanfePreview({ url, noteId })
    } catch (e: unknown) {
      toast.error('Falha ao abrir DANFE', e instanceof Error ? e.message : 'Tente novamente.')
    }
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

  async function bulkTag(action: 'apply' | 'remove') {
    if (!selectedCompanyId || !bulkTagId || !canExport) return
    try {
      await tagsService.bulk(selectedCompanyId, selectedItems.map((i) => ({ document_type: i.documentType, document_key: i.chave })), [bulkTagId], action)
      toast.success(action === 'apply' ? 'Etiqueta aplicada' : 'Etiqueta removida')
      await load()
    } catch (e: unknown) {
      toast.error('Falha nas etiquetas', e instanceof Error ? e.message : 'Tente novamente.')
    }
  }

  async function toggleRowTag(item: DocumentItem, tagId: string, checked: boolean) {
    if (!selectedCompanyId) return
    try {
      if (checked) await tagsService.apply(selectedCompanyId, item.documentType, item.chave, [tagId])
      else await tagsService.unapply(selectedCompanyId, item.documentType, item.chave, [tagId])
      await load()
    } catch (e: unknown) {
      toast.error('Falha ao atualizar etiqueta', e instanceof Error ? e.message : 'Tente novamente.')
    }
  }

  function duplicateName(name: string, exceptId?: string) {
    const norm = name.trim().toLowerCase()
    return tags.some((t) => t.id !== exceptId && t.name.trim().toLowerCase() === norm)
  }

  async function createTag() {
    if (!selectedCompanyId || !newTagName.trim()) return
    if (duplicateName(newTagName)) {
      toast.error('Já existe uma etiqueta com esse nome.')
      return
    }
    try {
      const created = await tagsService.create(selectedCompanyId, newTagName.trim(), newTagColor)
      setTags((prev) => [...prev, created].sort((a, b) => a.name.localeCompare(b.name)))
      setNewTagName('')
      toast.success('Etiqueta criada')
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : ''
      toast.error(/já existe|duplic/i.test(msg) ? 'Já existe uma etiqueta com esse nome.' : 'Erro ao criar etiqueta', msg)
    }
  }

  async function saveTag(tagId: string) {
    const edit = edits[tagId]
    if (!edit || !edit.name.trim()) return
    if (duplicateName(edit.name, tagId)) {
      toast.error('Já existe uma etiqueta com esse nome.')
      return
    }
    try {
      const updated = await tagsService.update(tagId, { name: edit.name.trim(), color: edit.color })
      setTags((prev) => prev.map((t) => (t.id === tagId ? updated : t)).sort((a, b) => a.name.localeCompare(b.name)))
      toast.success('Etiqueta atualizada')
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : ''
      toast.error(/já existe|duplic/i.test(msg) ? 'Já existe uma etiqueta com esse nome.' : 'Erro ao atualizar etiqueta', msg)
    }
  }

  async function removeTag(tagId: string) {
    try {
      await tagsService.remove(tagId)
      setTags((prev) => prev.filter((t) => t.id !== tagId))
      setTagFilter((prev) => prev.filter((id) => id !== tagId))
      toast.success('Etiqueta excluída')
    } catch (e: unknown) {
      toast.error('Erro ao excluir etiqueta', e instanceof Error ? e.message : '')
    }
  }

  function openTagManager() {
    const next: Record<string, { name: string; color: string }> = {}
    for (const t of tags) next[t.id] = { name: t.name, color: t.color ?? '#64748b' }
    setEdits(next)
    setTagManagerOpen(true)
  }

  const isDefaultPeriod = periodPreset === defaultPeriod && issueFrom === isoDateDaysAgo(90) && !issueTo
  const drawerCount = [
    status, serie, numero, origem, valorMin, valorMax, importedFrom, importedTo,
    cfops.length ? '1' : '', finalidade, eventos.length ? '1' : '', nivel, tagFilter.length ? '1' : '',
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
      label: `Etiqueta: ${tagFilter.map((id) => tags.find((t) => t.id === id)?.name ?? id).join(', ')}`,
      clear: () => setTagFilter([]),
    })
  }
  if (!isDefaultPeriod && (issueFrom || issueTo)) {
    const label = issueFrom && issueTo
      ? `Emissão: ${fmtDateBR(issueFrom)} a ${fmtDateBR(issueTo)}`
      : issueFrom ? `Emissão: a partir de ${fmtDateBR(issueFrom)}` : `Emissão: até ${fmtDateBR(issueTo)}`
    chips.push({ label, clear: () => setPeriodPreset(defaultPeriod) })
  }

  function clearAll() {
    setQ(''); setQField('conteudo'); setStatus(''); setSerie(''); setNumero(''); setOrigem('')
    setValorMin(''); setValorMax(''); setImportedFrom(''); setImportedTo(''); setCfops([])
    setFinalidade(''); setEventos([]); setNivel(''); setTagFilter([]); setPeriodPreset(defaultPeriod); setPage(1)
  }

  function openDrawer() {
    setDStatus(status); setDSerie(serie); setDNumero(numero); setDOrigem(origem)
    setDValorMin(valorMin); setDValorMax(valorMax); setDImportedFrom(importedFrom); setDImportedTo(importedTo)
    setDCfops(cfops); setDFinalidade(finalidade); setDEventos(eventos); setDNivel(nivel); setDTags(tagFilter)
    setDrawerOpen(true)
  }

  function applyDrawer() {
    setStatus(dStatus); setSerie(dSerie); setNumero(dNumero); setOrigem(dOrigem)
    setValorMin(dValorMin); setValorMax(dValorMax); setImportedFrom(dImportedFrom); setImportedTo(dImportedTo)
    setCfops(dCfops); setFinalidade(dFinalidade); setEventos(dEventos); setNivel(dNivel); setTagFilter(dTags)
    setDrawerOpen(false)
  }

  function clearDrawer() {
    setDStatus(''); setDSerie(''); setDNumero(''); setDOrigem(''); setDValorMin(''); setDValorMax('')
    setDImportedFrom(''); setDImportedTo(''); setDCfops([]); setDFinalidade(''); setDEventos([]); setDNivel(''); setDTags([])
  }

  const indexFieldDisabled = (key: DrawerFieldKey) => cfg.indexOnlyFields.includes(key) && source !== 'document_index'
  const visible = (key: string) => visibleCols.includes(key)
  const compactKey = visible('chaveCompacta')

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
          onClick={() => setSort((s) => (s === 'issue_desc' ? 'issue_asc' : 'issue_desc'))}>
          Emissão {sort === 'issue_desc' ? '↓' : sort === 'issue_asc' ? '↑' : ''}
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
        <button type="button" className="font-semibold focus-ring opacity-50" disabled
          title="Ordenação por valor requer a consulta indexada">
          Valor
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
      render: (r) => r.tags?.length ? (
        <div className="flex flex-wrap gap-1">
          {r.tags.slice(0, 3).map((t) => (
            <span key={t.id} className="whitespace-nowrap rounded-full px-2 py-0.5 text-[10px] text-white"
              style={{ background: t.color || '#64748b' }}>{t.name}</span>
          ))}
          {r.tags.length > 3 && <span className="text-[10px] text-[var(--ink-muted)]">+{r.tags.length - 3}</span>}
        </div>
      ) : <span className="text-[var(--ink-muted)]">-</span>,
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
    return cols
  }, [allSelected, items, selected, visibleCols, sort, compactKey, tags, copy])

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
          <div key={key}>
            <label className="mb-1 block text-xs text-[var(--ink-muted)]">Etiquetadas com</label>
            <div className="max-h-40 space-y-1 overflow-auto rounded border p-2">
              {tags.length === 0 && <p className="text-xs text-[var(--ink-muted)]">Nenhuma etiqueta.</p>}
              {tags.map((t) => (
                <label key={t.id} className="flex items-center gap-2 text-sm">
                  <input type="checkbox" checked={dTags.includes(t.id)}
                    onChange={(e) => setDTags((v) => (e.target.checked ? [...v, t.id] : v.filter((x) => x !== t.id)))} />
                  <span className="inline-block h-2 w-2 rounded-full" style={{ background: t.color || '#64748b' }} />
                  {t.name}
                </label>
              ))}
            </div>
          </div>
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
            <Button
              variant="secondary"
              aria-label="Agendamento"
              title="Agendamento de Consultas Diárias"
              onClick={abrirAgendamento}
              disabled={!selectedCompanyId || agendarLoading}
            >
              <Settings className="h-4 w-4" />
            </Button>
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
              <span>Selecionar todas {selectedItems.length}/{total}</span>
            </button>

            <DropdownMenu.Root>
              <DropdownMenu.Trigger asChild>
                <Button variant="secondary">Colunas <ChevronDown className="ml-1 h-4 w-4" /></Button>
              </DropdownMenu.Trigger>
              <DropdownMenu.Portal>
                <DropdownMenu.Content align="start" sideOffset={6} className="surface-raised z-40 w-64 p-2 shadow">
                  {Object.entries(COLUMN_LABELS).map(([key, label]) => (
                    <DropdownMenu.CheckboxItem key={key} checked={visibleCols.includes(key)}
                      onCheckedChange={(checked) =>
                        setVisibleCols((v) => (checked === true ? [...v, key] : v.filter((x) => x !== key)))}
                      className="flex cursor-pointer items-center gap-2 rounded-sm px-2 py-1.5 text-sm outline-none data-[highlighted]:bg-hover">
                      {label}
                    </DropdownMenu.CheckboxItem>
                  ))}
                </DropdownMenu.Content>
              </DropdownMenu.Portal>
            </DropdownMenu.Root>

            <DropdownMenu.Root open={tagMenuOpen} onOpenChange={setTagMenuOpen}>
              <DropdownMenu.Trigger asChild>
                <Button variant="secondary" disabled={!canExport} title={canExport ? 'Etiquetas' : 'Selecione ao menos 1 documento'}>
                  Etiquetas <ChevronDown className="ml-1 h-4 w-4" />
                </Button>
              </DropdownMenu.Trigger>
              <DropdownMenu.Portal>
                <DropdownMenu.Content align="start" sideOffset={6} className="surface-raised z-40 w-64 p-2 shadow">
                  {tags.length === 0 ? (
                    <DropdownMenu.Item disabled className="px-2 py-1.5 text-sm text-[var(--ink-muted)]">
                      Nenhuma etiqueta criada
                    </DropdownMenu.Item>
                  ) : (
                    <>
                      <DropdownMenu.Label className="px-2 py-1 text-xs text-[var(--ink-muted)]">Escolha a etiqueta</DropdownMenu.Label>
                      <DropdownMenu.RadioGroup value={bulkTagId} onValueChange={setBulkTagId}>
                        {tags.map((t) => (
                          <DropdownMenu.RadioItem key={t.id} value={t.id}
                            onSelect={(event) => event.preventDefault()}
                            className="flex cursor-pointer items-center gap-2 rounded-sm px-2 py-1.5 text-sm outline-none data-[highlighted]:bg-hover">
                            <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: t.color || '#64748b' }} />
                            {t.name}
                          </DropdownMenu.RadioItem>
                        ))}
                      </DropdownMenu.RadioGroup>
                    </>
                  )}
                  {tags.length > 0 && bulkTagId && (
                    <>
                      <DropdownMenu.Separator className="my-1 h-px bg-line" />
                      <DropdownMenu.Item onSelect={() => void bulkTag('apply')}
                        className="cursor-pointer rounded-sm px-2 py-1.5 text-sm outline-none data-[highlighted]:bg-hover">Aplicar etiqueta</DropdownMenu.Item>
                      <DropdownMenu.Item onSelect={() => void bulkTag('remove')}
                        className="cursor-pointer rounded-sm px-2 py-1.5 text-sm outline-none data-[highlighted]:bg-hover">Remover etiqueta</DropdownMenu.Item>
                    </>
                  )}
                  <DropdownMenu.Separator className="my-1 h-px bg-line" />
                  <DropdownMenu.Item onSelect={openTagManager}
                    className="cursor-pointer rounded-sm px-2 py-1.5 text-sm outline-none data-[highlighted]:bg-hover">Gerenciar etiquetas</DropdownMenu.Item>
                </DropdownMenu.Content>
              </DropdownMenu.Portal>
            </DropdownMenu.Root>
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
                    disabled={!canExport || !selectedItems.every((i) => i.documentType === 'nfe_emitida')}
                    title={selectedItems.every((i) => i.documentType === 'nfe_emitida') ? 'Abrir DANFE da primeira selecionada' : 'DANFE disponível apenas para NF-e emitida'}
                    onSelect={() => {
                      const first = selectedItems.find((i) => i.documentType === 'nfe_emitida')
                      if (!first) return
                      void previewDanfe(first.id)
                    }}
                    className="cursor-pointer rounded-sm px-2 py-1.5 text-sm outline-none data-[highlighted]:bg-hover disabled:text-[var(--ink-muted)]">
                    DANFE
                  </DropdownMenu.Item>
                </DropdownMenu.Content>
              </DropdownMenu.Portal>
            </DropdownMenu.Root>
          </div>
        </div>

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
                disabled={!cfg.danfeAvailable || detailItem.documentType !== 'nfe_emitida' || !detailItem.xmlDisponivel}
                title={cfg.danfeAvailable && detailItem.documentType === 'nfe_emitida'
                  ? 'Abrir DANFE (requer XML autorizado)'
                  : 'DANFE disponível apenas para NF-e emitida com XML'}
                onClick={() => void previewDanfe(detailItem.id)}>
                <FileText className="mr-2 h-4 w-4" />Visualizar DANFE
              </Button>
            </div>
          </div>
        )}
      </Modal>

      <Modal open={tagManagerOpen} onOpenChange={setTagManagerOpen} title="Gerenciar etiquetas"
        description="Nomes únicos por empresa (sem diferenciar maiúsculas). Excluir remove vínculos, não apaga notas.">
        <div className="space-y-4">
          <div className="flex flex-wrap gap-2">
            <input aria-label="Nova etiqueta" className={`${selectCls} min-w-[180px] flex-1`} value={newTagName}
              onChange={(e) => setNewTagName(e.target.value)} placeholder="Nome da etiqueta" />
            <div className="flex items-center gap-1" aria-label="Cor da nova etiqueta">
              {TAG_PALETTE.slice(0, 6).map((color) => (
                <button key={color} type="button" aria-label={`Cor ${color}`} title={color}
                  onClick={() => setNewTagColor(color)}
                  className={`h-6 w-6 rounded-full border-2 focus-ring ${newTagColor === color ? 'border-txt-primary' : 'border-transparent'}`}
                  style={{ background: color }} />
              ))}
            </div>
            <Button onClick={() => void createTag()}>Criar</Button>
          </div>
          <div className="space-y-3">
            {tags.map((tag) => {
              const edit = edits[tag.id] ?? { name: tag.name, color: tag.color ?? '#64748b' }
              return (
                <div key={tag.id} className="flex flex-wrap items-center gap-2 border-b pb-3">
                  <input aria-label={`Nome da etiqueta ${tag.name}`} className={`${selectCls} min-w-[160px] flex-1`}
                    value={edit.name} onChange={(e) => setEdits((prev) => ({ ...prev, [tag.id]: { ...edit, name: e.target.value } }))} />
                  <div className="flex items-center gap-1" aria-label={`Cor da etiqueta ${tag.name}`}>
                    {TAG_PALETTE.slice(0, 6).map((color) => (
                      <button key={color} type="button" aria-label={`Cor ${color} para ${tag.name}`} title={color}
                        onClick={() => setEdits((prev) => ({ ...prev, [tag.id]: { ...edit, color } }))}
                        className={`h-5 w-5 rounded-full border-2 focus-ring ${edit.color === color ? 'border-txt-primary' : 'border-transparent'}`}
                        style={{ background: color }} />
                    ))}
                  </div>
                  <Button size="sm" onClick={() => void saveTag(tag.id)}>
                    <Check className="mr-1 h-3.5 w-3.5" />Salvar
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => void removeTag(tag.id)}>Excluir</Button>
                </div>
              )
            })}
            {tags.length === 0 && <p className="text-xs text-[var(--ink-muted)]">Nenhuma etiqueta cadastrada.</p>}
          </div>
        </div>
      </Modal>

      <Modal open={agendarOpen} onOpenChange={(open) => { if (!open) setAgendarOpen(false) }}
        title="Agendamento de Consultas Diárias"
        description="Selecione abaixo quais operações você deseja que o sistema execute automaticamente todos os dias."
        size="md">
        <div className="space-y-4">
          <div className="rounded-md border border-[var(--border)] p-4 text-sm text-[var(--ink-muted)] space-y-3">
            <p>Consulta Completa (recomendada) significa que o sistema vai atualizar e armazenar as novas notas disponibilizadas pela Secretaria da Fazenda e você não precisará fazer mais nada. Essa é a alternativa mais segura e recomendada para garantir que você esteja em dia com as notas fiscais.</p>
            <p>Consulta Resumo significa que o sistema vai somente atualizar a lista de notas e trazer informações resumidas sobre elas, mas todos os detalhes (incluindo a visualização da DANFe e o download do PDF) precisarão ser solicitados manualmente.</p>
          </div>

          <div>
            <label htmlFor="certificado-agendamento" className="mb-1 block text-sm font-medium">Certificado *</label>
            <select
              id="certificado-agendamento"
              className="h-10 w-full rounded-md border border-[var(--input-border)] bg-[var(--input-bg)] px-3 text-sm text-[var(--ink)]"
              value={agendarCertificateFingerprint || ''}
              onChange={(e) => {
                const fp = e.target.value || null
                setAgendarCertificateFingerprint(fp)
                if (fp) {
                  const c = agendarCertificados.find((x) => x.fingerprintSha256 === fp)
                  if (c) setAgendarCertificateFingerprint(c.fingerprintSha256)
                }
              }}
            >
              <option value="">Selecionar certificado cadastrado no perfil</option>
              {agendarCertificados.map((c) => (
                <option key={c.fingerprintSha256 || c.companyId} value={c.fingerprintSha256 ?? ''}>
                  {c.razaoSocial} — CNPJ {c.cnpj}
                </option>
              ))}
            </select>
            {agendarCertificados.length === 0 && (
              <p className="mt-1 text-xs text-[var(--ink-muted)]">Nenhum certificado cadastrado para o seu perfil.</p>
            )}
          </div>

          <div>
            <label htmlFor="operacao-agendamento" className="mb-1 block text-sm font-medium">Operação *</label>
            <select
              id="operacao-agendamento"
              className="h-10 w-full rounded-md border border-[var(--input-border)] bg-[var(--input-bg)] px-3 text-sm text-[var(--ink)]"
              value={agendarMode}
              onChange={(e) => setAgendarMode(e.target.value as 'completa' | 'resumo')}
              title={!manifestacaoEnabled && tipoAgendamento === 'nfe_recebida' && agendarMode === 'completa' ? 'Com a manifestação desativada, a Consulta Completa não envia Ciência automática; notas podem ficar como Resumo quando o XML não estiver disponível.' : undefined}
            >
              <option value="completa" title={tipoAgendamento === 'nfe_emitida' ? 'Atualizar situação das chaves já importadas, sem descoberta automática.' : undefined}>
                Consulta Completa
              </option>
              <option value="resumo" disabled={!resumoDisponivel} title={!resumoDisponivel ? 'Não se aplica a este tipo' : undefined}>
                Consulta Resumo
              </option>
            </select>
          </div>

          <div className="flex items-center justify-end gap-3 border-t pt-4">
            {agendarGroup?.schedule?.enabled && (
              <button
                type="button"
                className="mr-auto text-sm text-[var(--ink-muted)] underline underline-offset-2"
                onClick={cancelarAgendamento}
                disabled={agendarLoading}
              >
                Cancelar agendamento
              </button>
            )}
            <Button onClick={salvarAgendamento} disabled={agendarLoading || !agendarCertificateFingerprint}>
              {agendarGroup?.schedule?.enabled ? 'Atualizar agendamento' : 'Autorizar busca automática para o certificado selecionado'}
            </Button>
          </div>
        </div>
      </Modal>

      <Modal open={danfePreview !== null} onOpenChange={(open) => { if (!open) setDanfePreview(null) }}
        title="DANFE — NF-e emitida" description="Visualização do PDF gerado a partir do XML autorizado armazenado."
        size="lg">
        {danfePreview && (
          <div className="space-y-3">
            <iframe src={danfePreview.url} title="DANFE" className="h-[65vh] w-full border-0 bg-white" />
            <div className="flex justify-end gap-2 border-t pt-3">
              <Button variant="secondary" onClick={() => setDanfePreview(null)}>Fechar</Button>
              <Button onClick={() => {
                void nfeEmitidasService.downloadDanfe(danfePreview.noteId)
                  .then(() => toast.success('DANFE baixado'))
                  .catch((e: unknown) => toast.error('Falha ao baixar DANFE', e instanceof Error ? e.message : ''))
              }}>
                <Download className="mr-2 h-4 w-4" />Baixar PDF
              </Button>
            </div>
          </div>
        )}
      </Modal>
    </Dialog.Root>
  )
}
