import { useCallback, useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  History,
  Search,
  Filter,
  Download,
  X,
  ChevronRight,
  Copy,
  Check,
  AlertCircle,
  User,
  Building2,
  FileText,
  Shield,
  LogIn,
  Settings,
  Info,
} from 'lucide-react'
import { Card, Button } from '@/design-system'
import { apiDownload } from '@/services/api.client'
import { historyService, type ActionHistoryItem, type HistoryFilters } from '@/services/history.service'

type Period = 'today' | '7d' | '30d' | 'custom'

const MODULE_LABELS: Record<string, string> = {
  perfis: 'Perfis',
  acesso: 'Acesso',
  historico: 'Histórico',
  licencas: 'Licenças',
  empresas: 'Empresas',
  certificados: 'Certificados',
  documentos: 'Documentos',
  sped: 'SPED',
  sistema: 'Sistema',
}

function moduleLabel(m: string) {
  return MODULE_LABELS[m] || m || 'Sistema'
}

function moduleIcon(module: string) {
  const m = (module || '').toLowerCase()
  if (m === 'perfis' || m === 'licencas') return User
  if (m === 'acesso') return LogIn
  if (m === 'empresas') return Building2
  if (m === 'certificados') return Shield
  if (m === 'documentos') return FileText
  if (m === 'sped') return Settings
  if (m === 'historico') return History
  return Info
}

function moduleColor(module: string) {
  const m = (module || '').toLowerCase()
  if (m === 'perfis' || m === 'licencas') return 'text-violet-600 bg-violet-500/10'
  if (m === 'acesso') return 'text-sky-600 bg-sky-500/10'
  if (m === 'empresas') return 'text-emerald-600 bg-emerald-500/10'
  if (m === 'certificados') return 'text-amber-600 bg-amber-500/10'
  if (m === 'documentos') return 'text-blue-600 bg-blue-500/10'
  if (m === 'sped') return 'text-slate-600 bg-slate-500/10'
  if (m === 'historico') return 'text-teal-600 bg-teal-500/10'
  return 'text-txt-secondary bg-hover'
}

function roleLabel(role: string) {
  const r = (role || '').toLowerCase()
  if (r === 'admin') return 'ADM'
  if (r === 'gestor') return 'Gestor'
  if (r === 'contador') return 'Contador'
  if (r === 'sistema') return 'Sistema'
  return role || 'Usuário'
}

function formatDateTime(iso: string) {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo' })
}


function relativeTime(iso: string) {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const diffMs = Date.now() - d.getTime()
  const diffMin = Math.floor(diffMs / 60000)
  if (diffMin < 1) return 'agora'
  if (diffMin < 60) return `há ${diffMin} min`
  const diffH = Math.floor(diffMin / 60)
  if (diffH < 24) return `há ${diffH} h`
  const diffD = Math.floor(diffH / 24)
  if (diffD === 1) return 'há 1 dia'
  if (diffD < 30) return `há ${diffD} dias`
  return formatDateTime(iso)
}

function dayKey(iso: string) {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return 'unknown'
  // day in Brasilia
  const parts = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Sao_Paulo', year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(d)
  const g = (t: string) => parts.find((p) => p.type === t)?.value || ''
  return `${g('year')}-${g('month')}-${g('day')}`
}

function dayLabel(key: string) {
  const today = dayKey(new Date().toISOString())
  const yesterday = dayKey(new Date(Date.now() - 86400000).toISOString())
  if (key === today) return 'Hoje'
  if (key === yesterday) return 'Ontem'
  const [y, m, d] = key.split('-')
  if (!y || !m || !d) return key
  return `${d}/${m}/${y}`
}

function groupByDay(items: ActionHistoryItem[]) {
  const groups: { key: string; label: string; items: ActionHistoryItem[] }[] = []
  for (const item of items) {
    const k = dayKey(item.created_at)
    const last = groups[groups.length - 1]
    if (!last || last.key !== k) groups.push({ key: k, label: dayLabel(k), items: [item] })
    else last.items.push(item)
  }
  return groups
}

function sentence(item: ActionHistoryItem) {
  // Prefer action_label which is already natural language
  const who = item.actor_role === 'sistema' ? 'Sistema' : `${item.actor_name} (${roleLabel(item.actor_role)})`
  // action_label may already include actor context; keep it clean
  if (item.action_label) {
    // if label already starts with actor name, don't duplicate
    const lower = item.action_label.toLowerCase()
    const nameLower = (item.actor_name || '').toLowerCase()
    if (nameLower && lower.startsWith(nameLower)) return item.action_label
    if (lower.startsWith('sistema')) return item.action_label
    return `${who} ${item.action_label.charAt(0).toLowerCase()}${item.action_label.slice(1)}`
  }
  return `${who} realizou uma ação`
}

function Skeleton() {
  return (
    <div className="space-y-3">
      {[1, 2, 3, 4].map((i) => (
        <div key={i} className="animate-pulse rounded-md border border-line bg-surface p-4">
          <div className="flex items-center gap-3">
            <div className="h-9 w-9 rounded-md bg-hover" />
            <div className="flex-1 space-y-2">
              <div className="h-3 w-3/4 rounded bg-hover" />
              <div className="h-3 w-24 rounded bg-hover" />
            </div>
          </div>
        </div>
      ))}
    </div>
  )
}

function DetailBlock({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div>
      <p className="text-[11px] font-semibold uppercase tracking-wide text-txt-muted">{title}</p>
      <div className="mt-1 text-sm text-txt-primary">{children}</div>
    </div>
  )
}

function CopyIp({ ip }: { ip: string }) {
  const [copied, setCopied] = useState(false)
  return (
    <div className="inline-flex items-center gap-2">
      <span className="font-mono text-sm">{ip}</span>
      <button
        type="button"
        className="inline-flex items-center gap-1 rounded-sm border border-line px-2 py-1 text-xs text-txt-secondary hover:bg-hover"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(ip)
            setCopied(true)
            setTimeout(() => setCopied(false), 1500)
          } catch {
            /* ignore */
          }
        }}
      >
        {copied ? <Check className="h-3 w-3" /> : <Copy className="h-3 w-3" />}
        {copied ? 'Copiado' : 'Copiar IP'}
      </button>
    </div>
  )
}

function DetailsPanel({ item, onClose }: { item: ActionHistoryItem; onClose: () => void }) {
  const details = item.details || {}
  const before = (details as any).before
  const after = (details as any).after
  const hasDiff = before && typeof before === 'object' && after && typeof after === 'object'
  const resumo = (details as any).resumo || (details as any).summary

  const changedKeys = hasDiff
    ? Array.from(new Set([...Object.keys(before), ...Object.keys(after)])).filter(
        (k) => JSON.stringify((before as any)[k]) !== JSON.stringify((after as any)[k]),
      )
    : []

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-start justify-between gap-3 border-b border-line px-4 py-3">
        <div>
          <p className="text-sm font-semibold text-txt-primary">Detalhes da ação</p>
          <p className="mt-0.5 text-xs text-txt-muted">{item.action_code}</p>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="rounded-sm p-1.5 text-txt-muted hover:bg-hover hover:text-txt-primary"
          aria-label="Fechar detalhes"
        >
          <X className="h-4 w-4" />
        </button>
      </div>
      <div className="flex-1 space-y-4 overflow-auto px-4 py-4">
        <DetailBlock title="Quem">
          <div className="space-y-0.5">
            <p className="font-medium">{item.actor_name} <span className="text-txt-muted font-normal">({roleLabel(item.actor_role)})</span></p>
            {item.actor_email && <p className="text-txt-secondary">{item.actor_email}</p>}
          </div>
        </DetailBlock>

        <DetailBlock title="O que">
          <div className="space-y-0.5">
            <p>{item.action_label}</p>
            <p className="text-txt-secondary">Módulo: {moduleLabel(item.module)}</p>
            {(item.target_name || item.target_type) && (
              <p className="text-txt-secondary">
                Alvo: {item.target_type ? `${item.target_type}` : ''}{item.target_name ? ` — ${item.target_name}` : ''}{item.target_id ? ` (${item.target_id})` : ''}
              </p>
            )}
            {(item.company_name) && (
              <p className="text-txt-secondary">Empresa: {item.company_name}</p>
            )}
          </div>
        </DetailBlock>

        <DetailBlock title="Quando">
          <p>{formatDateTime(item.created_at)}</p>
        </DetailBlock>

        <DetailBlock title="Resultado">
          <div className="flex items-center gap-2">
            <span className={`inline-flex rounded-full px-2 py-0.5 text-xs font-medium ${
              item.result === 'falha' ? 'bg-red-500/10 text-red-700' : item.result === 'alerta' ? 'bg-amber-500/10 text-amber-700' : 'bg-emerald-500/10 text-emerald-700'
            }`}>
              {item.result === 'falha' ? 'Falha' : item.result === 'alerta' ? 'Alerta' : 'Sucesso'}
            </span>
            <span className="text-txt-secondary text-xs">{item.origin === 'automatica' || item.origin === 'sistema' ? 'Automática' : 'Manual'}</span>
          </div>
          {item.result_reason && <p className="mt-1 text-txt-secondary">{item.result_reason}</p>}
        </DetailBlock>

        {item.ip_visible && item.ip_address && (
          <DetailBlock title="De onde">
            <CopyIp ip={item.ip_address} />
          </DetailBlock>
        )}

        {hasDiff && changedKeys.length > 0 && (
          <DetailBlock title="Antes → Depois">
            <div className="mt-2 overflow-hidden rounded-md border border-line">
              <div className="grid grid-cols-2 bg-hover/50 text-[11px] font-semibold uppercase tracking-wide text-txt-muted">
                <div className="px-3 py-2 border-r border-line">Antes</div>
                <div className="px-3 py-2">Depois</div>
              </div>
              {changedKeys.map((k) => (
                <div key={k} className="grid grid-cols-2 border-t border-line text-xs">
                  <div className="px-3 py-2 border-r border-line">
                    <p className="text-txt-muted mb-0.5">{k}</p>
                    <p className="break-words text-txt-primary">{formatVal((before as any)[k])}</p>
                  </div>
                  <div className="px-3 py-2 bg-amber-500/5">
                    <p className="text-txt-muted mb-0.5">{k}</p>
                    <p className="break-words text-txt-primary font-medium">{formatVal((after as any)[k])}</p>
                  </div>
                </div>
              ))}
            </div>
          </DetailBlock>
        )}

        {resumo && !hasDiff && (
          <DetailBlock title="Resumo">
            <pre className="mt-1 whitespace-pre-wrap rounded-md bg-hover/50 p-3 text-xs text-txt-secondary">{typeof resumo === 'string' ? resumo : JSON.stringify(resumo, null, 2)}</pre>
          </DetailBlock>
        )}

        {(() => {
          if (!item.details || hasDiff || resumo) return null
          const rest = Object.fromEntries(Object.entries(item.details).filter(([k]) => k !== 'filtros'))
          if (Object.keys(rest).length === 0) return null
          return (
            <DetailBlock title="Detalhes">
              <pre className="mt-1 whitespace-pre-wrap rounded-md bg-hover/50 p-3 text-xs text-txt-secondary">{JSON.stringify(rest, null, 2)}</pre>
            </DetailBlock>
          )
        })()}
      </div>
    </div>
  )
}

function formatVal(v: unknown): string {
  if (v === null || v === undefined) return '—'
  if (typeof v === 'boolean') return v ? 'Sim' : 'Não'
  if (typeof v === 'object') return JSON.stringify(v)
  return String(v)
}

export function HistoryPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const [items, setItems] = useState<ActionHistoryItem[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [loadingMore, setLoadingMore] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [selected, setSelected] = useState<ActionHistoryItem | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)

  const [period, setPeriod] = useState<Period>('7d')
  const [q, setQ] = useState('')
  const [qDraft, setQDraft] = useState('')
  const [showFilters, setShowFilters] = useState(false)
  const [resultFilter, setResultFilter] = useState('')
  const [moduleFilter, setModuleFilter] = useState('')
  const [actorFilter, setActorFilter] = useState('')
  const [companyFilter, setCompanyFilter] = useState('')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')

  const limit = 30

  const filters: HistoryFilters = useMemo(() => {
    const f: HistoryFilters = { period, q: q || undefined, limit, offset: 0 }
    if (period === 'custom') {
      if (dateFrom) f.date_from = new Date(dateFrom).toISOString()
      if (dateTo) {
        const d = new Date(dateTo)
        d.setHours(23, 59, 59, 999)
        f.date_to = d.toISOString()
      }
    }
    if (resultFilter) f.result = resultFilter
    if (moduleFilter) f.module = moduleFilter
    if (actorFilter) f.actor_user_id = actorFilter
    if (companyFilter) f.company_id = companyFilter
    return f
  }, [period, q, resultFilter, moduleFilter, actorFilter, companyFilter, dateFrom, dateTo])

  const load = useCallback(async (reset: boolean, currentOffset: number) => {
    if (reset) { setLoading(true); setError(null) } else { setLoadingMore(true) }
    try {
      const data = await historyService.list({ ...filters, offset: reset ? 0 : currentOffset })
      setItems((prev) => (reset ? data.items : [...prev, ...data.items]))
      setTotal(data.total)
    } catch (e: any) {
      setError(e?.message || 'Não foi possível carregar o histórico.')
      if (reset) setItems([])
    } finally {
      setLoading(false)
      setLoadingMore(false)
    }
  }, [filters])

  useEffect(() => { load(true, 0) }, [load])

  // deep link ?id=
  useEffect(() => {
    const id = searchParams.get('id')
    if (!id) return
    let cancelled = false
    setDetailLoading(true)
    historyService.get(id).then((item) => {
      if (!cancelled) { setSelected(item) }
    }).catch(() => { /* ignore */ }).finally(() => { if (!cancelled) setDetailLoading(false) })
    return () => { cancelled = true }
  }, [searchParams])

  const openDetail = async (item: ActionHistoryItem) => {
    setSelected(item)
    setSearchParams((prev) => { const n = new URLSearchParams(prev); n.set('id', item.id); return n }, { replace: true })
    // refresh detail (for ip visibility / freshest)
    try {
      const fresh = await historyService.get(item.id)
      setSelected(fresh)
    } catch { /* keep list item */ }
  }

  const closeDetail = () => {
    setSelected(null)
    setSearchParams((prev) => { const n = new URLSearchParams(prev); n.delete('id'); return n }, { replace: true })
  }

  const onSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    setQ(qDraft.trim())
  }

  const clearAll = () => {
    setPeriod('7d')
    setQ('')
    setQDraft('')
    setResultFilter('')
    setModuleFilter('')
    setActorFilter('')
    setCompanyFilter('')
    setDateFrom('')
    setDateTo('')
  }

  const activeChips: { key: string; label: string; clear: () => void }[] = []
  if (q) activeChips.push({ key: 'q', label: `Busca: ${q}`, clear: () => { setQ(''); setQDraft('') } })
  if (resultFilter) activeChips.push({ key: 'result', label: `Resultado: ${resultFilter}`, clear: () => setResultFilter('') })
  if (moduleFilter) activeChips.push({ key: 'module', label: `Categoria: ${moduleLabel(moduleFilter)}`, clear: () => setModuleFilter('') })
  if (actorFilter) { const a = items.find(i=>i.actor_user_id===actorFilter); activeChips.push({ key: 'actor', label: `Usuário: ${a?.actor_name || actorFilter}`, clear: () => setActorFilter('') }) }
  if (companyFilter) activeChips.push({ key: 'company', label: `Empresa filtrada`, clear: () => setCompanyFilter('') })
  if (period === 'custom' && (dateFrom || dateTo)) activeChips.push({ key: 'date', label: `Período personalizado`, clear: () => { setDateFrom(''); setDateTo(''); setPeriod('7d') } })

  const groups = useMemo(() => groupByDay(items), [items])
  const canLoadMore = items.length < total

  const handleExport = async () => {
    const params = new URLSearchParams()
    const f = { ...filters }
    delete (f as any).limit
    delete (f as any).offset
    Object.entries(f).forEach(([k, v]) => { if (v) params.set(k, String(v)) })
    const qs = params.toString()
    try {
      await apiDownload(`/history/actions/export.xlsx${qs ? `?${qs}` : ''}`, 'historico-acoes.xlsx')
    } catch (e: any) {
      setError(e?.message || 'Não foi possível exportar o histórico.')
    }
  }

  // distinct modules from loaded items for filter dropdown
  const moduleOptions = useMemo(() => {
    const s = new Set<string>()
    items.forEach((i) => { if (i.module) s.add(i.module) })
    ;['perfis','acesso','empresas','certificados','documentos','sped','historico','sistema'].forEach((m) => s.add(m))
    return Array.from(s)
  }, [items])

  const actorOptions = useMemo(() => {
    const map = new Map<string, string>()
    items.forEach((i) => { if (i.actor_user_id) map.set(i.actor_user_id, i.actor_name || i.actor_email || i.actor_user_id) })
    return Array.from(map.entries()).map(([id, name]) => ({ id, name }))
  }, [items])

  return (
    <div>
      <header className="mb-5 flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-center gap-3">
          <span className="flex h-9 w-9 items-center justify-center rounded-sm bg-accent-soft text-primary-fg">
            <History className="h-4 w-4" />
          </span>
          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-txt-primary">Histórico de Ações</h1>
            <p className="mt-1 text-sm text-txt-secondary">Acompanhe o que aconteceu no sistema, com clareza.</p>
          </div>
        </div>
        <Button variant="secondary" size="sm" onClick={handleExport} title="Exportar Excel (resumo)">
          <Download className="h-4 w-4" /> Exportar
        </Button>
      </header>

      <Card className="p-3 sm:p-4">
        {/* filtros */}
        <div className="flex flex-col gap-3 border-b border-line pb-3">
          <div className="flex flex-wrap items-center gap-2">
            {(['today', '7d', '30d', 'custom'] as Period[]).map((p) => {
              const label = p === 'today' ? 'Hoje' : p === '7d' ? '7 dias' : p === '30d' ? '30 dias' : 'Personalizado'
              const active = period === p
              return (
                <button
                  key={p}
                  type="button"
                  onClick={() => setPeriod(p)}
                  className={`rounded-full px-3 py-1.5 text-xs font-medium transition-colors ${active ? 'bg-accent text-accent-on' : 'bg-hover text-txt-secondary hover:text-txt-primary'}`}
                >
                  {label}
                </button>
              )
            })}

            <form onSubmit={onSearchSubmit} className="relative ml-auto flex w-full min-w-0 items-center sm:w-auto">
              <Search className="pointer-events-none absolute left-2.5 h-4 w-4 text-txt-muted" />
              <input
                value={qDraft}
                onChange={(e) => setQDraft(e.target.value)}
                placeholder="Buscar ação, pessoa, empresa..."
                className="h-9 w-full rounded-sm border border-line bg-surface py-1.5 pl-8 pr-3 text-sm text-txt-primary placeholder:text-txt-muted outline-none focus:border-accent sm:w-72"
              />
            </form>

            <button
              type="button"
              onClick={() => setShowFilters((v) => !v)}
              className={`inline-flex items-center gap-1.5 rounded-sm border px-3 py-1.5 text-xs font-medium ${showFilters ? 'border-accent text-accent' : 'border-line text-txt-secondary hover:bg-hover'}`}
            >
              <Filter className="h-3.5 w-3.5" /> Filtros
            </button>
          </div>

          {period === 'custom' && (
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <label className="text-txt-secondary">De</label>
              <input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} className="h-9 rounded-sm border border-line bg-surface px-2 text-sm text-txt-primary" />
              <label className="text-txt-secondary">até</label>
              <input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} className="h-9 rounded-sm border border-line bg-surface px-2 text-sm text-txt-primary" />
            </div>
          )}

          {showFilters && (
            <div className="grid gap-3 rounded-md border border-line bg-hover/30 p-3 sm:grid-cols-3">
              <label className="block">
                <span className="mb-1 block text-xs font-medium text-txt-secondary">Categoria</span>
                <select value={moduleFilter} onChange={(e) => setModuleFilter(e.target.value)} className="h-9 w-full rounded-sm border border-line bg-surface px-2 text-sm text-txt-primary">
                  <option value="">Todas</option>
                  {moduleOptions.map((m) => <option key={m} value={m}>{moduleLabel(m)}</option>)}
                </select>
              </label>
              <label className="block">
                <span className="mb-1 block text-xs font-medium text-txt-secondary">Usuário</span>
                <select value={actorFilter} onChange={(e) => setActorFilter(e.target.value)} className="h-9 w-full rounded-sm border border-line bg-surface px-2 text-sm text-txt-primary">
                  <option value="">Todos</option>
                  {actorOptions.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
                </select>
              </label>
              <label className="block">
                <span className="mb-1 block text-xs font-medium text-txt-secondary">Resultado</span>
                <select value={resultFilter} onChange={(e) => setResultFilter(e.target.value)} className="h-9 w-full rounded-sm border border-line bg-surface px-2 text-sm text-txt-primary">
                  <option value="">Todos</option>
                  <option value="sucesso">Sucesso</option>
                  <option value="falha">Falha</option>
                  <option value="alerta">Alerta</option>
                </select>
              </label>
              <label className="block">
                <span className="mb-1 block text-xs font-medium text-txt-secondary">Empresa (ID)</span>
                <input value={companyFilter} onChange={(e) => setCompanyFilter(e.target.value)} placeholder="ID da empresa" className="h-9 w-full rounded-sm border border-line bg-surface px-2 text-sm text-txt-primary placeholder:text-txt-muted" />
              </label>
            </div>
          )}

          {activeChips.length > 0 && (
            <div className="flex flex-wrap items-center gap-2">
              {activeChips.map((c) => (
                <span key={c.key} className="inline-flex items-center gap-1 rounded-full bg-accent-soft px-2.5 py-1 text-xs text-txt-primary">
                  {c.label}
                  <button type="button" onClick={c.clear} className="rounded-full p-0.5 hover:bg-hover" aria-label={`Remover filtro ${c.label}`}>
                    <X className="h-3 w-3" />
                  </button>
                </span>
              ))}
              <button type="button" onClick={clearAll} className="text-xs font-medium text-accent hover:underline">Limpar tudo</button>
            </div>
          )}
        </div>

        {error && (
          <div className="mt-3 flex items-center gap-2 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700 dark:border-red-900/40 dark:bg-red-950/20 dark:text-red-300">
            <AlertCircle className="h-4 w-4 flex-none" />
            <span>{error}</span>
          </div>
        )}

        <div className="mt-4 grid gap-4 lg:grid-cols-[minmax(0,1fr)_360px]">
          <div className="min-w-0">
            {loading ? (
              <Skeleton />
            ) : items.length === 0 ? (
              <div className="py-12 text-center">
                <p className="text-sm font-medium text-txt-primary">Nenhuma ação neste período</p>
                <p className="mt-1 text-sm text-txt-secondary">Tente mudar os filtros ou o período para ver outros registros.</p>
              </div>
            ) : (
              <div className="space-y-5">
                {groups.map((g) => (
                  <div key={g.key}>
                    <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-txt-muted">{g.label}</p>
                    <div className="space-y-2">
                      {g.items.map((item) => {
                        const Icon = moduleIcon(item.module)
                        const color = moduleColor(item.module)
                        const isSelected = selected?.id === item.id
                        const isSystem = item.actor_role === 'sistema'
                        return (
                          <button
                            key={item.id}
                            type="button"
                            onClick={() => openDetail(item)}
                            className={`flex w-full items-start gap-3 rounded-md border p-3 text-left transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/40 ${isSelected ? 'border-accent bg-accent-soft/30' : 'border-line bg-surface hover:bg-hover/40'} ${isSystem ? 'bg-slate-50/50 dark:bg-slate-900/10' : ''}`}
                          >
                            <span className={`mt-0.5 flex h-9 w-9 flex-none items-center justify-center rounded-md ${color}`}>
                              <Icon className="h-4 w-4" />
                            </span>
                            <div className="min-w-0 flex-1">
                              <div className="flex flex-wrap items-center gap-2">
                                <p className="text-sm text-txt-primary break-words">{sentence(item)}</p>
                                {isSystem && (
                                  <span className="inline-flex rounded-full bg-slate-200/70 px-2 py-0.5 text-[10px] font-medium text-slate-700 dark:bg-slate-700/40 dark:text-slate-200">Sistema</span>
                                )}
                                {item.result === 'falha' && (
                                  <span className="inline-flex rounded-full bg-red-500/10 px-2 py-0.5 text-[10px] font-medium text-red-700">Falha</span>
                                )}
                                {item.result === 'alerta' && (
                                  <span className="inline-flex rounded-full bg-amber-500/10 px-2 py-0.5 text-[10px] font-medium text-amber-700">Alerta</span>
                                )}
                              </div>
                              <div className="mt-1 flex items-center gap-2 text-xs text-txt-muted">
                                <span title={formatDateTime(item.created_at)}>{relativeTime(item.created_at)}</span>
                                <span aria-hidden="true">•</span>
                                <span>{moduleLabel(item.module)}</span>
                              </div>
                            </div>
                            <ChevronRight className="mt-2 h-4 w-4 flex-none text-txt-muted" />
                          </button>
                        )
                      })}
                    </div>
                  </div>
                ))}

                {canLoadMore && (
                  <div className="flex justify-center pt-2">
                    <Button variant="secondary" size="sm" onClick={() => load(false, items.length)} disabled={loadingMore}>
                      {loadingMore ? 'Carregando...' : 'Carregar mais'}
                    </Button>
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Painel de detalhes (desktop lateral / mobile abaixo) */}
          <div className={`min-w-0 ${selected ? '' : 'hidden lg:block'}`}>
            <div className="lg:sticky lg:top-4 rounded-md border border-line bg-surface min-h-[180px]">
              {selected ? (
                <DetailsPanel item={selected} onClose={closeDetail} />
              ) : (
                <div className="flex h-full min-h-[180px] items-center justify-center p-6 text-center">
                  <div>
                    <p className="text-sm font-medium text-txt-primary">Selecione um registro</p>
                    <p className="mt-1 text-sm text-txt-secondary">Clique em uma ação para ver os detalhes.</p>
                  </div>
                </div>
              )}
              {detailLoading && !selected && (
                <div className="p-4 text-sm text-txt-secondary">Carregando detalhes...</div>
              )}
            </div>
          </div>
        </div>
      </Card>
    </div>
  )
}
