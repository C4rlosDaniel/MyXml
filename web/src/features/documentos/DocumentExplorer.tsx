import { useEffect, useMemo, useState } from 'react'
import { Download, Filter, RefreshCw, Search, X } from 'lucide-react'
import { Link, useSearchParams } from 'react-router-dom'
import { Button, Card, Input, StatusBadge, Table, type Column } from '@/design-system'
import { useToast } from '@/design-system'
import { useCompany } from '@/features/empresas/CompanyProvider'
import { documentsService, type DocumentItem, type DocumentsFilters } from '@/services/documents.service'
import type { DocumentType } from '@/services/tags.service'

type Props = { title: string; subtitle?: string; types: DocumentType[]; consultaHref?: string; showManifestacao?: boolean }

function money(v: number) { return v.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' }) }
function fmtDate(v: string | null) { if (!v) return '-'; const d = new Date(v); if (Number.isNaN(d.getTime())) return '-'; return d.toLocaleDateString('pt-BR') }
function fmtDateTime(v: string | null) { if (!v) return 'nunca'; const d = new Date(v); if (Number.isNaN(d.getTime())) return 'nunca'; return d.toLocaleString('pt-BR') }
function shortKey(v: string) { if (!v) return '-'; return v.length <= 20 ? v : `${v.slice(0,8)}...${v.slice(-8)}` }
function isoDateDaysAgo(days: number) { const d = new Date(); d.setDate(d.getDate() - days); return d.toISOString().slice(0, 10) }

const selectCls = 'field h-10 rounded-sm px-3 text-sm text-txt-primary bg-transparent'

export function DocumentExplorer({ title, subtitle, types, consultaHref }: Props) {
  const { selectedCompanyId } = useCompany()
  const toast = useToast()
  const [sp, setSp] = useSearchParams()
  const [q, setQ] = useState(sp.get('q') ?? '')
  const [status, setStatus] = useState(sp.get('status') ?? '')
  const [issueFrom, setIssueFrom] = useState(sp.get('issue_from') ?? '')
  const [issueTo, setIssueTo] = useState(sp.get('issue_to') ?? '')
  const [periodPreset, setPeriodPreset] = useState(sp.get('period') ?? (sp.get('issue_from') ? 'custom' : '90'))
  const [serie, setSerie] = useState(sp.get('serie') ?? '')
  const [origem, setOrigem] = useState(sp.get('origem') ?? '')
  const [valorMin, setValorMin] = useState(sp.get('valor_min') ?? '')
  const [valorMax, setValorMax] = useState(sp.get('valor_max') ?? '')
  const [page, setPage] = useState(Number(sp.get('page') ?? '1') || 1)
  const [pageSize, setPageSize] = useState(Number(sp.get('page_size') ?? '15') || 15)
  const [sort, setSort] = useState<'issue_desc' | 'issue_asc'>((sp.get('sort') as any) === 'issue_asc' ? 'issue_asc' : 'issue_desc')
  const [loading, setLoading] = useState(false)
  const [items, setItems] = useState<DocumentItem[]>([])
  const [total, setTotal] = useState(0)
  const [valorTotal, setValorTotal] = useState(0)
  const [source, setSource] = useState('')
  const [lastSync, setLastSync] = useState<string | null>(null)
  const [selected, setSelected] = useState<Record<string, boolean>>({})
  const [showAdvanced, setShowAdvanced] = useState(false)

  useEffect(() => { setPage(1) }, [selectedCompanyId, q, status, issueFrom, issueTo, serie, origem, valorMin, valorMax, pageSize, sort, types.join(',')])
  useEffect(() => { setSelected({}) }, [selectedCompanyId, page, types.join(',')])

  useEffect(() => {
    if (periodPreset === '30' || periodPreset === '60' || periodPreset === '90') {
      setIssueFrom(isoDateDaysAgo(Number(periodPreset))); setIssueTo('')
    } else if (periodPreset === 'all') {
      setIssueFrom(''); setIssueTo('')
    }
  }, [periodPreset])

  useEffect(() => {
    const next = new URLSearchParams()
    if (q) next.set('q', q); if (status) next.set('status', status)
    if (periodPreset && periodPreset !== '90') next.set('period', periodPreset)
    if (issueFrom) next.set('issue_from', issueFrom); if (issueTo) next.set('issue_to', issueTo)
    if (serie) next.set('serie', serie); if (origem) next.set('origem', origem); if (valorMin) next.set('valor_min', valorMin); if (valorMax) next.set('valor_max', valorMax)
    if (page > 1) next.set('page', String(page)); if (pageSize !== 15) next.set('page_size', String(pageSize)); if (sort !== 'issue_desc') next.set('sort', sort)
    setSp(next, { replace: true })
  }, [q,status,issueFrom,issueTo,periodPreset,serie,origem,valorMin,valorMax,page,pageSize,sort,setSp])

  useEffect(() => {
    if (!selectedCompanyId || !types[0]) { setLastSync(null); return }
    let alive = true
    documentsService.getSyncState(selectedCompanyId, types[0]).then(r => { if (alive) setLastSync(r.lastFullSyncAt) }).catch(() => { if (alive) setLastSync(null) })
    return () => { alive = false }
  }, [selectedCompanyId, types])

  useEffect(() => {
    if (!selectedCompanyId) return
    let alive = true
    setLoading(true)
    const filters: DocumentsFilters = { companyId: selectedCompanyId, types, q: q.trim() || undefined, status: status || undefined, issueFrom: issueFrom || undefined, issueTo: issueTo || undefined, serie: serie || undefined, origem: origem || undefined, valorMin: valorMin ? Number(valorMin) : undefined, valorMax: valorMax ? Number(valorMax) : undefined, page, pageSize, sort }
    const run = async () => {
      try {
        let res
        try { res = await documentsService.listQuery(filters) } catch { res = await documentsService.list(filters) }
        if (!alive) return
        setItems(res.items); setTotal(res.total); setValorTotal(res.valorTotal ?? res.items.reduce((a,b)=>a+b.valor,0)); setSource(res.source ?? 'legacy')
      } catch (e: any) {
        if (!alive) return
        toast.error('Falha ao carregar documentos', e?.message || 'Tente novamente.')
        setItems([]); setTotal(0); setValorTotal(0)
      } finally { if (alive) setLoading(false) }
    }
    void run()
    return () => { alive = false }
  }, [selectedCompanyId, q, status, issueFrom, issueTo, serie, origem, valorMin, valorMax, page, pageSize, sort, types, toast])

  const allSelected = items.length > 0 && items.every(i => selected[`${i.documentType}:${i.chave}`])
  const selectedItems = items.filter(i => selected[`${i.documentType}:${i.chave}`])
  async function downloadZip() {
    if (!selectedCompanyId || selectedItems.length === 0) return
    try { await documentsService.downloadZip(selectedCompanyId, selectedItems.map(i => ({ document_type: i.documentType, document_key: i.chave }))); toast.success('ZIP gerado', `${selectedItems.length} item(ns).`) }
    catch (e: any) { toast.error('Falha ao gerar ZIP', e?.message || 'Tente novamente.') }
  }
  async function exportXlsx() {
    if (!selectedCompanyId || selectedItems.length === 0) return
    try { await documentsService.exportXlsx(selectedCompanyId, selectedItems.map(i => ({ document_type: i.documentType, document_key: i.chave }))); toast.success('Excel gerado', `${selectedItems.length} item(ns).`) }
    catch (e: any) { toast.error('Falha ao gerar Excel', e?.message || 'Tente novamente.') }
  }

  const advCount = [status, serie, origem, valorMin, valorMax, periodPreset === 'custom' ? (issueFrom||issueTo) : ''].filter(Boolean).length
  const chips: { label: string; clear: () => void }[] = []
  if (q) chips.push({ label: `Busca: ${q}`, clear: () => setQ('') })
  if (status) chips.push({ label: `Status: ${status}`, clear: () => setStatus('') })
  if (serie) chips.push({ label: `Série: ${serie}`, clear: () => setSerie('') })
  if (origem) chips.push({ label: `Origem: ${origem}`, clear: () => setOrigem('') })
  if (valorMin) chips.push({ label: `Valor >= ${valorMin}`, clear: () => setValorMin('') })
  if (valorMax) chips.push({ label: `Valor <= ${valorMax}`, clear: () => setValorMax('') })
  if (issueFrom) chips.push({ label: `De: ${issueFrom}`, clear: () => { setIssueFrom(''); setPeriodPreset('custom') } })
  if (issueTo) chips.push({ label: `Até: ${issueTo}`, clear: () => { setIssueTo(''); setPeriodPreset('custom') } })

  const columns = useMemo<Column<DocumentItem>[]>(() => [
    { key: 'sel', header: '', headerRender: () => (<input aria-label="Selecionar todos" type="checkbox" checked={allSelected} onChange={(e) => { const next: Record<string, boolean> = { ...selected }; for (const it of items) next[`${it.documentType}:${it.chave}`] = e.target.checked; setSelected(next) }} />), render: (r) => { const k = `${r.documentType}:${r.chave}`; return <input aria-label={`Selecionar ${r.numero || r.chave}`} type="checkbox" checked={!!selected[k]} onChange={(e) => setSelected(s => ({ ...s, [k]: e.target.checked }))} /> } },
    { key: 'tipo', header: 'Tipo', render: (r) => <span className="whitespace-nowrap">{r.tipoLabel}</span> },
    { key: 'numero', header: 'Número/Série', render: (r) => <span className="whitespace-nowrap">{r.numero || '-'}{r.serie ? ` / ${r.serie}` : ''}</span> },
    { key: 'chave', header: 'Chave', render: (r) => <span title={r.chave} className="font-mono text-xs">{shortKey(r.chave)}</span> },
    { key: 'emissao', header: 'Emissão', render: (r) => <span className="whitespace-nowrap">{fmtDate(r.emitidaEm)}</span> },
    { key: 'valor', header: 'Valor', render: (r) => <span className="whitespace-nowrap">{money(r.valor)}</span> },
    { key: 'situacao', header: 'Situação', render: (r) => <StatusBadge status={(r.situacao === 'cancelada' ? 'cancelada' : 'autorizada') as any} /> },
    { key: 'emitente', header: 'Emitente/Destinatário', render: (r) => (<div className="min-w-[220px]"><div className="truncate text-sm">{r.emitenteNome || r.emitenteCnpj || '-'}</div><div className="truncate text-xs text-[var(--ink-muted)]">{r.destinatarioNome || r.destinatarioCnpj || ''}</div></div>) },
  ], [allSelected, items, selected])

  const totalPages = Math.max(1, Math.ceil(total / pageSize))
  const canExport = selectedItems.length > 0
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">{title}</h1>
          <p className="text-sm text-[var(--ink-muted)]">{subtitle || 'Consulta e organização de documentos fiscais.'}</p>
          <p className="mt-1 text-xs text-[var(--ink-muted)]">Última consulta completa: {fmtDateTime(lastSync)}</p>
        </div>
        <div className="flex items-center gap-2">
          {source === 'document_index' && <span className="text-xs text-[var(--ink-muted)]">Fonte: índice</span>}
          {consultaHref && <Link to={consultaHref}><Button variant="secondary"><RefreshCw className="mr-2 h-4 w-4" />Consulta completa</Button></Link>}
        </div>
      </div>

      <Card>
        {/* Barra principal: busca + filtros (uma linha no desktop) */}
        <div className="flex flex-col gap-3 md:flex-row md:items-end">
          <div className="min-w-0 flex-1">
            <Input
              label="Busca"
              labelHidden
              icon={<Search className="h-4 w-4" />}
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Buscar por chave, número, nome ou CNPJ..."
              aria-label="Buscar documentos"
            />
          </div>
          <Button variant="secondary" onClick={() => setShowAdvanced(v=>!v)} aria-label="Abrir filtros avançados" className="h-10 shrink-0">
            <Filter className="mr-2 h-4 w-4" />Filtros{advCount > 0 ? ` · ${advCount}` : ''}
          </Button>
        </div>

        {/* Período de emissão */}
        <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
          <span className="text-[var(--ink-muted)]">Período de emissão:</span>
          {[{k:'30',l:'30 dias'},{k:'60',l:'60 dias'},{k:'90',l:'90 dias'},{k:'all',l:'Tudo'},{k:'custom',l:'Personalizado'}].map(p => (
            <button key={p.k} type="button" onClick={()=>setPeriodPreset(p.k)} className={`rounded-full border px-3 py-1 text-xs ${periodPreset===p.k ? 'bg-[var(--brand)] text-white border-transparent' : 'bg-transparent'}`}>{p.l}</button>
          ))}
          {periodPreset === 'custom' && (
            <div className="flex flex-wrap items-center gap-2">
              <input aria-label="Emissão de" type="date" className={selectCls} value={issueFrom} onChange={(e)=>setIssueFrom(e.target.value)} />
              <span className="text-[var(--ink-muted)]">até</span>
              <input aria-label="Emissão até" type="date" className={selectCls} value={issueTo} onChange={(e)=>setIssueTo(e.target.value)} />
            </div>
          )}
        </div>

        {/* Drawer simples (painel inline) de filtros avançados */}
        {showAdvanced && (
          <div className="mt-3 grid gap-3 border-t pt-3 sm:grid-cols-2 lg:grid-cols-5">
            <div>
              <label className="mb-1 block text-xs text-[var(--ink-muted)]">Status</label>
              <select aria-label="Status" className={`${selectCls} w-full`} value={status} onChange={(e) => setStatus(e.target.value)}>
                <option value="">Todos</option><option value="autorizada">Autorizada</option><option value="cancelada">Cancelada</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs text-[var(--ink-muted)]">Série</label>
              <input aria-label="Série" className={`${selectCls} w-full`} value={serie} onChange={(e)=>setSerie(e.target.value)} placeholder="Série" />
            </div>
            <div>
              <label className="mb-1 block text-xs text-[var(--ink-muted)]">Origem</label>
              <input aria-label="Origem" className={`${selectCls} w-full`} value={origem} onChange={(e)=>setOrigem(e.target.value)} placeholder="Origem" />
            </div>
            <div>
              <label className="mb-1 block text-xs text-[var(--ink-muted)]">Valor mín.</label>
              <input aria-label="Valor mínimo" type="number" className={`${selectCls} w-full`} value={valorMin} onChange={(e)=>setValorMin(e.target.value)} placeholder="0,00" />
            </div>
            <div>
              <label className="mb-1 block text-xs text-[var(--ink-muted)]">Valor máx.</label>
              <input aria-label="Valor máximo" type="number" className={`${selectCls} w-full`} value={valorMax} onChange={(e)=>setValorMax(e.target.value)} placeholder="0,00" />
            </div>
          </div>
        )}

        {chips.length > 0 && (
          <div className="mt-3 flex flex-wrap items-center gap-2 border-t pt-3">
            {chips.map((c,i)=>(<button key={i} type="button" onClick={c.clear} className="inline-flex items-center gap-1 rounded-full border px-2 py-1 text-xs">{c.label}<X className="h-3 w-3" /></button>))}
            <button type="button" onClick={() => { setQ(''); setStatus(''); setIssueFrom(''); setIssueTo(''); setSerie(''); setOrigem(''); setValorMin(''); setValorMax(''); setPeriodPreset('90'); setPage(1) }} className="text-xs underline">Limpar filtros</button>
          </div>
        )}
      </Card>

      <div className="flex flex-col gap-2 text-sm lg:flex-row lg:items-center lg:justify-between">
        <div className="text-[var(--ink-muted)]">{total} resultado(s) · Valor total: <span className="font-medium text-[var(--ink)]">{money(valorTotal)}</span>{selectedItems.length > 0 ? <span> · {selectedItems.length} selecionado(s)</span> : null}</div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="secondary" disabled={!canExport} onClick={() => void downloadZip()} title={canExport ? 'Baixar XMLs selecionados' : 'Selecione ao menos 1 documento'}><Download className="mr-2 h-4 w-4" />Baixar XML (ZIP)</Button>
          <Button variant="secondary" disabled={!canExport} onClick={() => void exportXlsx()} title={canExport ? 'Exportar selecionados' : 'Selecione ao menos 1 documento'}>Excel</Button>
          <label className="text-[var(--ink-muted)]" htmlFor="pageSize">Itens por página</label>
          <select id="pageSize" aria-label="Itens por página" className={`${selectCls} w-[88px]`} value={pageSize} onChange={(e) => setPageSize(Number(e.target.value))}>{[15,30,50].map(n => <option key={n} value={n}>{n}</option>)}</select>
          <label className="text-[var(--ink-muted)]" htmlFor="sort">Ordenação</label>
          <select id="sort" aria-label="Ordenação" className={`${selectCls} w-[180px]`} value={sort} onChange={(e) => setSort(e.target.value as any)}><option value="issue_desc">Emissão (mais recente)</option><option value="issue_asc">Emissão (mais antiga)</option></select>
        </div>
      </div>

      <Card className="overflow-hidden p-0">
        <Table<DocumentItem> columns={columns} data={items} rowKey={(r) => `${r.documentType}-${r.id}`} isLoading={loading} empty={<div className="p-6 text-sm text-[var(--ink-muted)]">Nenhum documento encontrado para os filtros selecionados.</div>} />
      </Card>

      <div className="flex items-center justify-between gap-2 text-sm">
        <div className="text-[var(--ink-muted)]">Página {page} de {totalPages}</div>
        <div className="flex gap-2">
          <Button variant="secondary" disabled={page <= 1 || loading} onClick={() => setPage(p => Math.max(1, p - 1))}>Anterior</Button>
          <Button variant="secondary" disabled={page >= totalPages || loading} onClick={() => setPage(p => Math.min(totalPages, p + 1))}>Próxima</Button>
        </div>
      </div>
    </div>
  )
}
