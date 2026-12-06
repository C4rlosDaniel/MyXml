import {
  ArrowDownRight,
  ArrowUpRight,
  Building2,
  CheckCircle2,
  Clock3,
  Download,
  FileText,
  XCircle,
} from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, Card, StatusBadge, Table, type Column } from '@/design-system'
import { useCompany } from '@/features/empresas/CompanyProvider'
import { useCountUp } from '@/hooks/useCountUp'
import { formatCurrency, formatDate } from '@/lib/masks'
import { documentsService, type DocumentItem } from '@/services/documents.service'

type Format = 'number' | 'currency'

interface Kpi {
  label: string
  value: number
  format: Format
  delta: number
  invert?: boolean
  icon: typeof FileText
  spark: number[]
}

function Sparkline({ points }: { points: number[] }) {
  const safe = points.length >= 2 ? points : [0, 0]
  const min = Math.min(...safe)
  const max = Math.max(...safe)
  const range = max - min || 1
  const coords = safe
    .map((point, index) => {
      const x = (index / Math.max(safe.length - 1, 1)) * 100
      const y = 28 - ((point - min) / range) * 24
      return `${x},${y}`
    })
    .join(' ')

  return (
    <svg viewBox="0 0 100 32" className="h-8 w-24" preserveAspectRatio="none" aria-hidden="true">
      <polyline points={coords} fill="none" stroke="currentColor" strokeWidth="2" vectorEffect="non-scaling-stroke" />
    </svg>
  )
}

function KpiCard({ kpi }: { kpi: Kpi }) {
  const animated = useCountUp(kpi.value)
  const isGood = kpi.invert ? kpi.delta < 0 : kpi.delta > 0
  const Icon = kpi.icon

  return (
    <Card className="p-5">
      <div className="flex items-start justify-between gap-3">
        <span className="text-xs font-medium text-txt-secondary">{kpi.label}</span>
        <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-sm bg-subtle text-txt-muted">
          <Icon className="h-4 w-4" />
        </span>
      </div>
      <p className="tabular mt-3 text-2xl font-semibold tracking-tight text-txt-primary">
        {kpi.format === 'currency'
          ? formatCurrency(animated)
          : Math.round(animated).toLocaleString('pt-BR')}
      </p>
      <div className="mt-3 flex items-end justify-between gap-2">
        <span className={`inline-flex items-center gap-1 text-xs font-medium ${isGood ? 'text-success-fg' : 'text-danger-fg'}`}>
          {kpi.delta > 0 ? <ArrowUpRight className="h-3.5 w-3.5" /> : <ArrowDownRight className="h-3.5 w-3.5" />}
          {Math.abs(kpi.delta)}% <span className="font-normal text-txt-muted">vs. mes anterior</span>
        </span>
        <span className={isGood ? 'text-success' : 'text-danger'}>
          <Sparkline points={kpi.spark} />
        </span>
      </div>
    </Card>
  )
}

function sameMonth(date: string | null | undefined, reference: Date) {
  if (!date) return false
  const value = new Date(date)
  if (Number.isNaN(value.getTime())) return false
  return value.getMonth() === reference.getMonth() && value.getFullYear() === reference.getFullYear()
}

function variation(current: number, previous: number) {
  if (previous === 0) return current > 0 ? 100 : 0
  return Math.round(((current - previous) / previous) * 100)
}

function normalizeStatus(s: string) {
  const v = (s || '').toLowerCase()
  if (v.includes('cancel')) return 'cancelada'
  if (v.includes('rejeit') || v.includes('deneg')) return 'rejeitada'
  if (v.includes('autor') || v.includes('conclu') || v.includes('emitid')) return 'autorizada'
  if (v.includes('pend') || v.includes('rascun') || v.includes('enviad') || v.includes('process')) return 'enviada'
  return v || 'enviada'
}

export function DashboardPage() {
  const navigate = useNavigate()
  const { selectedCompany, selectedCompanyId } = useCompany()
  const [docs, setDocs] = useState<DocumentItem[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let ativo = true
    if (!selectedCompanyId) {
      setDocs([])
      setTotal(0)
      setLoading(false)
      return
    }
    setLoading(true)
    documentsService
      .list({ companyId: selectedCompanyId, page: 1, pageSize: 200, sort: 'issue_desc' })
      .then((res) => {
        if (!ativo) return
        setDocs(res.items)
        setTotal(res.total)
        setLoading(false)
      })
      .catch(() => {
        if (!ativo) return
        setDocs([])
        setTotal(0)
        setLoading(false)
      })
    return () => {
      ativo = false
    }
  }, [selectedCompanyId])

  const kpis = useMemo<Kpi[]>(() => {
    const now = new Date()
    const previousMonth = new Date(now.getFullYear(), now.getMonth() - 1, 1)
    const current = docs.filter((d) => sameMonth(d.emitidaEm, now))
    const previous = docs.filter((d) => sameMonth(d.emitidaEm, previousMonth))

    const sum = (list: DocumentItem[]) => list.reduce((acc, d) => acc + (Number(d.valor) || 0), 0)
    const byStatus = (list: DocumentItem[], statuses: string[]) =>
      list.filter((d) => statuses.includes(normalizeStatus(d.situacao))).length
    const spark = (list: DocumentItem[]) => {
      const values = list.slice(0, 10).map((d) => Number(d.valor) || 0).reverse()
      return values.length >= 2 ? values : [0, 0]
    }

    return [
      {
        label: 'Documentos no mes',
        value: current.length,
        format: 'number',
        delta: variation(current.length, previous.length),
        icon: FileText,
        spark: spark(current),
      },
      {
        label: 'Valor total no mes',
        value: sum(current),
        format: 'currency',
        delta: variation(sum(current), sum(previous)),
        icon: CheckCircle2,
        spark: spark(current),
      },
      {
        label: 'Pendentes',
        value: byStatus(current, ['enviada']),
        format: 'number',
        delta: variation(byStatus(current, ['enviada']), byStatus(previous, ['enviada'])),
        invert: true,
        icon: Clock3,
        spark: spark(current.filter((d) => normalizeStatus(d.situacao) === 'enviada')),
      },
      {
        label: 'Rejeitadas/Canceladas',
        value: byStatus(current, ['rejeitada', 'cancelada']),
        format: 'number',
        delta: variation(byStatus(current, ['rejeitada', 'cancelada']), byStatus(previous, ['rejeitada', 'cancelada'])),
        invert: true,
        icon: XCircle,
        spark: spark(current.filter((d) => ['rejeitada', 'cancelada'].includes(normalizeStatus(d.situacao)))),
      },
    ]
  }, [docs])

  const columns: Column<DocumentItem>[] = [
    { key: 'tipo', header: 'Tipo', render: (row) => <span className="font-medium text-txt-primary">{row.tipoLabel || row.documentType}</span> },
    { key: 'numero', header: 'Numero', render: (row) => <span className="tabular font-medium text-txt-primary">{row.numero || '—'}</span> },
    { key: 'nome', header: 'Emitente/Destinatario', render: (row) => <span className="truncate">{row.emitenteNome || row.destinatarioNome || '—'}</span> },
    {
      key: 'valor', header: 'Valor',
      render: (row) => <span className="tabular text-right font-medium">{formatCurrency(row.valor)}</span>,
      headerClassName: 'text-right', cellClassName: 'text-right',
    },
    { key: 'status', header: 'Situacao', render: (row) => <StatusBadge status={normalizeStatus(row.situacao) as any} /> },
    { key: 'emissao', header: 'Emissao', render: (row) => <span className="tabular">{row.emitidaEm ? formatDate(row.emitidaEm, true) : '—'}</span> },
  ]

  const typeCounts = useMemo(() => {
    const counts = { nfe_recebida: 0, nfe_emitida: 0, nfce: 0, nfse: 0 } as Record<string, number>
    for (const d of docs) counts[d.documentType] = (counts[d.documentType] || 0) + 1
    return counts
  }, [docs])

  if (!selectedCompany) {
    return (
      <div>
        <header className="mb-6">
          <h1 className="text-2xl font-semibold tracking-tight text-txt-primary">Visao geral</h1>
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
          <h1 className="text-2xl font-semibold tracking-tight text-txt-primary">Visao geral</h1>
          <p className="mt-1 text-sm text-txt-secondary">
            {loading ? (
              'Atualizando dados da empresa...'
            ) : (
              <>
                Dados reais de <strong className="font-semibold text-txt-primary">{selectedCompany.nomeExibicao || selectedCompany.razaoSocial}</strong> ({total.toLocaleString('pt-BR')} documentos)
              </>
            )}
          </p>
        </div>
        <Button onClick={() => navigate('/documentos/nfe')}>
          <Download className="h-4 w-4" /> Ver documentos
        </Button>
      </header>

      <section aria-label="Indicadores" className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {kpis.map((kpi) => <KpiCard key={kpi.label} kpi={kpi} />)}
      </section>

      <section className="mt-6 grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="p-5 lg:col-span-2">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold text-txt-primary">Ultimos documentos</h2>
              <p className="mt-0.5 text-xs text-txt-muted">Movimentacao real mais recente desta empresa</p>
            </div>
            <Button variant="ghost" size="sm" onClick={() => navigate('/notas')}>Ver todos</Button>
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
          <h2 className="text-sm font-semibold text-txt-primary">Resumo da empresa</h2>
          <p className="mt-0.5 text-xs text-txt-muted">Dados vinculados ao sistema.</p>
          <dl className="mt-4 space-y-2 text-sm text-txt-secondary">
            <div className="flex justify-between"><dt>Empresa</dt><dd className="truncate pl-2 font-medium text-txt-primary">{selectedCompany.nomeExibicao || selectedCompany.razaoSocial}</dd></div>
            <div className="flex justify-between"><dt>CNPJ</dt><dd className="font-medium text-txt-primary">{selectedCompany.cnpj || '—'}</dd></div>
            <div className="flex justify-between"><dt>Validade do certificado</dt><dd className="font-medium text-txt-primary">{selectedCompany.certValidade ? formatDate(selectedCompany.certValidade) : '—'}</dd></div>
            <div className="flex justify-between"><dt>NF-e recebidas</dt><dd className="tabular font-medium text-txt-primary">{typeCounts.nfe_recebida || 0}</dd></div>
            <div className="flex justify-between"><dt>NF-e emitidas</dt><dd className="tabular font-medium text-txt-primary">{typeCounts.nfe_emitida || 0}</dd></div>
            <div className="flex justify-between"><dt>NFC-e</dt><dd className="tabular font-medium text-txt-primary">{typeCounts.nfce || 0}</dd></div>
            <div className="flex justify-between"><dt>NFS-e</dt><dd className="tabular font-medium text-txt-primary">{typeCounts.nfse || 0}</dd></div>
          </dl>
        </Card>
      </section>
    </div>
  )
}
