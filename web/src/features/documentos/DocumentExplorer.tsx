import { useEffect, useMemo, useState } from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { ChevronDown, Download, Eye, Filter, RefreshCw, Search, Settings, SlidersHorizontal, Tag as TagIcon, X } from 'lucide-react'
import { Link, useSearchParams } from 'react-router-dom'
import { Button, Card, Input, Modal, StatusBadge, Table, type Column } from '@/design-system'
import { useToast } from '@/design-system'
import { useCompany } from '@/features/empresas/CompanyProvider'
import { documentsService, type DocumentItem, type DocumentsFilters } from '@/services/documents.service'
import { tagsService, type DocumentType, type Tag } from '@/services/tags.service'

type Props = { title: string; subtitle?: string; types: DocumentType[]; consultaHref?: string; showManifestacao?: boolean }

const FIELD_OPTIONS = [
  { value: 'conteudo', label: 'Conteúdo' },
  { value: 'nome_cnpj', label: 'Nome/CNPJ' },
  { value: 'chave', label: 'Chave de acesso' },
  { value: 'numero', label: 'Número' },
] as const
type FieldKey = typeof FIELD_OPTIONS[number]['value']

function money(v: number) { return v.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' }) }
function fmtDate(v: string | null) { if (!v) return '-'; const d = new Date(v); if (Number.isNaN(d.getTime())) return '-'; return d.toLocaleDateString('pt-BR') }
function fmtDateBR(iso: string) { if (!iso) return ''; const [y,m,d]=iso.split('-'); return (y&&m&&d)?`${d}/${m}/${y}`:iso }
function fmtDateTime(v: string | null) { if (!v) return 'nunca'; const d = new Date(v); if (Number.isNaN(d.getTime())) return 'nunca'; return d.toLocaleString('pt-BR') }
function shortKey(v: string) { if (!v) return '-'; return v.length <= 20 ? v : `${v.slice(0,10)}...${v.slice(-6)}` }
function isoDateDaysAgo(days: number) { const d = new Date(); d.setDate(d.getDate() - days); return d.toISOString().slice(0, 10) }
const selectCls = 'field h-10 rounded-sm px-3 text-sm text-txt-primary bg-transparent'

const DEFAULT_COLS = ['tipo','numero','chave','emissao','valor','situacao','emitente','destinatario','etiquetas']
const COL_LABELS: Record<string,string> = { tipo:'Tipo', numero:'Número', chave:'Chave de acesso', emissao:'Emissão', valor:'Valor', situacao:'Status', emitente:'CNPJ/CPF emitente', destinatario:'CNPJ/CPF destinatário', etiquetas:'Etiquetas' }

export function DocumentExplorer({ title, subtitle, types, consultaHref }: Props) {
  const { selectedCompanyId } = useCompany()
  const toast = useToast()
  const [sp, setSp] = useSearchParams()
  const defaultPeriod = '90'
  const [q, setQ] = useState(sp.get('q') ?? '')
  const [qField, setQField] = useState<FieldKey>((sp.get('q_field') as FieldKey) || 'conteudo')
  const [status, setStatus] = useState(sp.get('status') ?? '')
  const [issueFrom, setIssueFrom] = useState(sp.get('issue_from') ?? isoDateDaysAgo(90))
  const [issueTo, setIssueTo] = useState(sp.get('issue_to') ?? '')
  const [periodPreset, setPeriodPreset] = useState(sp.get('period') ?? defaultPeriod)
  const [serie, setSerie] = useState(sp.get('serie') ?? '')
  const [origem, setOrigem] = useState(sp.get('origem') ?? '')
  const [valorMin, setValorMin] = useState(sp.get('valor_min') ?? '')
  const [valorMax, setValorMax] = useState(sp.get('valor_max') ?? '')
  const [tagFilter, setTagFilter] = useState<string[]>(sp.getAll('tag'))
  const [page, setPage] = useState(Number(sp.get('page') ?? '1') || 1)
  const [pageSize, setPageSize] = useState(Number(sp.get('page_size') ?? '15') || 15)
  const [sort, setSort] = useState<'issue_desc' | 'issue_asc' | 'valor_desc' | 'valor_asc'>((sp.get('sort') as any) || 'issue_desc')
  const [loading, setLoading] = useState(false)
  const [items, setItems] = useState<DocumentItem[]>([])
  const [total, setTotal] = useState(0)
  const [valorTotal, setValorTotal] = useState(0)
  const [source, setSource] = useState('')
  const [lastSync, setLastSync] = useState<string | null>(null)
  const [selected, setSelected] = useState<Record<string, boolean>>({})
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [tags, setTags] = useState<Tag[]>([])
  const [tagMenuOpen, setTagMenuOpen] = useState(false)
  const [tagManagerOpen, setTagManagerOpen] = useState(false)
  const [newTagName, setNewTagName] = useState('')
  const [bulkTagId, setBulkTagId] = useState('')
  const [colsOpen, setColsOpen] = useState(false)
  const colKey = `myxml-cols-${types.join('-')}`
  const [visibleCols, setVisibleCols] = useState<string[]>(() => { try { const v = JSON.parse(localStorage.getItem(colKey) || 'null'); return Array.isArray(v) && v.length ? v : DEFAULT_COLS } catch { return DEFAULT_COLS } })

  // draft drawer state
  const [dStatus, setDStatus] = useState(status)
  const [dSerie, setDSerie] = useState(serie)
  const [dOrigem, setDOrigem] = useState(origem)
  const [dValorMin, setDValorMin] = useState(valorMin)
  const [dValorMax, setDValorMax] = useState(valorMax)
  const [dTags, setDTags] = useState<string[]>(tagFilter)

  useEffect(() => { setPage(1) }, [selectedCompanyId, q, qField, status, issueFrom, issueTo, serie, origem, valorMin, valorMax, tagFilter.join(','), pageSize, sort, types.join(',')])
  useEffect(() => { setSelected({}) }, [selectedCompanyId, page, types.join(',')])
  useEffect(() => { localStorage.setItem(colKey, JSON.stringify(visibleCols)) }, [visibleCols, colKey])

  useEffect(() => {
    if (periodPreset === '30' || periodPreset === '60' || periodPreset === '90') { setIssueFrom(isoDateDaysAgo(Number(periodPreset))); setIssueTo('') }
    else if (periodPreset === 'all') { setIssueFrom(''); setIssueTo('') }
  }, [periodPreset])

  useEffect(() => {
    const next = new URLSearchParams()
    if (q) next.set('q', q); if (q && qField !== 'conteudo') next.set('q_field', qField)
    if (status) next.set('status', status)
    if (periodPreset !== defaultPeriod) next.set('period', periodPreset)
    if (issueFrom && !(periodPreset==='90' && issueFrom===isoDateDaysAgo(90))) next.set('issue_from', issueFrom)
    if (issueTo) next.set('issue_to', issueTo)
    if (serie) next.set('serie', serie); if (origem) next.set('origem', origem); if (valorMin) next.set('valor_min', valorMin); if (valorMax) next.set('valor_max', valorMax)
    for (const t of tagFilter) next.append('tag', t)
    if (page > 1) next.set('page', String(page)); if (pageSize !== 15) next.set('page_size', String(pageSize)); if (sort !== 'issue_desc') next.set('sort', sort)
    setSp(next, { replace: true })
  }, [q,qField,status,issueFrom,issueTo,periodPreset,serie,origem,valorMin,valorMax,tagFilter,page,pageSize,sort,setSp])

  useEffect(() => {
    if (!selectedCompanyId || !types[0]) { setLastSync(null); return }
    let alive = true
    documentsService.getSyncState(selectedCompanyId, types[0]).then(r => { if (alive) setLastSync(r.lastFullSyncAt) }).catch(() => { if (alive) setLastSync(null) })
    return () => { alive = false }
  }, [selectedCompanyId, types])

  useEffect(() => {
    if (!selectedCompanyId) { setTags([]); return }
    tagsService.list(selectedCompanyId).then(setTags).catch(() => setTags([]))
  }, [selectedCompanyId])

  const load = async () => {
    if (!selectedCompanyId) return
    setLoading(true)
    const filters: DocumentsFilters = { companyId: selectedCompanyId, types, q: q.trim() || undefined, status: status || undefined, issueFrom: issueFrom || undefined, issueTo: issueTo || undefined, serie: serie || undefined, origem: origem || undefined, valorMin: valorMin ? Number(valorMin) : undefined, valorMax: valorMax ? Number(valorMax) : undefined, tagIds: tagFilter.length?tagFilter:undefined, page, pageSize, sort: sort.startsWith('valor') ? 'issue_desc' : sort as any }
    try {
      let res
      try { res = await documentsService.listQuery({ ...filters, ...(qField !== 'conteudo' ? { qField } as any : {}) }) } catch { res = await documentsService.list(filters) }
      let list = res.items
      // client-side sort for valor (backend may not support yet)
      if (sort === 'valor_desc') list = [...list].sort((a,b)=>b.valor-a.valor)
      if (sort === 'valor_asc') list = [...list].sort((a,b)=>a.valor-b.valor)
      // client-side field filter fallback when backend ignores q_field
      if (q.trim() && qField !== 'conteudo') {
        const needle = q.trim().toLowerCase(); const digits = needle.replace(/\D/g,'')
        list = list.filter(it => {
          if (qField==='chave') return (it.chave||'').toLowerCase().includes(needle)
          if (qField==='numero') return (it.numero||'').toLowerCase().includes(needle)
          if (qField==='nome_cnpj') { const hay = `${it.emitenteNome} ${it.emitenteCnpj} ${it.destinatarioNome} ${it.destinatarioCnpj}`.toLowerCase(); return hay.includes(needle) || (digits && hay.replace(/\D/g,'').includes(digits)) }
          return true
        })
      }
      setItems(list); setTotal(res.total); setValorTotal(res.valorTotal ?? res.items.reduce((a,b)=>a+b.valor,0)); setSource(res.source ?? 'legacy')
    } catch (e: any) {
      toast.error('Falha ao carregar documentos', e?.message || 'Tente novamente.')
      setItems([]); setTotal(0); setValorTotal(0)
    } finally { setLoading(false) }
  }
  useEffect(() => { void load() }, [selectedCompanyId, q, qField, status, issueFrom, issueTo, serie, origem, valorMin, valorMax, tagFilter.join(','), page, pageSize, sort, types.join(',')])

  const allSelected = items.length > 0 && items.every(i => selected[`${i.documentType}:${i.chave}`])
  const selectedItems = items.filter(i => selected[`${i.documentType}:${i.chave}`])
  const canExport = selectedItems.length > 0
  const keyOf = (i: DocumentItem) => `${i.documentType}:${i.chave}`

  async function downloadZip() {
    if (!selectedCompanyId || !canExport) return
    try { await documentsService.downloadZip(selectedCompanyId, selectedItems.map(i => ({ document_type: i.documentType, document_key: i.chave }))); toast.success('ZIP gerado', `${selectedItems.length} item(ns).`) }
    catch (e: any) { toast.error('Falha ao gerar ZIP', e?.message || 'Tente novamente.') }
  }
  async function exportXlsx() {
    if (!selectedCompanyId || !canExport) return
    try { await documentsService.exportXlsx(selectedCompanyId, selectedItems.map(i => ({ document_type: i.documentType, document_key: i.chave }))); toast.success('Excel gerado', `${selectedItems.length} item(ns).`) }
    catch (e: any) { toast.error('Falha ao gerar Excel', e?.message || 'Tente novamente.') }
  }
  async function bulkTag(action:'apply'|'remove') {
    if (!selectedCompanyId || !bulkTagId || selectedItems.length===0) return
    try {
      await tagsService.bulk(selectedCompanyId, selectedItems.map(i=>({document_type:i.documentType, document_key:i.chave})), [bulkTagId], action)
      toast.success(action==='apply'?'Etiqueta aplicada':'Etiqueta removida')
      await load()
    } catch (e:any) { toast.error('Falha nas etiquetas', e?.message) }
  }
  async function createTag() {
    if (!selectedCompanyId || !newTagName.trim()) return
    try { const t = await tagsService.create(selectedCompanyId, newTagName.trim()); setTags(prev=>[...prev,t].sort((a,b)=>a.name.localeCompare(b.name))); setNewTagName('') } catch(e:any){ toast.error('Erro', e?.message) }
  }

  const isDefaultPeriod = periodPreset === defaultPeriod && issueFrom === isoDateDaysAgo(90) && !issueTo
  const drawerCount = [status, serie, origem, valorMin, valorMax, tagFilter.length? '1':'', !isDefaultPeriod ? '1':'' ].filter(Boolean).length
  const hasNonDefault = q || status || serie || origem || valorMin || valorMax || tagFilter.length || !isDefaultPeriod

  const chips: { label: string; clear: () => void }[] = []
  if (q) chips.push({ label: `Busca (${FIELD_OPTIONS.find(f=>f.value===qField)?.label||'Conteúdo'}): ${q}`, clear: () => setQ('') })
  if (status) chips.push({ label: `Status: ${status==='autorizada'?'Autorizada':status==='cancelada'?'Cancelada':status}`, clear: () => setStatus('') })
  if (serie) chips.push({ label: `Série: ${serie}`, clear: () => setSerie('') })
  if (origem) chips.push({ label: `Origem: ${origem}`, clear: () => setOrigem('') })
  if (valorMin) chips.push({ label: `Valor >= ${valorMin}`, clear: () => setValorMin('') })
  if (valorMax) chips.push({ label: `Valor <= ${valorMax}`, clear: () => setValorMax('') })
  if (tagFilter.length) {
    const names = tagFilter.map(id=>tags.find(t=>t.id===id)?.name || id)
    chips.push({ label: `Etiqueta: ${names.join(', ')}`, clear: () => setTagFilter([]) })
  }
  if (!isDefaultPeriod && (issueFrom || issueTo)) {
    const label = issueFrom && issueTo ? `Emissão: ${fmtDateBR(issueFrom)} a ${fmtDateBR(issueTo)}` : issueFrom ? `Emissão: a partir de ${fmtDateBR(issueFrom)}` : `Emissão: até ${fmtDateBR(issueTo)}`
    chips.push({ label, clear: () => { setPeriodPreset(defaultPeriod) } })
  }

  function clearAll() {
    setQ(''); setQField('conteudo'); setStatus(''); setSerie(''); setOrigem(''); setValorMin(''); setValorMax(''); setTagFilter([]); setPeriodPreset(defaultPeriod); setPage(1)
  }

  function toggleSort(key: 'emissao'|'valor') {
    if (key==='emissao') setSort(s => s==='issue_desc'?'issue_asc':'issue_desc')
    else setSort(s => s==='valor_desc'?'valor_asc':'valor_desc')
  }
  const sortIcon = (key:'emissao'|'valor') => {
    if (key==='emissao') return sort==='issue_desc'?' ↓':sort==='issue_asc'?' ↑':''
    return sort==='valor_desc'?' ↓':sort==='valor_asc'?' ↑':''
  }

  function openDrawer() { setDStatus(status); setDSerie(serie); setDOrigem(origem); setDValorMin(valorMin); setDValorMax(valorMax); setDTags(tagFilter); setDrawerOpen(true) }
  function applyDrawer() { setStatus(dStatus); setSerie(dSerie); setOrigem(dOrigem); setValorMin(dValorMin); setValorMax(dValorMax); setTagFilter(dTags); setDrawerOpen(false) }
  function clearDrawer() { setDStatus(''); setDSerie(''); setDOrigem(''); setDValorMin(''); setDValorMax(''); setDTags([]) }

  const visible = (k:string) => visibleCols.includes(k)
  const columns = useMemo<Column<DocumentItem>[]>(() => {
    const cols: Column<DocumentItem>[] = [
      { key:'sel', header:'', headerRender: () => (<input aria-label="Selecionar todos" type="checkbox" checked={allSelected} onChange={(e)=>{ const next:Record<string,boolean>={...selected}; for(const it of items) next[keyOf(it)]=e.target.checked; setSelected(next) }} />), render:(r)=>{ const k=keyOf(r); return <input aria-label={`Selecionar ${r.numero||r.chave}`} type="checkbox" checked={!!selected[k]} onChange={(e)=>setSelected(s=>({...s,[k]:e.target.checked}))} /> } },
      { key:'ver', header:'Ver nota', render:(r)=> <Link to={r.documentType==='nfce'?'/documentos/nfce':r.documentType==='nfse'?'/documentos/nfse':'/documentos/nfe'} className="inline-flex p-1" title="Abrir consulta do tipo"><Eye className="h-4 w-4" /></Link> },
    ]
    if (visible('emissao')) cols.push({ key:'emissao', header:`Emissão${sortIcon('emissao')}`, headerRender: () => <button type="button" className="font-semibold" onClick={()=>toggleSort('emissao')}>Emissão{sortIcon('emissao')}</button>, render:(r)=> <span className="whitespace-nowrap">{fmtDate(r.emitidaEm)}</span> })
    if (visible('numero')) cols.push({ key:'numero', header:'Número', render:(r)=> <span className="whitespace-nowrap">{r.numero||'-'}{r.serie?` / ${r.serie}`:''}</span> })
    if (visible('valor')) cols.push({ key:'valor', header:`Valor${sortIcon('valor')}`, headerRender: () => <button type="button" className="font-semibold" onClick={()=>toggleSort('valor')}>Valor{sortIcon('valor')}</button>, render:(r)=> <span className="whitespace-nowrap">{money(r.valor)}</span> })
    if (visible('chave')) cols.push({ key:'chave', header:'Chave de acesso', render:(r)=> <span title={r.chave} className="font-mono text-xs whitespace-nowrap">{shortKey(r.chave)}</span> })
    if (visible('situacao')) cols.push({ key:'situacao', header:'Status', render:(r)=> <StatusBadge status={(r.situacao==='cancelada'?'cancelada':'autorizada') as any} /> })
    if (visible('etiquetas')) cols.push({ key:'etiquetas', header:'Etiquetas', render:(r)=> <div className="flex flex-wrap gap-1">{(r.tags||[]).slice(0,3).map(t=><span key={t.id} className="rounded-full px-2 py-0.5 text-[10px] text-white" style={{background:t.color||'#64748b'}}>{t.name}</span>)}{(r.tags||[]).length>3 && <span className="text-[10px] text-[var(--ink-muted)]">+{(r.tags||[]).length-3}</span>}</div> })
    if (visible('emitente')) cols.push({ key:'emitente', header:'CNPJ/CPF emitente', render:(r)=> <span className="whitespace-nowrap text-xs">{r.emitenteNome || r.emitenteCnpj || '-'}</span> })
    if (visible('destinatario')) cols.push({ key:'destinatario', header:'CNPJ/CPF destinatário', render:(r)=> <span className="whitespace-nowrap text-xs">{r.destinatarioNome || r.destinatarioCnpj || '-'}</span> })
    if (visible('tipo')) cols.push({ key:'tipo', header:'Tipo', render:(r)=> <span className="whitespace-nowrap">{r.tipoLabel}</span> })
    return cols
  }, [allSelected, items, selected, visibleCols, sort])

  const totalPages = Math.max(1, Math.ceil(total / pageSize))
  const periodLabel = periodPreset==='30'?'Últimos 30 dias':periodPreset==='60'?'Últimos 60 dias':periodPreset==='90'?'Últimos 90 dias':periodPreset==='all'?'Tudo':'Personalizado'

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">{title}</h1>
          <p className="mt-1 text-xs text-[var(--ink-muted)]">Última consulta completa: {fmtDateTime(lastSync)}</p>
        </div>
        <div className="flex items-center gap-2">
          {consultaHref && <Link to={consultaHref}><Button><RefreshCw className="mr-2 h-4 w-4" />Consulta completa</Button></Link>}
          <Button variant="secondary" aria-label="Agendamento" title="Em breve" disabled><Settings className="h-4 w-4" /></Button>
        </div>
      </div>

      <div className="rounded-md border bg-[var(--surface-muted,#f6f7f9)] dark:bg-[var(--surface-muted)]">
        <div className="px-3 pt-3">
          <div className="flex flex-col gap-3 md:flex-row md:items-end">
            <div className="md:w-[180px]">
              <label className="sr-only" htmlFor="qfield">Campo da busca</label>
              <select id="qfield" aria-label="Campo da busca" className={`${selectCls} w-full`} value={qField} onChange={(e)=>setQField(e.target.value as FieldKey)}>
                {FIELD_OPTIONS.map(o=><option key={o.value} value={o.value}>{o.label}</option>)}
              </select>
            </div>
            <div className="min-w-0 flex-1">
              <Input label="Busca" labelHidden icon={<Search className="h-4 w-4" />} value={q} onChange={(e)=>setQ(e.target.value)} placeholder="Buscar..." aria-label="Buscar documentos" />
            </div>
            <Button variant="secondary" onClick={openDrawer} aria-label="Abrir filtros avançados" className="h-10 shrink-0">
              <SlidersHorizontal className="mr-2 h-4 w-4" />Filtros{drawerCount>0 ? ` · ${drawerCount}` : ''}
            </Button>
          </div>
        </div>

        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t px-3 py-2 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[var(--ink-muted)]">Período de emissão:</span>
            <select aria-label="Período de emissão" className={`${selectCls} w-auto`} value={periodPreset} onChange={(e)=>setPeriodPreset(e.target.value)}>
              <option value="30">Últimos 30 dias</option>
              <option value="60">Últimos 60 dias</option>
              <option value="90">Últimos 90 dias</option>
              <option value="all">Tudo</option>
              <option value="custom">Personalizado</option>
            </select>
            {periodPreset==='custom' && (<>
              <input aria-label="Emissão de" type="date" className={selectCls} value={issueFrom} onChange={(e)=>setIssueFrom(e.target.value)} />
              <span className="text-[var(--ink-muted)]">até</span>
              <input aria-label="Emissão até" type="date" className={selectCls} value={issueTo} onChange={(e)=>setIssueTo(e.target.value)} />
            </>)}
          </div>
          <div className="font-medium">Valor total das {total} notas: {money(valorTotal)}</div>
        </div>
      </div>

      {chips.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          {chips.map((c,i)=>(<button key={i} type="button" onClick={c.clear} className="inline-flex items-center gap-1 rounded-full border px-2 py-1 text-xs">{c.label}<X className="h-3 w-3" /></button>))}
          <button type="button" onClick={clearAll} className="text-xs underline">Limpar filtros</button>
        </div>
      )}

      <div className="flex flex-col gap-2 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <button type="button" className="inline-flex items-center gap-2" onClick={()=>{ const next:Record<string,boolean>={...selected}; const v=!allSelected; for(const it of items) next[keyOf(it)]=v; setSelected(next) }}>
            <input aria-label="Selecionar todas" type="checkbox" checked={allSelected} readOnly /> <span>Selecionar todas {selectedItems.length}/{total}</span>
          </button>
          <div className="relative">
            <Button variant="secondary" onClick={()=>setColsOpen(v=>!v)}>Colunas <ChevronDown className="ml-1 h-4 w-4" /></Button>
            {colsOpen && <div className="absolute z-20 mt-1 w-56 rounded-md border bg-[var(--surface,#fff)] p-2 shadow">{Object.keys(COL_LABELS).map(k=>(<label key={k} className="flex items-center gap-2 py-1 text-sm"><input type="checkbox" checked={visibleCols.includes(k)} onChange={(e)=>setVisibleCols(v=> e.target.checked?[...v,k]:v.filter(x=>x!==k))} />{COL_LABELS[k]}</label>))}</div>}
          </div>
          <div className="relative">
            <Button variant="secondary" disabled={!canExport} onClick={()=>setTagMenuOpen(v=>!v)} title={canExport?'':'Selecione ao menos 1 documento'}>Etiquetas <ChevronDown className="ml-1 h-4 w-4" /></Button>
            {tagMenuOpen && <div className="absolute z-20 mt-1 w-72 rounded-md border bg-[var(--surface,#fff)] p-3 shadow space-y-2">
              <select aria-label="Etiqueta" className={`${selectCls} w-full`} value={bulkTagId} onChange={(e)=>setBulkTagId(e.target.value)}><option value="">Escolha a etiqueta</option>{tags.map(t=><option key={t.id} value={t.id}>{t.name}</option>)}</select>
              <div className="flex gap-2"><Button size="sm" disabled={!bulkTagId||!canExport} onClick={()=>void bulkTag('apply')}>Aplicar</Button><Button size="sm" variant="secondary" disabled={!bulkTagId||!canExport} onClick={()=>void bulkTag('remove')}>Remover</Button></div>
              <button type="button" className="text-xs underline" onClick={()=>{setTagManagerOpen(true); setTagMenuOpen(false)}}>Gerenciar etiquetas</button>
            </div>}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="secondary" disabled={!canExport} onClick={() => void downloadZip()} title={canExport ? 'Baixar XMLs selecionados' : 'Selecione ao menos 1 documento'}><Download className="mr-2 h-4 w-4" />Baixar XML (ZIP)</Button>
          <Button variant="secondary" disabled={!canExport} onClick={() => void exportXlsx()} title={canExport ? 'Exportar selecionados' : 'Selecione ao menos 1 documento'}>Excel</Button>
        </div>
      </div>

      <Card className="overflow-hidden p-0">
        <Table<DocumentItem> columns={columns} data={items} rowKey={(r) => keyOf(r)} isLoading={loading} empty={<div className="p-8 text-center text-sm text-[var(--ink-muted)]"><p>Nenhum documento no período.</p>{consultaHref && <Link to={consultaHref} className="mt-2 inline-block underline">Usar Consulta completa para buscar na SEFAZ</Link>}</div>} />
      </Card>

      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <div className="flex items-center gap-2">
          <span className="text-[var(--ink-muted)]">Itens por página</span>
          <select aria-label="Itens por página" className={`${selectCls} w-[88px]`} value={pageSize} onChange={(e)=>setPageSize(Number(e.target.value))}>{[15,30,50].map(n=><option key={n} value={n}>{n}</option>)}</select>
        </div>
        <div className="flex items-center gap-2">
          <div className="text-[var(--ink-muted)]">Página {page} de {totalPages}</div>
          <Button variant="secondary" disabled={page<=1||loading} onClick={()=>setPage(p=>Math.max(1,p-1))}>Anterior</Button>
          <Button variant="secondary" disabled={page>=totalPages||loading} onClick={()=>setPage(p=>Math.min(totalPages,p+1))}>Próxima</Button>
        </div>
      </div>

      {/* Drawer filtros avançados */}
      <Dialog.Root open={drawerOpen} onOpenChange={setDrawerOpen}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-50 bg-black/30" />
          <Dialog.Content className="fixed right-0 top-0 z-50 h-full w-full max-w-md overflow-y-auto border-l bg-[var(--surface,#fff)] p-5 shadow-xl focus:outline-none">
            <div className="mb-4 flex items-center justify-between">
              <Dialog.Title className="text-lg font-semibold">Filtros avançados</Dialog.Title>
              <Dialog.Close asChild><Button variant="ghost" size="icon" aria-label="Fechar"><X className="h-4 w-4" /></Button></Dialog.Close>
            </div>
            <div className="space-y-4">
              <div><label className="mb-1 block text-xs text-[var(--ink-muted)]">Status</label><select aria-label="Status" className={`${selectCls} w-full`} value={dStatus} onChange={(e)=>setDStatus(e.target.value)}><option value="">Todos</option><option value="autorizada">Autorizada</option><option value="cancelada">Cancelada</option></select></div>
              <div><label className="mb-1 block text-xs text-[var(--ink-muted)]">Série</label><input aria-label="Série" className={`${selectCls} w-full`} value={dSerie} onChange={(e)=>setDSerie(e.target.value)} /></div>
              <div><label className="mb-1 block text-xs text-[var(--ink-muted)]">Origem</label><input aria-label="Origem" className={`${selectCls} w-full`} value={dOrigem} onChange={(e)=>setDOrigem(e.target.value)} /></div>
              <div className="grid grid-cols-2 gap-3">
                <div><label className="mb-1 block text-xs text-[var(--ink-muted)]">Valor de</label><input aria-label="Valor de" type="number" className={`${selectCls} w-full`} value={dValorMin} onChange={(e)=>setDValorMin(e.target.value)} /></div>
                <div><label className="mb-1 block text-xs text-[var(--ink-muted)]">Valor até</label><input aria-label="Valor até" type="number" className={`${selectCls} w-full`} value={dValorMax} onChange={(e)=>setDValorMax(e.target.value)} /></div>
              </div>
              <div>
                <label className="mb-1 block text-xs text-[var(--ink-muted)]">Etiquetas</label>
                <div className="max-h-40 overflow-auto rounded border p-2 space-y-1">
                  {tags.length===0 ? <p className="text-xs text-[var(--ink-muted)]">Nenhuma etiqueta.</p> : tags.map(t=>(
                    <label key={t.id} className="flex items-center gap-2 text-sm"><input type="checkbox" checked={dTags.includes(t.id)} onChange={(e)=>setDTags(v=> e.target.checked?[...v,t.id]:v.filter(x=>x!==t.id))} /><span className="inline-block h-2 w-2 rounded-full" style={{background:t.color||'#64748b'}} />{t.name}</label>
                  ))}
                </div>
              </div>
              <p className="text-xs text-[var(--ink-muted)]">CFOP, eventos e “importadas no sistema” aparecerão quando disponíveis na consulta.</p>
            </div>
            <div className="mt-6 flex justify-between gap-2 border-t pt-4">
              <Button variant="ghost" onClick={clearDrawer}>Limpar filtros</Button>
              <Button onClick={applyDrawer}>Aplicar</Button>
            </div>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>

      <Modal open={tagManagerOpen} onOpenChange={setTagManagerOpen} title="Gerenciar etiquetas" description="Etiquetas por empresa. Excluir remove vínculos, não apaga notas.">
        <div className="space-y-3">
          <div className="flex gap-2"><input aria-label="Nova etiqueta" className={`${selectCls} flex-1`} value={newTagName} onChange={(e)=>setNewTagName(e.target.value)} placeholder="Nome da etiqueta" /><Button onClick={()=>void createTag()}>Criar</Button></div>
          <div className="space-y-2">{tags.map(t=>(<div key={t.id} className="flex items-center justify-between gap-2 border-b pb-2"><span className="inline-flex items-center gap-2 text-sm"><span className="inline-block h-2.5 w-2.5 rounded-full" style={{background:t.color||'#64748b'}} />{t.name}</span><Button size="sm" variant="ghost" onClick={async()=>{ if(!selectedCompanyId) return; await tagsService.remove(t.id); setTags(v=>v.filter(x=>x.id!==t.id)) }}>Excluir</Button></div>))}</div>
        </div>
      </Modal>
    </div>
  )
}
