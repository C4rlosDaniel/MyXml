import {
  AlertTriangle,
  Building2,
  CheckCircle2,
  Clock3,
  Download,
  FileText,
  Receipt,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, Card, Skeleton, StatusBadge, Table, useToast, type Column } from '@/design-system'
import { useAuth } from '@/features/auth/AuthProvider'
import { useCompany } from '@/features/empresas/CompanyProvider'
import { useCountUp } from '@/hooks/useCountUp'
import { formatCurrency, formatDate } from '@/lib/masks'
import { canAccess } from '@/lib/permissions'
import { cadastrosService } from '@/services/cadastros.service'
import { nfeService } from '@/services/nfe.service'
import { documentsService, type DocumentItem } from '@/services/documents.service'
import type { DocumentType } from '@/services/tags.service'
import { syncService } from '@/services/sync.service'

interface CertificateInfo {
  cadastrado: boolean
  cnpj?: string
  razaoSocial?: string
  validade?: string
  titular?: string
}

interface SyncInfo {
  lastFullSyncAt: string | null
  status: string | null
}

export type CardState = 'loading' | 'loaded' | 'error'

const TIPOS: Array<{ key: DocumentType; label: string; icon: typeof FileText }> = [
  { key: 'nfe_recebida', label: 'NF-e recebida', icon: FileText },
  { key: 'nfe_emitida', label: 'NF-e emitida', icon: FileText },
  { key: 'nfce', label: 'NFC-e', icon: Receipt },
  { key: 'nfse', label: 'NFS-e', icon: Receipt },
]

export function StatCard({
  label,
  value,
  hint,
  icon: Icon,
  tone = 'default',
  state = 'loaded',
  onRetry,
}: {
  label: string
  value: string
  hint?: string
  icon: typeof FileText
  tone?: 'default' | 'success' | 'warning'
  state?: CardState
  onRetry?: () => void
}) {
  const color = tone === 'success' ? 'text-success-fg' : tone === 'warning' ? 'text-warning-fg' : 'text-primary-fg'
  const carregando = state === 'loading'
  const erro = state === 'error'
  return (
    <Card className="p-5" aria-busy={carregando}>
      <div className="flex items-start justify-between gap-3">
        <span className="text-xs font-medium text-txt-secondary">{label}</span>
        <span className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-sm bg-subtle ${color}`}>
          <Icon className="h-4 w-4" />
        </span>
      </div>
      {carregando ? (
        <div className="mt-3 space-y-2">
          <Skeleton className="h-8 w-24 motion-reduce:animate-none" />
          <Skeleton className="h-4 w-32 motion-reduce:animate-none" />
        </div>
      ) : erro ? (
        <div className="mt-3 space-y-1" role="alert">
          <p className="text-sm font-medium text-txt-primary">Não foi possível carregar</p>
          {onRetry && (
            <button type="button" onClick={onRetry} className="focus-ring inline-flex items-center gap-1 rounded-sm text-xs font-medium underline">
              <RefreshCw className="h-3 w-3" aria-hidden="true" /> Tentar novamente
            </button>
          )}
        </div>
      ) : (
        <>
          <p className="tabular mt-3 min-h-8 text-2xl font-semibold tracking-tight text-txt-primary">{value}</p>
          {hint && <p className="mt-1 min-h-4 text-xs text-txt-muted">{hint}</p>}
        </>
      )}
    </Card>
  )
}

function normalizeStatus(s: string) {
  const v = (s || '').toLowerCase()
  if (v.includes('cancel')) return 'cancelada'
  if (v.includes('rejeit') || v.includes('deneg')) return 'rejeitada'
  if (v.includes('autor') || v.includes('conclu') || v.includes('emitid')) return 'autorizada'
  if (v.includes('pend') || v.includes('rascun') || v.includes('enviad') || v.includes('process')) return 'enviada'
  return v || 'enviada'
}

function diasParaVencer(validade?: string | null): number | null {
  if (!validade) return null
  const v = new Date(validade)
  if (Number.isNaN(v.getTime())) return null
  return Math.ceil((v.getTime() - Date.now()) / (24 * 60 * 60 * 1000))
}

export function DashboardPage() {
  const navigate = useNavigate()
  const { profile } = useAuth()
  const { success } = useToast()
  const { selectedCompany, selectedCompanyId, loading: companiesLoading } = useCompany()
  const welcomeChecked = useRef(false)

  // Boas-vindas exibidas apenas no dashboard, após o aceite dos termos e a
  // validação da licença. O aviso é consumido uma única vez por sessão de login.
  useEffect(() => {
    if (welcomeChecked.current) return
    welcomeChecked.current = true
    try {
      if (sessionStorage.getItem('myxml-welcome-pending')) {
        sessionStorage.removeItem('myxml-welcome-pending')
        success('Bem-vindo de volta!', 'Acesso liberado ao painel MyXml.')
      }
    } catch {
      // Sem sessionStorage: não exibe o aviso.
    }
  }, [success])
  const allowedDocumentTypes = useMemo<DocumentType[]>(() => {
    if (!profile || profile.role !== 'contador' || profile.permissions == null) {
      return TIPOS.map((item) => item.key)
    }
    const permissions = profile.permissions
    const types: DocumentType[] = []
    if (permissions.documentos_nfce) types.push('nfce')
    if (permissions.documentos_nfe) types.push('nfe_recebida', 'nfe_emitida')
    if (permissions.documentos_nfse) types.push('nfse')
    return types
  }, [profile])
  const canSeeDocuments =
    allowedDocumentTypes.length > 0 ||
    (profile?.role === 'contador' && Boolean(profile.permissions?.notas))
  const canSeeCertificate = canAccess(profile, 'empresas')
  const canSeeSync = canAccess(profile, 'configuracoes')
  const canSeeGlobalSearch = canAccess(profile, 'notas')
  const canCheckCertificate = canAccess(profile, 'baixar_nfe_recebida')
  const [docs, setDocs] = useState<DocumentItem[]>([])
  const [total, setTotal] = useState(0)
  const [summaryValor, setSummaryValor] = useState(0)
  const [summaryByType, setSummaryByType] = useState<Record<DocumentType, number>>({ nfe_recebida: 0, nfe_emitida: 0, nfce: 0, nfse: 0 })
  const [summaryByStatus, setSummaryByStatus] = useState<Record<string, number>>({})
  const [loading, setLoading] = useState(true)
  const [certInfo, setCertInfo] = useState<CertificateInfo | null>(null)
  const [syncInfo, setSyncInfo] = useState<Partial<Record<DocumentType, SyncInfo>>>({})
  const [syncLoading, setSyncLoading] = useState(true)
  const [autoSync, setAutoSync] = useState(false)
  const [certCheck, setCertCheck] = useState<Awaited<ReturnType<typeof nfeService.certificateCheck>> | null>(null)
  const [checkingCert, setCheckingCert] = useState(false)
  const [totalState, setTotalState] = useState<CardState>('loading')
  const [valorState, setValorState] = useState<CardState>('loading')
  const [autoSyncState, setAutoSyncState] = useState<CardState>('loading')
  const [certificateState, setCertificateState] = useState<CardState>('loading')
  const [reloadVersion, setReloadVersion] = useState(0)
  const retry = () => setReloadVersion((v) => v + 1)

  useEffect(() => {
    let ativo = true
    const empresa = selectedCompanyId
    setDocs([])
    setTotal(0)
    setSummaryValor(0)
    setSummaryByType({ nfe_recebida: 0, nfe_emitida: 0, nfce: 0, nfse: 0 })
    setSummaryByStatus({})
    setCertInfo(null)
    setSyncInfo({})
    setAutoSync(false)
    setCertCheck(null)
    setSyncLoading(true)

    if (!empresa) {
      setLoading(false)
      setTotalState('loaded')
      setValorState('loaded')
      setAutoSyncState('loaded')
      setCertificateState('loaded')
      setSyncLoading(false)
      return
    }

    // Cada card controla carregamento/erro; dados são sempre filtrados pela empresa selecionada.
    setLoading(true)
    setTotalState('loading')
    setValorState('loading')
    setAutoSyncState('loading')
    setCertificateState('loading')

    async function carregarBuscaAutomatica() {
      if (!canSeeSync) {
        setAutoSync(false)
        setAutoSyncState('loaded')
        return
      }
      try {
        const authorized = await syncService.listAuthorizedCertificates().catch(() => [])
        if (!ativo) return
        const hasAuthorizedForCompany = (authorized || []).some((c: any) => String(c.companyId || c.company_id || '') === String(empresa))
        setAutoSync(hasAuthorizedForCompany)
        setAutoSyncState('loaded')
      } catch {
        if (!ativo) return
        setAutoSync(false)
        setAutoSyncState('error')
      }
    }

    async function carregarCertificado() {
      if (!canSeeCertificate) {
        setCertInfo(null)
        setCertificateState('loaded')
        return
      }
      try {
        const status = await cadastrosService.getCertificateStatus(empresa!)
        if (!ativo) return
        setCertInfo(status)
        setCertificateState('loaded')
      } catch {
        if (!ativo) return
        setCertInfo(null)
        setCertificateState('error')
      }
    }

    async function carregarDocumentos() {
      if (!canSeeDocuments) {
        setDocs([])
        setTotal(0)
        setTotalState('loaded')
        setValorState('loaded')
        setLoading(false)
        return
      }
      try {
        // Usa resumo local do sistema (document_index/tabelas locais). Sem consulta SEFAZ.
        const types = allowedDocumentTypes.length ? allowedDocumentTypes : undefined
        const summary = await documentsService.dashboardSummary(empresa!, types)
        if (!ativo) return
        setDocs(summary.recent || [])
        setTotal(Number(summary.total) || 0)
        setSummaryValor(Number(summary.valorTotal) || 0)
        setSummaryByType((summary.byType || {}) as Record<DocumentType, number>)
        setSummaryByStatus(summary.byStatus || {})
        setTotalState('loaded')
        setValorState('loaded')
      } catch {
        if (!ativo) return
        setDocs([])
        setTotal(0)
        setSummaryValor(0)
        setSummaryByType({ nfe_recebida: 0, nfe_emitida: 0, nfce: 0, nfse: 0 })
        setSummaryByStatus({})
        setTotalState('error')
        setValorState('error')
      } finally {
        if (ativo) setLoading(false)
      }
    }

    async function carregarSincronizacoes() {
      const tipos = TIPOS.filter((t) => allowedDocumentTypes.includes(t.key))
      if (tipos.length === 0) {
        if (ativo) {
          setSyncInfo({})
          setSyncLoading(false)
        }
        return
      }
      try {
        const syncs = await documentsService.getSyncStates(empresa!, tipos.map((t) => t.key))
        if (!ativo) return
        const map: Partial<Record<DocumentType, SyncInfo>> = {}
        for (const row of syncs as any[]) {
          const key = String(row.document_type || row.documentType) as DocumentType
          map[key] = { lastFullSyncAt: row.last_full_sync_at ?? row.lastFullSyncAt ?? null, status: row.last_full_sync_status ?? row.status ?? null }
        }
        setSyncInfo(map)
      } catch {
        if (ativo) setSyncInfo({})
      } finally {
        if (ativo) setSyncLoading(false)
      }
    }

    void Promise.all([carregarBuscaAutomatica(), carregarCertificado(), carregarDocumentos(), carregarSincronizacoes()])
    return () => { ativo = false }
  }, [
    selectedCompanyId,
    reloadVersion,
    allowedDocumentTypes,
    canSeeDocuments,
    canSeeCertificate,
    canSeeSync,
  ])

  async function verificarCertificado() {
    if (!selectedCompanyId) return
    setCheckingCert(true)
    try {
      const r = await nfeService.certificateCheck(selectedCompanyId)
      setCertCheck(r)
    } catch {
      setCertCheck(null)
    } finally {
      setCheckingCert(false)
    }
  }

  const valorTotal = summaryValor

  const typeCounts = useMemo(() => {
    const counts = { nfe_recebida: 0, nfe_emitida: 0, nfce: 0, nfse: 0 } as Record<DocumentType, number>
    for (const k of Object.keys(counts) as DocumentType[]) counts[k] = Number(summaryByType[k] || 0)
    return counts
  }, [summaryByType])

  const situacaoCounts = summaryByStatus

  const dias = diasParaVencer(certInfo?.validade)
  const certVencido = dias !== null && dias < 0
  const certProximo = dias !== null && dias >= 0 && dias <= 30

  const animatedTotal = useCountUp(total)

  const columns: Column<DocumentItem>[] = [
    { key: 'tipo', header: 'Tipo', render: (row) => <span className="font-medium text-txt-primary">{row.tipoLabel || row.documentType}</span> },
    { key: 'numero', header: 'Numero', render: (row) => <span className="tabular font-medium text-txt-primary">{row.numero || '—'}</span> },
    { key: 'nome', header: 'Emitente/Destinatario', render: (row) => <span className="truncate">{row.emitenteNome || row.destinatarioNome || '—'}</span> },
    {
      key: 'valor', header: 'Valor',
      render: (row) => <span className="tabular text-right font-medium">{formatCurrency(row.valor)}</span>,
      headerClassName: 'text-right', cellClassName: 'text-right',
    },
    { key: 'status', header: 'Situação', render: (row) => <StatusBadge status={normalizeStatus(row.situacao) as any} /> },
    { key: 'emissao', header: 'Emissão', render: (row) => <span className="tabular">{row.emitidaEm ? formatDate(row.emitidaEm, true) : '—'}</span> },
  ]

  if (companiesLoading && !selectedCompany) {
    return (
      <div aria-busy="true">
        <header className="mb-6">
          <h1 className="text-2xl font-semibold tracking-tight text-txt-primary">Visão Geral</h1>
          <p className="mt-1 text-sm text-txt-secondary">Carregando empresas acessíveis...</p>
        </header>
        <Card className="min-h-[320px] p-8">
          <div className="mx-auto max-w-xl space-y-4">
            <Skeleton className="mx-auto h-14 w-14 rounded-full" />
            <Skeleton className="mx-auto h-5 w-56" />
            <Skeleton className="mx-auto h-4 w-80 max-w-full" />
            <Skeleton className="mx-auto h-10 w-36" />
          </div>
        </Card>
      </div>
    )
  }

  if (!selectedCompany) {
    return (
      <div>
        <header className="mb-6">
          <h1 className="text-2xl font-semibold tracking-tight text-txt-primary">Visão Geral</h1>
          <p className="mt-1 text-sm text-txt-secondary">Selecione uma empresa para ver os dados.</p>
        </header>
        <Card className="flex min-h-[320px] flex-col items-center justify-center p-8 text-center">
          <div className="flex h-14 w-14 items-center justify-center rounded-full bg-accent-soft text-primary-fg">
            <Building2 className="h-6 w-6" />
          </div>
          <p className="mt-4 text-sm font-semibold text-txt-primary">Nenhuma empresa selecionada</p>
          <p className="mt-1 max-w-sm text-sm text-txt-secondary">
            Cadastre uma empresa com certificado digital para comecar a baixar e acompanhar documentos.
          </p>
          <Button className="mt-5" onClick={() => navigate('/empresas')}>Cadastrar empresa</Button>
        </Card>
      </div>
    )
  }

  return (
    <div>
      <header className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-txt-primary">Visão Geral</h1>
          <p className="mt-1 text-sm text-txt-secondary">
            {loading ? (
              'Atualizando dados reais da empresa...'
            ) : (
              <>
                Resumo de <strong className="font-semibold text-txt-primary">{selectedCompany.nomeExibicao || selectedCompany.razaoSocial}</strong> · {selectedCompany.cnpj || certInfo?.cnpj || '—'}
              </>
            )}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="secondary" onClick={() => navigate('/configuracoes')}>
            <RefreshCw className="h-4 w-4" /> Atualizar / Configurar
          </Button>
          <Button onClick={() => navigate('/documentos/nfe')}>
            <Download className="h-4 w-4" /> Ver documentos
          </Button>
        </div>
      </header>

      <section aria-label="Indicadores" aria-live="polite" className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Documentos no sistema"
          value={Math.round(animatedTotal).toLocaleString('pt-BR')}
          hint="Total real carregado"
          icon={FileText}
          state={totalState}
          onRetry={retry}
        />
        <StatCard
          label="Valor total"
          value={formatCurrency(valorTotal)}
          hint="Soma dos documentos carregados"
          icon={CheckCircle2}
          state={valorState}
          onRetry={retry}
        />
        <StatCard
          label="Busca automatica"
          value={autoSync ? 'Ativa' : 'Inativa'}
          hint={autoSync ? 'Consultas automaticas de 12 em 12h' : 'Ative em Configuracoes'}
          icon={RefreshCw}
          tone={autoSync ? 'success' : 'warning'}
          state={autoSyncState}
          onRetry={retry}
        />
        <StatCard
          label="Certificado A1"
          value={certInfo?.cadastrado ? (certVencido ? 'Vencido' : 'Ativo') : 'Não cadastrado'}
          hint={dias !== null ? `Vence em ${dias} dia(s)` : certInfo?.cadastrado ? 'Validade não informada' : 'Cadastre em Cadastros'}
          icon={ShieldCheck}
          tone={!certInfo?.cadastrado || certVencido ? 'warning' : certProximo ? 'warning' : 'success'}
          state={certificateState}
          onRetry={retry}
        />
      </section>

      {certificateState === 'loaded' && (certVencido || certProximo) && (
        <div className="mt-4 flex items-start gap-3 rounded-sm border border-warning-border bg-warning-soft p-4 text-sm text-warning-fg">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <div>
            <p className="font-semibold">Certificado digital A1</p>
            <p className="mt-1 text-xs">
              {certVencido
                ? 'O certificado esta vencido. Atualize o certificado em Cadastros > Empresas para continuar consultando.'
                : 'O certificado vence em breve. Atualize o certificado em Cadastros > Empresas para não perder as consultas.'}
            </p>
          </div>
        </div>
      )}

      <section className="mt-6 grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="p-5 lg:col-span-2">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold text-txt-primary">Ultimos documentos</h2>
              <p className="mt-0.5 text-xs text-txt-muted">Movimentacao real mais recente desta empresa</p>
            </div>
            {canSeeGlobalSearch && (
              <Button variant="ghost" size="sm" onClick={() => navigate('/notas')}>Ver todos</Button>
            )}
          </div>
          <Table
            columns={columns}
            data={docs.slice(0, 8)}
            isLoading={loading}
            rowKey={(row) => `${row.documentType}-${row.id}`}
            empty={
              <div className="rounded-sm border border-dashed border-line p-10 text-center">
                <FileText className="mx-auto h-8 w-8 text-txt-muted" />
                <p className="mt-3 text-sm font-medium text-txt-primary">Nenhum documento desta empresa</p>
                <p className="mt-1 text-xs text-txt-muted">Autorize a busca automatica ou faça uma consulta para popular o dashboard.</p>
              </div>
            }
          />
        </Card>

        <Card className="p-5">
          <h2 className="text-sm font-semibold text-txt-primary">Empresa do certificado</h2>
          <p className="mt-0.5 text-xs text-txt-muted">Dados reais vinculados ao certificado A1.</p>
          <dl className="mt-4 space-y-2 text-sm text-txt-secondary">
            <div className="flex justify-between gap-2"><dt>Nome de exibição</dt><dd className="truncate pl-2 font-medium text-txt-primary">{selectedCompany.nomeExibicao || '—'}</dd></div>
            <div className="flex justify-between gap-2"><dt>Razão social</dt><dd className="truncate pl-2 font-medium text-txt-primary">{certInfo?.razaoSocial || selectedCompany.razaoSocial || '—'}</dd></div>
            <div className="flex justify-between gap-2"><dt>CNPJ</dt><dd className="font-medium text-txt-primary">{certInfo?.cnpj || selectedCompany.cnpj || '—'}</dd></div>
            <div className="flex justify-between gap-2"><dt>Titular</dt><dd className="truncate pl-2 font-medium text-txt-primary">{certInfo?.titular || '—'}</dd></div>
            <div className="flex justify-between gap-2"><dt>Validade</dt><dd className="font-medium text-txt-primary">{certInfo?.validade ? formatDate(certInfo.validade) : selectedCompany.certValidade ? formatDate(selectedCompany.certValidade) : '—'}</dd></div>
            <div className="flex justify-between gap-2"><dt>Ambiente</dt><dd className="font-medium text-txt-primary">{certCheck?.ambienteDetectado || '—'}</dd></div>
            <div className="flex justify-between gap-2"><dt>NF-e emitida/recebida</dt><dd className={`font-medium ${certCheck?.podeConsultar ? 'text-success-fg' : 'text-warning-fg'}`}>{certCheck ? (certCheck.podeConsultar ? 'Disponível' : 'Indisponível') : '—'}</dd></div>
          </dl>
          {certCheck?.mensagemSefaz && (
            <p className="mt-2 break-words text-[11px] text-txt-muted" title={certCheck.mensagemSefaz}>SEFAZ: {certCheck.mensagemSefaz.slice(0, 120)}</p>
          )}
          {canCheckCertificate && (
            <Button size="sm" variant="secondary" className="mt-4 w-full" onClick={verificarCertificado} loading={checkingCert}>
              <ShieldCheck className="h-4 w-4" /> Verificar certificado para NF-e
            </Button>
          )}
        </Card>
      </section>

      <section className="mt-6 grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card className="p-5">
          <h2 className="text-sm font-semibold text-txt-primary">Documentos por tipo</h2>
          <p className="mt-0.5 text-xs text-txt-muted">Contagem real no sistema.</p>
          <div className="mt-4 space-y-3">
            {TIPOS.map((t) => {
              const count = typeCounts[t.key] || 0
              const pct = total > 0 ? Math.round((count / total) * 100) : 0
              const Icon = t.icon
              return (
                <div key={t.key}>
                  <div className="flex items-center justify-between gap-2 text-sm">
                    <span className="flex items-center gap-2 text-txt-secondary"><Icon className="h-3.5 w-3.5" />{t.label}</span>
                    <span className="tabular font-medium text-txt-primary">{count.toLocaleString('pt-BR')} <span className="text-xs font-normal text-txt-muted">({pct}%)</span></span>
                  </div>
                  <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-subtle">
                    <div className="h-full rounded-full bg-accent" style={{ width: `${pct}%` }} />
                  </div>
                </div>
              )
            })}
          </div>
        </Card>

        <Card className="p-5">
          <h2 className="text-sm font-semibold text-txt-primary">Ultima consulta completa</h2>
          <p className="mt-0.5 text-xs text-txt-muted">Atualizacao de cada tipo de documento.</p>
          <dl className="mt-4 space-y-2 text-sm text-txt-secondary">
            {TIPOS.map((t) => {
              const info = syncInfo[t.key]
              return (
                <div key={t.key} className="flex flex-wrap justify-between gap-2 border-b border-line py-1.5 last:border-0">
                  <dt>{t.label}</dt>
                  <dd className="flex items-center gap-1.5 font-medium text-txt-primary">
                    {info?.lastFullSyncAt ? (
                      <><CheckCircle2 className="h-3.5 w-3.5 text-success-fg" />{formatDate(info.lastFullSyncAt, true)}</>
                    ) : syncLoading ? (
                      <><RefreshCw className="h-3.5 w-3.5 animate-spin text-txt-muted" /><span className="text-txt-muted">Carregando...</span></>
                    ) : (
                      <><Clock3 className="h-3.5 w-3.5 text-txt-muted" />Nunca</>
                    )}
                  </dd>
                </div>
              )
            })}
          </dl>
        </Card>
      </section>

      <section className="mt-6">
        <Card className="p-5">
          <h2 className="text-sm font-semibold text-txt-primary">Situacao dos documentos</h2>
          <p className="mt-0.5 text-xs text-txt-muted">Distribuicao real das notas carregadas.</p>
          <div className="mt-4 flex flex-wrap gap-3">
            {Object.entries(situacaoCounts).length === 0 ? (
              <p className="text-xs text-txt-muted">Sem dados de situacao.</p>
            ) : (
              Object.entries(situacaoCounts)
                .sort((a, b) => b[1] - a[1])
                .map(([situacao, count]) => (
                  <div key={situacao} className="min-w-[140px] rounded-sm border border-line p-3">
                    <StatusBadge status={situacao as any} />
                    <p className="tabular mt-2 text-lg font-semibold text-txt-primary">{count.toLocaleString('pt-BR')}</p>
                  </div>
                ))
            )}
          </div>
        </Card>
      </section>
    </div>
  )
}
