import {
  AlertTriangle,
  CheckCircle2,
  Download,
  FileDown,
  FileText,
  Info,
  LayoutDashboard,
  Loader2,
  Lock,
  Play,
  RefreshCw,
  Send,
  Settings,
  ShieldCheck,
  XCircle,
  type LucideIcon,
} from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Button,
  Card,
  Input,
  Modal,
  Table,
  useToast,
  type Column,
} from '@/design-system'
import { useCompany } from '@/features/empresas/CompanyProvider'
import { cn } from '@/lib/utils'
import { formatCurrency, formatDate } from '@/lib/masks'
import {
  spedService,
  type SpedConfig,
  type SpedDocument,
  type SpedFile,
  type SpedFileStatus,
  type SpedFinding,
  type SpedPerfil,
  type SpedRun,
  type SpedSeverity,
  type SpedStatus,
} from '@/services/sped.service'

type TabId = 'painel' | 'captura' | 'auditoria' | 'geracao' | 'transmissao' | 'configuracoes'
type RunTipo = 'normalizacao' | 'auditoria' | 'geracao'

const TABS: Array<{ id: TabId; label: string; icon: LucideIcon }> = [
  { id: 'painel', label: 'Painel', icon: LayoutDashboard },
  { id: 'captura', label: 'Captura', icon: Download },
  { id: 'auditoria', label: 'Auditoria', icon: ShieldCheck },
  { id: 'geracao', label: 'Geração', icon: FileText },
  { id: 'transmissao', label: 'Transmissão', icon: Send },
  { id: 'configuracoes', label: 'Configurações', icon: Settings },
]

const SEVERITY_LABEL: Record<SpedSeverity, string> = {
  bloqueante: 'Bloqueante',
  alerta: 'Alerta',
  informativo: 'Informativo',
}

const SEVERITY_STYLE: Record<SpedSeverity, string> = {
  bloqueante: 'border-danger-border bg-danger-soft text-danger-fg',
  alerta: 'border-warning-border bg-warning-soft text-warning-fg',
  informativo: 'border-info-border bg-info-soft text-info-fg',
}

const RUN_LABEL: Record<string, string> = {
  executando: 'Em execução',
  concluido: 'Concluído',
  com_erros: 'Com erros',
  com_bloqueios: 'Com bloqueios',
  falhou: 'Falhou',
}

const FILE_LABEL: Record<SpedFileStatus, string> = {
  gerado: 'Gerado',
  validado: 'Validado no PVA',
  transmitido: 'Transmitido',
  rejeitado: 'Rejeitado',
}

const FILE_STYLE: Record<SpedFileStatus, string> = {
  gerado: 'border-info-border bg-info-soft text-info-fg',
  validado: 'border-success-border bg-success-soft text-success-fg',
  transmitido: 'border-success-border bg-success-soft text-success-fg',
  rejeitado: 'border-danger-border bg-danger-soft text-danger-fg',
}

function defaultPeriod(): string {
  const hoje = new Date()
  const anterior = new Date(hoje.getFullYear(), hoje.getMonth() - 1, 1)
  return `${anterior.getFullYear()}-${String(anterior.getMonth() + 1).padStart(2, '0')}`
}

function defaultProfile(): SpedPerfil {
  return {
    uf: '',
    ie: '',
    im: '',
    cod_mun: '',
    perfil: 'C',
    ind_ativ: '1',
    cod_fin: '0',
    layout_versao: '020',
    regime: 'simples',
    fantasia: '',
    cep: '',
    endereco: '',
    numero: '',
    complemento: '',
    bairro: '',
    telefone: '',
    email: '',
    responsavel_nome: '',
    responsavel_cpf: '',
    responsavel_crc: '',
    captura_automatica: false,
  }
}

function Pill({ label, className }: { label: string; className: string }) {
  return (
    <span className={cn('inline-flex items-center rounded-sm border px-2 py-1 text-xs font-medium', className)}>
      {label}
    </span>
  )
}

function StatCard({
  label,
  value,
  hint,
  icon: Icon,
}: {
  label: string
  value: string | number
  hint?: string
  icon: LucideIcon
}) {
  return (
    <Card className="p-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-xs font-medium uppercase tracking-wide text-txt-muted">{label}</p>
          <p className="mt-2 text-2xl font-semibold tabular text-txt-primary">{value}</p>
          {hint && <p className="mt-1 text-xs text-txt-muted">{hint}</p>}
        </div>
        <span className="rounded-sm bg-accent-soft p-2 text-primary-fg">
          <Icon className="h-4 w-4" />
        </span>
      </div>
    </Card>
  )
}

export function SpedPage() {
  const navigate = useNavigate()
  const { success, error: showError, info } = useToast()
  const { selectedCompanyId, selectedCompany } = useCompany()

  const [companyId, setCompanyId] = useState(selectedCompanyId ?? '')
  const [period, setPeriod] = useState(defaultPeriod)
  const [tab, setTab] = useState<TabId>('painel')
  const [config, setConfig] = useState<SpedConfig | null>(null)
  const [status, setStatus] = useState<SpedStatus | null>(null)
  const [documents, setDocuments] = useState<SpedDocument[]>([])
  const [audit, setAudit] = useState<{ run: SpedRun | null; findings: SpedFinding[] }>({
    run: null,
    findings: [],
  })
  const [files, setFiles] = useState<SpedFile[]>([])
  const [profileForm, setProfileForm] = useState<SpedPerfil>(defaultProfile())
  const [loading, setLoading] = useState(false)
  const [busy, setBusy] = useState<string | null>(null)
  const [activeRun, setActiveRun] = useState<{ tipo: RunTipo; id: string } | null>(null)
  const [runDetail, setRunDetail] = useState<SpedRun | null>(null)
  const [log, setLog] = useState<string[]>([])
  const [severityFilter, setSeverityFilter] = useState<'todas' | SpedSeverity>('todas')
  const [transmitFile, setTransmitFile] = useState<SpedFile | null>(null)
  const [transmitStatus, setTransmitStatus] = useState<SpedFileStatus>('validado')
  const [recibo, setRecibo] = useState('')
  const [mensagem, setMensagem] = useState('')

  useEffect(() => {
    if (selectedCompanyId) setCompanyId(selectedCompanyId)
  }, [selectedCompanyId])

  useEffect(() => {
    spedService
      .config()
      .then(setConfig)
      .catch(() => {
        setConfig({
          habilitado: false,
          captura_habilitada: false,
          layout_atual: '020',
          fontes: {},
          transmissao: 'manual_pva',
          aviso: 'Não foi possível consultar a configuração do SPED.',
        })
      })
  }, [])

  async function carregar() {
    if (!companyId) {
      setStatus(null)
      setDocuments([])
      setAudit({ run: null, findings: [] })
      setFiles([])
      return
    }
    setLoading(true)
    try {
      const st = await spedService.status(companyId, period)
      setStatus(st)
      if (st.perfil) {
        setProfileForm({ ...defaultProfile(), ...st.perfil })
      }
      const [docs, auditoria, arquivos] = await Promise.all([
        spedService.documents(companyId, period),
        spedService.getAudit(companyId, period),
        spedService.files(companyId, period),
      ])
      setDocuments(docs)
      setAudit(auditoria)
      setFiles(arquivos)
    } catch (err) {
      showError('Não foi possível carregar o SPED', err instanceof Error ? err.message : undefined)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void carregar()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [companyId, period])

  useEffect(() => {
    if (!activeRun || !companyId) return
    let cancelado = false
    const timer = window.setInterval(async () => {
      try {
        const detalhe = await spedService.getRun(activeRun.tipo, activeRun.id, companyId)
        if (cancelado) return
        setRunDetail(detalhe)
        if (detalhe.log) setLog(String(detalhe.log).split('\n').filter(Boolean))
        if (detalhe.status !== 'executando') {
          window.clearInterval(timer)
          setActiveRun(null)
          setBusy(null)
          await carregar()
          if (detalhe.status === 'concluido') {
            success('Execução concluída.', 'Os dados do período foram atualizados.')
          } else if (detalhe.status === 'com_bloqueios') {
            info('Auditoria concluída com bloqueios.', 'Corrija os achados antes de gerar.')
          } else if (detalhe.status === 'com_erros') {
            info('Execução concluída com erros.', 'Confira o log da execução.')
          } else {
            showError('Execução não concluída', detalhe.log ?? 'Confira o log e tente novamente.')
          }
        }
      } catch (err) {
        if (cancelado) return
        window.clearInterval(timer)
        setActiveRun(null)
        setBusy(null)
        showError('Falha ao acompanhar a execução', err instanceof Error ? err.message : undefined)
      }
    }, 1200)
    return () => {
      cancelado = true
      window.clearInterval(timer)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeRun, companyId])

  async function iniciar(tipo: RunTipo) {
    if (!companyId) {
      info('Selecione uma empresa.')
      return
    }
    setBusy(tipo)
    setLog([`[${new Date().toLocaleTimeString('pt-BR')}] Iniciando ${tipo}...`])
    setRunDetail(null)
    try {
      const run =
        tipo === 'normalizacao'
          ? await spedService.normalize(companyId, period)
          : tipo === 'auditoria'
            ? await spedService.audit(companyId, period)
            : await spedService.generate(companyId, period)
      setActiveRun({ tipo, id: run.id })
      setLog((atual) => [...atual, `Execução criada: ${run.id}`])
    } catch (err) {
      setBusy(null)
      showError(`Não foi possível iniciar ${tipo}`, err instanceof Error ? err.message : undefined)
    }
  }

  async function resolver(achado: SpedFinding, novoStatus: 'confirmado' | 'ignorado') {
    if (!companyId) return
    setBusy(`finding-${achado.id}`)
    try {
      await spedService.resolveFinding(companyId, achado.id, novoStatus)
      success(
        novoStatus === 'confirmado' ? 'Alerta confirmado.' : 'Alerta ignorado.',
        'A geração vai considerar esta decisão.',
      )
      await carregar()
    } catch (err) {
      showError('Não foi possível atualizar o achado', err instanceof Error ? err.message : undefined)
    } finally {
      setBusy(null)
    }
  }

  async function salvarPerfil() {
    if (!companyId) {
      info('Selecione uma empresa.')
      return
    }
    setBusy('perfil')
    try {
      await spedService.saveProfile(companyId, profileForm)
      success('Configurações salvas.', 'O perfil do SPED foi atualizado.')
      await carregar()
    } catch (err) {
      showError('Não foi possível salvar', err instanceof Error ? err.message : undefined)
    } finally {
      setBusy(null)
    }
  }

  async function baixarArquivo(arquivo: SpedFile) {
    if (!companyId) return
    setBusy(`download-${arquivo.id}`)
    try {
      await spedService.downloadFile(arquivo.id, companyId, arquivo.filename)
      success('Arquivo baixado.', 'Enviado para a pasta Downloads.')
    } catch (err) {
      showError('Não foi possível baixar', err instanceof Error ? err.message : undefined)
    } finally {
      setBusy(null)
    }
  }

  async function confirmarTransmissao() {
    if (!companyId || !transmitFile) return
    setBusy(`transmit-${transmitFile.id}`)
    try {
      await spedService.updateFileStatus(
        companyId,
        transmitFile.id,
        transmitStatus,
        recibo || undefined,
        mensagem || undefined,
      )
      success('Status atualizado.', `Arquivo marcado como ${FILE_LABEL[transmitStatus]}.`)
      setTransmitFile(null)
      setRecibo('')
      setMensagem('')
      await carregar()
    } catch (err) {
      showError('Não foi possível atualizar o arquivo', err instanceof Error ? err.message : undefined)
    } finally {
      setBusy(null)
    }
  }

  function updateProfile<K extends keyof SpedPerfil>(key: K, value: SpedPerfil[K]) {
    setProfileForm((atual) => ({ ...atual, [key]: value }))
  }

  const findingsFiltrados = useMemo(
    () =>
      severityFilter === 'todas'
        ? audit.findings
        : audit.findings.filter((item) => item.severity === severityFilter),
    [audit.findings, severityFilter],
  )

  const alertasAbertos = audit.findings.filter(
    (item) => item.severity === 'alerta' && item.status === 'aberto',
  ).length
  const bloqueantesAbertos = audit.findings.filter(
    (item) => item.severity === 'bloqueante' && item.status === 'aberto',
  ).length

  const ultimoArquivo = files[0] ?? status?.ultimo_arquivo ?? null
  const totalFontes = Object.values(status?.fontes ?? {}).reduce((soma, valor) => soma + Number(valor), 0)
  const podeGerar = Boolean(
    companyId &&
      status?.total_normalizados &&
      audit.run &&
      !bloqueantesAbertos &&
      !alertasAbertos,
  )

  const columnsAchados: Column<SpedFinding>[] = [
    {
      key: 'severidade',
      header: 'Severidade',
      render: (row) => <Pill label={SEVERITY_LABEL[row.severity]} className={SEVERITY_STYLE[row.severity]} />,
    },
    {
      key: 'codigo',
      header: 'Código',
      render: (row) => <span className="font-mono text-xs text-txt-secondary">{row.code}</span>,
    },
    {
      key: 'achado',
      header: 'Achado',
      render: (row) => (
        <div className="max-w-[380px]">
          <p className="text-sm font-medium text-txt-primary">{row.title}</p>
          <p className="mt-0.5 text-xs text-txt-secondary">{row.description}</p>
          {row.suggestion && <p className="mt-1 text-xs text-txt-muted">Sugestão: {row.suggestion}</p>}
        </div>
      ),
    },
    {
      key: 'documento',
      header: 'Documento',
      render: (row) => (
        <span className="font-mono text-xs text-txt-muted">
          {row.document_id ? row.document_id.slice(0, 8) : 'Período'}
          {row.item_id ? ` • item ${row.item_id.slice(0, 6)}` : ''}
        </span>
      ),
    },
    {
      key: 'status',
      header: 'Situação',
      render: (row) => (
        <span className="text-xs text-txt-secondary">
          {row.status === 'aberto' ? 'Aberto' : row.status === 'confirmado' ? 'Confirmado' : 'Ignorado'}
        </span>
      ),
    },
    {
      key: 'acoes',
      header: 'Ações',
      render: (row) => {
        if (row.severity === 'bloqueante') {
          return <span className="text-xs font-medium text-danger-fg">Corrigir na origem</span>
        }
        if (row.severity === 'informativo' || row.status !== 'aberto') {
          return <span className="text-xs text-txt-muted">—</span>
        }
        return (
          <div className="flex gap-2">
            <Button
              size="sm"
              variant="success"
              loading={busy === `finding-${row.id}`}
              onClick={() => void resolver(row, 'confirmado')}
            >
              Confirmar
            </Button>
            <Button
              size="sm"
              variant="ghost"
              disabled={busy === `finding-${row.id}`}
              onClick={() => void resolver(row, 'ignorado')}
            >
              Ignorar
            </Button>
          </div>
        )
      },
    },
  ]

  const columnsArquivos: Column<SpedFile>[] = [
    {
      key: 'versao',
      header: 'Versão',
      render: (row) => <span className="tabular text-sm font-medium text-txt-primary">v{row.version}</span>,
    },
    {
      key: 'arquivo',
      header: 'Arquivo',
      render: (row) => (
        <div className="max-w-[280px]">
          <p className="truncate font-mono text-xs text-txt-primary">{row.filename}</p>
          <p className="text-xs text-txt-muted">Hash {row.hash.slice(0, 12)}…</p>
        </div>
      ),
    },
    {
      key: 'status',
      header: 'Status',
      render: (row) => <Pill label={FILE_LABEL[row.status]} className={FILE_STYLE[row.status]} />,
    },
    {
      key: 'recibo',
      header: 'Recibo',
      render: (row) => <span className="font-mono text-xs text-txt-secondary">{row.recibo || '—'}</span>,
    },
    {
      key: 'acoes',
      header: 'Ações',
      render: (row) => (
        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            variant="secondary"
            loading={busy === `download-${row.id}`}
            onClick={() => void baixarArquivo(row)}
          >
            <FileDown className="h-3.5 w-3.5" /> Baixar
          </Button>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => {
              setTransmitFile(row)
              setTransmitStatus(row.status === 'gerado' ? 'validado' : row.status)
              setRecibo(row.recibo ?? '')
              setMensagem(row.mensagem ?? '')
            }}
          >
            Atualizar status
          </Button>
        </div>
      ),
    },
  ]

  const columnsDocumentos: Column<SpedDocument>[] = [
    {
      key: 'chave',
      header: 'Documento',
      render: (row) => (
        <div className="max-w-[300px]">
          <p className="truncate font-mono text-xs text-txt-primary">{row.chave}</p>
          <p className="text-xs text-txt-muted">
            Modelo {row.modelo || '—'} • Série {row.serie || '—'} • Nº {row.numero || '—'}
          </p>
        </div>
      ),
    },
    {
      key: 'fonte',
      header: 'Fonte',
      render: (row) => <span className="text-xs text-txt-secondary">{row.source}</span>,
    },
    {
      key: 'emissao',
      header: 'Emissão',
      render: (row) => <span className="text-sm text-txt-secondary">{row.dh_emi ? formatDate(row.dh_emi) : '—'}</span>,
    },
    {
      key: 'valor',
      header: 'Valor',
      render: (row) => <span className="tabular text-sm text-txt-primary">{formatCurrency(row.valor)}</span>,
    },
    {
      key: 'situacao',
      header: 'Situação',
      render: (row) => (
        <span className="text-xs text-txt-secondary">
          {row.situacao}
          {row.parse_error ? ' • XML com erro' : ''}
        </span>
      ),
    },
  ]

  if (config && !config.habilitado) {
    return (
      <div className="space-y-6">
        <header>
          <h1 className="text-2xl font-semibold text-txt-primary">SPED Fiscal</h1>
          <p className="mt-1 text-sm text-txt-secondary">EFD ICMS/IPI — captura, auditoria e geração.</p>
        </header>
        <Card className="p-6">
          <div className="flex items-start gap-3">
            <Lock className="mt-0.5 h-5 w-5 text-warning-fg" />
            <div>
              <h2 className="text-base font-semibold text-txt-primary">Módulo desabilitado</h2>
              <p className="mt-1 text-sm text-txt-secondary">
                {config.aviso || 'Defina SPED_ENABLED=true na API para liberar o módulo.'}
              </p>
              <p className="mt-2 text-xs text-txt-muted">
                A geração é um rascunho para validação manual no PVA oficial. Nenhum XML original é alterado.
              </p>
            </div>
          </div>
        </Card>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <h1 className="text-2xl font-semibold text-txt-primary">SPED Fiscal</h1>
          <p className="mt-1 text-sm text-txt-secondary">
            EFD ICMS/IPI do período, com rastreabilidade dos XMLs e validação manual no PVA.
          </p>
          <p className="mt-1 text-xs text-txt-muted">
            Empresa: {selectedCompany?.nomeExibicao || selectedCompany?.razaoSocial || '—'}
            {status?.empresa?.cnpj ? ` • CNPJ ${status.empresa.cnpj}` : ''}
          </p>
        </div>
        <div className="flex flex-wrap items-end gap-3">
          <div>
            <label className="mb-1 block text-xs font-medium text-txt-secondary" htmlFor="sped-periodo">
              Período
            </label>
            <input
              id="sped-periodo"
              type="month"
              value={period}
              onChange={(event) => setPeriod(event.target.value)}
              className="field h-10 px-3 text-sm text-txt-primary"
            />
          </div>
          <Button
            variant="secondary"
            loading={loading}
            onClick={() => void carregar()}
            disabled={!companyId}
          >
            <RefreshCw className="h-4 w-4" /> Atualizar
          </Button>
        </div>
      </header>

      <div className="flex flex-wrap gap-1 border-b border-line pb-1">
        {TABS.map((item) => {
          const Icon = item.icon
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setTab(item.id)}
              className={cn(
                'inline-flex items-center gap-2 rounded-t-sm px-3 py-2 text-sm font-medium transition-colors focus-ring',
                tab === item.id
                  ? 'bg-accent-soft text-primary-fg'
                  : 'text-txt-secondary hover:bg-hover hover:text-txt-primary',
              )}
            >
              <Icon className="h-4 w-4" /> {item.label}
            </button>
          )
        })}
      </div>

      {!companyId && (
        <Card className="p-5">
          <p className="text-sm text-txt-secondary">Selecione uma empresa no topo da página para começar.</p>
        </Card>
      )}

      {tab === 'painel' && (
        <div className="space-y-5">
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard
              label="Documentos normalizados"
              value={status?.total_normalizados ?? 0}
              hint={`${totalFontes} XML(s) nas fontes do período`}
              icon={FileText}
            />
            <StatCard
              label="NFC-e"
              value={status?.fontes?.nfce ?? 0}
              hint="Modelo 65 capturadas"
              icon={Download}
            />
            <StatCard
              label="NF-e recebidas"
              value={status?.fontes?.nfe_recebida ?? 0}
              hint="Modelo 55 de compras"
              icon={FileText}
            />
            <StatCard
              label="Arquivo atual"
              value={ultimoArquivo ? `v${ultimoArquivo.version}` : '—'}
              hint={ultimoArquivo?.filename ?? 'Nenhum arquivo gerado'}
              icon={FileDown}
            />
          </div>

          <div className="grid gap-4 lg:grid-cols-[1.4fr_1fr]">
            <Card className="p-5">
              <div className="flex items-center justify-between gap-3">
                <h2 className="text-base font-semibold text-txt-primary">Situação do período</h2>
                <Pill
                  label={status?.periodo?.status ?? 'aberto'}
                  className="border-line bg-subtle text-txt-secondary"
                />
              </div>
              <dl className="mt-4 grid gap-3 sm:grid-cols-2">
                <div>
                  <dt className="text-xs text-txt-muted">Última normalização</dt>
                  <dd className="mt-1 text-sm text-txt-primary">
                    {status?.ultima_normalizacao
                      ? `${RUN_LABEL[status.ultima_normalizacao.status] ?? status.ultima_normalizacao.status} • ${status.ultima_normalizacao.normalized ?? 0} nota(s)`
                      : 'Ainda não executada'}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs text-txt-muted">Última auditoria</dt>
                  <dd className="mt-1 text-sm text-txt-primary">
                    {status?.ultima_auditoria
                      ? `${RUN_LABEL[status.ultima_auditoria.status] ?? status.ultima_auditoria.status} • ${status.ultima_auditoria.blocking ?? 0} bloqueio(s), ${status.ultima_auditoria.open_alerts ?? 0} alerta(s) aberto(s)`
                      : 'Ainda não executada'}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs text-txt-muted">Perfil / regime</dt>
                  <dd className="mt-1 text-sm text-txt-primary">
                    Perfil {status?.perfil?.perfil ?? 'C'} • {status?.perfil?.regime ?? 'simples'}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs text-txt-muted">Leiaute</dt>
                  <dd className="mt-1 text-sm text-txt-primary">{status?.layout_atual ?? '020'}</dd>
                </div>
              </dl>

              <div className="mt-5 flex flex-wrap gap-2">
                <Button
                  variant="secondary"
                  loading={busy === 'normalizacao'}
                  onClick={() => void iniciar('normalizacao')}
                  disabled={!companyId || activeRun !== null}
                >
                  <RefreshCw className="h-4 w-4" /> Normalizar XMLs
                </Button>
                <Button
                  variant="secondary"
                  loading={busy === 'auditoria'}
                  onClick={() => void iniciar('auditoria')}
                  disabled={!companyId || activeRun !== null}
                >
                  <ShieldCheck className="h-4 w-4" /> Auditar
                </Button>
                <Button
                  loading={busy === 'geracao'}
                  onClick={() => void iniciar('geracao')}
                  disabled={!companyId || activeRun !== null || !podeGerar}
                >
                  <Play className="h-4 w-4" /> Gerar arquivo
                </Button>
              </div>
              {!podeGerar && companyId && (
                <p className="mt-3 text-xs text-warning-fg">
                  Para gerar, normalize os XMLs, execute a auditoria e confirme os alertas abertos.
                </p>
              )}
            </Card>

            <div className="space-y-4">
              <Card className="p-5">
                <h2 className="text-base font-semibold text-txt-primary">Avisos</h2>
                {status?.avisos?.length ? (
                  <ul className="mt-3 space-y-2">
                    {status.avisos.map((aviso) => (
                      <li key={aviso} className="flex gap-2 text-sm text-txt-secondary">
                        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning-fg" />
                        <span>{aviso}</span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="mt-3 text-sm text-txt-secondary">Nenhum aviso no momento.</p>
                )}
              </Card>

              <Card className="p-5">
                <h2 className="text-base font-semibold text-txt-primary">Certificado A1</h2>
                {status?.certificado?.valido_ate ? (
                  <div className="mt-3 space-y-1 text-sm text-txt-secondary">
                    <p>Validade: {formatDate(status.certificado.valido_ate)}</p>
                    <p>CNPJ: {status.certificado.cnpj ?? '—'}</p>
                    <p className="text-xs text-txt-muted">
                      O certificado é usado apenas nas capturas SEFAZ existentes; esta geração não transmite.
                    </p>
                  </div>
                ) : (
                  <p className="mt-3 text-sm text-txt-secondary">Certificado não localizado no cofre.</p>
                )}
              </Card>
            </div>
          </div>
        </div>
      )}

      {tab === 'captura' && (
        <div className="space-y-5">
          <Card className="p-5">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
              <div>
                <h2 className="text-base font-semibold text-txt-primary">Fontes de XML do período</h2>
                <p className="mt-1 text-sm text-txt-secondary">
                  O SPED normaliza os XMLs já capturados. A captura SEFAZ continua nas abas existentes.
                </p>
              </div>
              <Button
                variant="secondary"
                onClick={() => void iniciar('normalizacao')}
                loading={busy === 'normalizacao'}
                disabled={!companyId || activeRun !== null}
              >
                <RefreshCw className="h-4 w-4" /> Normalizar agora
              </Button>
            </div>

            <div className="mt-5 grid gap-3 sm:grid-cols-3">
              {[
                { chave: 'nfce', label: 'NFC-e (65)', rota: '/baixar' },
                { chave: 'nfe_recebida', label: 'NF-e recebida (55)', rota: '/nfe' },
                { chave: 'nfe_emitida', label: 'NF-e emitida (55)', rota: '/nfe/emitidas' },
              ].map((fonte) => (
                <div key={fonte.chave} className="rounded-sm border border-line bg-subtle p-4">
                  <p className="text-xs font-medium uppercase tracking-wide text-txt-muted">{fonte.label}</p>
                  <p className="mt-2 text-2xl font-semibold tabular text-txt-primary">
                    {status?.fontes?.[fonte.chave] ?? 0}
                  </p>
                  <p className="mt-1 text-xs text-txt-muted">
                    {status?.normalizados?.[fonte.chave] ?? 0} normalizado(s)
                  </p>
                  <Button className="mt-3" size="sm" variant="ghost" onClick={() => navigate(fonte.rota)}>
                    Abrir captura
                  </Button>
                </div>
              ))}
            </div>

            <div className="mt-4 rounded-sm border border-warning-border bg-warning-soft p-3 text-sm text-warning-fg">
              <div className="flex items-start gap-2">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                <p>
                  “Sincronizar agora” via SEFAZ está {config?.captura_habilitada ? 'habilitado' : 'desabilitado'}.
                  Nesta versão, use as abas de captura existentes e depois normalize. Nenhuma consulta SEFAZ é feita
                  sem confirmação explícita.
                </p>
              </div>
            </div>
          </Card>

          <Card className="p-5">
            <div className="flex items-center justify-between gap-3">
              <h2 className="text-base font-semibold text-txt-primary">Documentos normalizados</h2>
              <span className="text-xs text-txt-muted">{documents.length} documento(s)</span>
            </div>
            <div className="mt-3">
              <Table
                columns={columnsDocumentos}
                data={documents}
                rowKey={(row) => row.id}
                isLoading={loading}
                empty={<p className="text-sm text-txt-secondary">Nenhum documento normalizado neste período.</p>}
              />
            </div>
          </Card>

          <Card className="p-5">
            <h2 className="text-base font-semibold text-txt-primary">Log da última execução</h2>
            {log.length ? (
              <pre className="mt-3 max-h-64 overflow-auto whitespace-pre-wrap rounded-sm border border-line bg-subtle p-3 text-xs text-txt-secondary">
                {log.join('\n')}
              </pre>
            ) : (
              <p className="mt-3 text-sm text-txt-secondary">Nenhuma execução iniciada nesta sessão.</p>
            )}
          </Card>
        </div>
      )}

      {tab === 'auditoria' && (
        <div className="space-y-5">
          <div className="grid gap-3 sm:grid-cols-3">
            <StatCard
              label="Bloqueantes"
              value={bloqueantesAbertos}
              hint="Impedem a geração"
              icon={XCircle}
            />
            <StatCard
              label="Alertas abertos"
              value={alertasAbertos}
              hint="Exigem confirmação humana"
              icon={AlertTriangle}
            />
            <StatCard
              label="Informativos"
              value={audit.findings.filter((item) => item.severity === 'informativo').length}
              hint="Ciência, sem bloqueio"
              icon={Info}
            />
          </div>

          <Card className="p-5">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h2 className="text-base font-semibold text-txt-primary">Auditoria do período</h2>
                <p className="mt-1 text-sm text-txt-secondary">
                  {audit.run
                    ? `Execução ${audit.run.id.slice(0, 8)} • ${RUN_LABEL[audit.run.status] ?? audit.run.status}`
                    : 'Nenhuma auditoria executada ainda.'}
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <select
                  value={severityFilter}
                  onChange={(event) => setSeverityFilter(event.target.value as 'todas' | SpedSeverity)}
                  className="field h-9 px-2 text-sm text-txt-primary"
                  aria-label="Filtrar por severidade"
                >
                  <option value="todas">Todas as severidades</option>
                  <option value="bloqueante">Bloqueante</option>
                  <option value="alerta">Alerta</option>
                  <option value="informativo">Informativo</option>
                </select>
                <Button
                  variant="secondary"
                  loading={busy === 'auditoria'}
                  onClick={() => void iniciar('auditoria')}
                  disabled={!companyId || activeRun !== null}
                >
                  <ShieldCheck className="h-4 w-4" /> Auditar novamente
                </Button>
              </div>
            </div>

            <div className="mt-4">
              <Table
                columns={columnsAchados}
                data={findingsFiltrados}
                rowKey={(row) => row.id}
                isLoading={loading}
                empty={<p className="text-sm text-txt-secondary">Nenhum achado para o filtro selecionado.</p>}
              />
            </div>
          </Card>

          <Card className="p-5">
            <h2 className="text-base font-semibold text-txt-primary">Log da auditoria</h2>
            <pre className="mt-3 max-h-56 overflow-auto whitespace-pre-wrap rounded-sm border border-line bg-subtle p-3 text-xs text-txt-secondary">
              {log.length ? log.join('\n') : audit.run?.log || 'Sem log.'}
            </pre>
          </Card>
        </div>
      )}

      {tab === 'geracao' && (
        <div className="space-y-5">
          <Card className="p-5">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
              <div>
                <h2 className="text-base font-semibold text-txt-primary">Gerar EFD ICMS/IPI</h2>
                <p className="mt-1 text-sm text-txt-secondary">
                  Blocos 0, C, E e 9 no leiaute {status?.layout_atual ?? '020'}. O arquivo é um rascunho para o PVA.
                </p>
              </div>
              <Button
                loading={busy === 'geracao'}
                onClick={() => void iniciar('geracao')}
                disabled={!companyId || activeRun !== null || !podeGerar}
              >
                <Play className="h-4 w-4" /> Gerar arquivo
              </Button>
            </div>

            <ul className="mt-4 space-y-2 text-sm">
              <li className="flex items-center gap-2 text-txt-secondary">
                {status?.total_normalizados ? <CheckCircle2 className="h-4 w-4 text-success-fg" /> : <XCircle className="h-4 w-4 text-danger-fg" />}
                XMLs normalizados ({status?.total_normalizados ?? 0})
              </li>
              <li className="flex items-center gap-2 text-txt-secondary">
                {audit.run ? <CheckCircle2 className="h-4 w-4 text-success-fg" /> : <XCircle className="h-4 w-4 text-danger-fg" />}
                Auditoria executada
              </li>
              <li className="flex items-center gap-2 text-txt-secondary">
                {bloqueantesAbertos === 0 ? <CheckCircle2 className="h-4 w-4 text-success-fg" /> : <XCircle className="h-4 w-4 text-danger-fg" />}
                Sem bloqueantes ({bloqueantesAbertos})
              </li>
              <li className="flex items-center gap-2 text-txt-secondary">
                {alertasAbertos === 0 ? <CheckCircle2 className="h-4 w-4 text-success-fg" /> : <AlertTriangle className="h-4 w-4 text-warning-fg" />}
                Alertas confirmados ({alertasAbertos} aberto(s))
              </li>
            </ul>

            {runDetail && runDetail.status === 'falhou' && (
              <div className="mt-4 rounded-sm border border-danger-border bg-danger-soft p-3 text-sm text-danger-fg">
                {runDetail.log || 'A geração não foi concluída.'}
              </div>
            )}

            {runDetail?.totals && (
              <div className="mt-4 grid gap-2 sm:grid-cols-3">
                {Object.entries(runDetail.totals).map(([chave, valor]) => (
                  <div key={chave} className="rounded-sm border border-line bg-subtle p-3">
                    <p className="text-xs uppercase tracking-wide text-txt-muted">{chave.replaceAll('_', ' ')}</p>
                    <p className="mt-1 text-sm font-medium tabular text-txt-primary">{valor}</p>
                  </div>
                ))}
              </div>
            )}
          </Card>

          <Card className="p-5">
            <div className="flex items-center justify-between gap-3">
              <h2 className="text-base font-semibold text-txt-primary">Arquivos gerados</h2>
              <span className="text-xs text-txt-muted">{files.length} versão(ões)</span>
            </div>
            <div className="mt-3">
              <Table
                columns={columnsArquivos}
                data={files}
                rowKey={(row) => row.id}
                isLoading={loading}
                empty={<p className="text-sm text-txt-secondary">Nenhum arquivo gerado neste período.</p>}
              />
            </div>
          </Card>
        </div>
      )}

      {tab === 'transmissao' && (
        <div className="space-y-5">
          <Card className="p-5">
            <div className="flex items-start gap-3">
              <Send className="mt-0.5 h-5 w-5 text-primary-fg" />
              <div>
                <h2 className="text-base font-semibold text-txt-primary">Transmissão manual no PVA</h2>
                <p className="mt-1 text-sm text-txt-secondary">
                  Baixe o arquivo, valide no PVA oficial da EFD-ICMS/IPI, transmita e registre aqui o recibo/status.
                  O MyXml não transmite automaticamente nesta versão.
                </p>
              </div>
            </div>
            <ol className="mt-4 grid gap-2 text-sm text-txt-secondary sm:grid-cols-4">
              <li className="rounded-sm border border-line bg-subtle p-3">1. Gerar o arquivo</li>
              <li className="rounded-sm border border-line bg-subtle p-3">2. Baixar e abrir no PVA</li>
              <li className="rounded-sm border border-line bg-subtle p-3">3. Validar e transmitir</li>
              <li className="rounded-sm border border-line bg-subtle p-3">4. Registrar recibo/status</li>
            </ol>
          </Card>

          <Card className="p-5">
            <div className="flex items-center justify-between gap-3">
              <h2 className="text-base font-semibold text-txt-primary">Arquivos e recibos</h2>
              <span className="text-xs text-txt-muted">{files.length} versão(ões)</span>
            </div>
            <div className="mt-3">
              <Table
                columns={columnsArquivos}
                data={files}
                rowKey={(row) => row.id}
                isLoading={loading}
                empty={<p className="text-sm text-txt-secondary">Nenhum arquivo disponível para transmissão.</p>}
              />
            </div>
          </Card>
        </div>
      )}

      {tab === 'configuracoes' && (
        <div className="space-y-5">
          <Card className="p-5">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
              <div>
                <h2 className="text-base font-semibold text-txt-primary">Perfil da empresa no SPED</h2>
                <p className="mt-1 text-sm text-txt-secondary">
                  O perfil e o indicador de atividade são definidos pelo Fisco estadual. Confirme com o contador.
                </p>
              </div>
              <Button loading={busy === 'perfil'} onClick={() => void salvarPerfil()} disabled={!companyId}>
                Salvar configurações
              </Button>
            </div>

            <div className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <Input
                label="UF"
                value={profileForm.uf ?? ''}
                maxLength={2}
                onChange={(event) => updateProfile('uf', event.target.value.toUpperCase())}
                hint="Ex.: SP"
              />
              <Input
                label="Inscrição Estadual"
                value={profileForm.ie ?? ''}
                onChange={(event) => updateProfile('ie', event.target.value)}
              />
              <Input
                label="Inscrição Municipal"
                value={profileForm.im ?? ''}
                onChange={(event) => updateProfile('im', event.target.value)}
              />
              <Input
                label="Código IBGE do município"
                value={profileForm.cod_mun ?? ''}
                onChange={(event) => updateProfile('cod_mun', event.target.value.replace(/\D/g, ''))}
                maxLength={7}
                hint="7 dígitos"
              />
              <div>
                <label className="mb-1.5 block text-xs font-medium text-txt-secondary" htmlFor="sped-perfil">
                  Perfil
                </label>
                <select
                  id="sped-perfil"
                  value={profileForm.perfil}
                  onChange={(event) => updateProfile('perfil', event.target.value as SpedPerfil['perfil'])}
                  className="field h-10 w-full px-3 text-sm text-txt-primary"
                >
                  <option value="A">A — perfil completo</option>
                  <option value="B">B — perfil intermediário</option>
                  <option value="C">C — perfil simplificado</option>
                </select>
              </div>
              <div>
                <label className="mb-1.5 block text-xs font-medium text-txt-secondary" htmlFor="sped-ind-ativ">
                  Indicador de atividade
                </label>
                <select
                  id="sped-ind-ativ"
                  value={profileForm.ind_ativ}
                  onChange={(event) => updateProfile('ind_ativ', event.target.value as SpedPerfil['ind_ativ'])}
                  className="field h-10 w-full px-3 text-sm text-txt-primary"
                >
                  <option value="0">0 — industrialização/equiparação</option>
                  <option value="1">1 — outros</option>
                </select>
              </div>
              <div>
                <label className="mb-1.5 block text-xs font-medium text-txt-secondary" htmlFor="sped-cod-fin">
                  Código de finalidade
                </label>
                <select
                  id="sped-cod-fin"
                  value={profileForm.cod_fin}
                  onChange={(event) => updateProfile('cod_fin', event.target.value as SpedPerfil['cod_fin'])}
                  className="field h-10 w-full px-3 text-sm text-txt-primary"
                >
                  <option value="0">0 — original</option>
                  <option value="1">1 — retificadora</option>
                </select>
              </div>
              <div>
                <label className="mb-1.5 block text-xs font-medium text-txt-secondary" htmlFor="sped-regime">
                  Regime
                </label>
                <select
                  id="sped-regime"
                  value={profileForm.regime}
                  onChange={(event) => updateProfile('regime', event.target.value as SpedPerfil['regime'])}
                  className="field h-10 w-full px-3 text-sm text-txt-primary"
                >
                  <option value="simples">Simples Nacional</option>
                  <option value="normal">Regime normal</option>
                </select>
              </div>
              <Input
                label="Leiaute"
                value={profileForm.layout_versao}
                readOnly
                hint="020 — vigente em 2026"
              />
            </div>

            <h3 className="mt-6 text-sm font-semibold text-txt-primary">Dados do estabelecimento</h3>
            <div className="mt-3 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <Input label="Nome fantasia" value={profileForm.fantasia ?? ''} onChange={(event) => updateProfile('fantasia', event.target.value)} />
              <Input label="CEP" value={profileForm.cep ?? ''} maxLength={8} onChange={(event) => updateProfile('cep', event.target.value.replace(/\D/g, ''))} />
              <Input label="Endereço" value={profileForm.endereco ?? ''} onChange={(event) => updateProfile('endereco', event.target.value)} />
              <Input label="Número" value={profileForm.numero ?? ''} onChange={(event) => updateProfile('numero', event.target.value)} />
              <Input label="Complemento" value={profileForm.complemento ?? ''} onChange={(event) => updateProfile('complemento', event.target.value)} />
              <Input label="Bairro" value={profileForm.bairro ?? ''} onChange={(event) => updateProfile('bairro', event.target.value)} />
              <Input label="Telefone" value={profileForm.telefone ?? ''} onChange={(event) => updateProfile('telefone', event.target.value.replace(/\D/g, ''))} />
              <Input label="E-mail" value={profileForm.email ?? ''} onChange={(event) => updateProfile('email', event.target.value)} />
            </div>

            <h3 className="mt-6 text-sm font-semibold text-txt-primary">Responsável / contador</h3>
            <div className="mt-3 grid gap-4 sm:grid-cols-3">
              <Input label="Nome" value={profileForm.responsavel_nome ?? ''} onChange={(event) => updateProfile('responsavel_nome', event.target.value)} />
              <Input label="CPF" value={profileForm.responsavel_cpf ?? ''} onChange={(event) => updateProfile('responsavel_cpf', event.target.value.replace(/\D/g, ''))} />
              <Input label="CRC" value={profileForm.responsavel_crc ?? ''} onChange={(event) => updateProfile('responsavel_crc', event.target.value)} />
            </div>

            <label className="mt-5 flex items-center gap-2 text-sm text-txt-secondary">
              <input
                type="checkbox"
                checked={profileForm.captura_automatica}
                onChange={(event) => updateProfile('captura_automatica', event.target.checked)}
              />
              Agendar normalização automática do período (a captura SEFAZ continua manual)
            </label>
          </Card>

          <Card className="p-5">
            <h2 className="text-base font-semibold text-txt-primary">Limites desta versão</h2>
            <ul className="mt-3 space-y-2 text-sm text-txt-secondary">
              <li>• Blocos gerados: 0, C, E e 9. Blocos D, H, K e 1 permanecem para uma próxima etapa.</li>
              <li>• Perfil C gera somente C100 (sem C170/C190) e E110 zerado; valide com o contador.</li>
              <li>• NFC-e não é escriturada como entrada e o C100 não preenche COD_PART.</li>
              <li>• Documentos cancelados usam C100 com COD_SIT 02 e não geram filhos.</li>
              <li>• Nenhum XML original é alterado e nenhuma transmissão automática é feita.</li>
            </ul>
          </Card>
        </div>
      )}

      <Modal
        open={transmitFile !== null}
        onOpenChange={(open) => {
          if (!open) setTransmitFile(null)
        }}
        title="Atualizar status do arquivo"
        description={transmitFile?.filename}
        footer={
          <>
            <Button variant="ghost" onClick={() => setTransmitFile(null)}>
              Cancelar
            </Button>
            <Button
              loading={transmitFile ? busy === `transmit-${transmitFile.id}` : false}
              onClick={() => void confirmarTransmissao()}
            >
              Salvar status
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <div>
            <label className="mb-1.5 block text-xs font-medium text-txt-secondary" htmlFor="sped-transmit-status">
              Status
            </label>
            <select
              id="sped-transmit-status"
              value={transmitStatus}
              onChange={(event) => setTransmitStatus(event.target.value as SpedFileStatus)}
              className="field h-10 w-full px-3 text-sm text-txt-primary"
            >
              <option value="validado">Validado no PVA</option>
              <option value="transmitido">Transmitido</option>
              <option value="rejeitado">Rejeitado</option>
              <option value="gerado">Voltar para gerado</option>
            </select>
          </div>
          <Input
            label="Recibo / protocolo"
            value={recibo}
            onChange={(event) => setRecibo(event.target.value)}
            hint="Opcional para validado; recomendado para transmitido."
          />
          <div>
            <label className="mb-1.5 block text-xs font-medium text-txt-secondary" htmlFor="sped-transmit-msg">
              Mensagem
            </label>
            <textarea
              id="sped-transmit-msg"
              value={mensagem}
              onChange={(event) => setMensagem(event.target.value)}
              rows={3}
              className="field w-full px-3 py-2 text-sm text-txt-primary"
              placeholder="Observações do PVA ou motivo da rejeição"
            />
          </div>
        </div>
      </Modal>

      {activeRun && (
        <div className="fixed bottom-4 right-4 z-40 flex items-center gap-2 rounded-sm border border-line bg-surface px-4 py-3 text-sm text-txt-secondary shadow-md">
          <Loader2 className="h-4 w-4 animate-spin text-primary-fg" />
          Executando {activeRun.tipo}…
        </div>
      )}
    </div>
  )
}
