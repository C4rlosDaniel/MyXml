import { Download, FileText, Play, RefreshCw } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Button,
  Card,
  Modal,
  StatusBadge,
  Table,
  useToast,
  type Column,
} from '@/design-system'
import { useDownloadGuard } from '@/features/download/DownloadGuard'
import { useCompany } from '@/features/empresas/CompanyProvider'
import { ImportXmlButton } from './ImportXmlButton'
import { formatCurrency, maskCnpj } from '@/lib/masks'
import {
  formatarChaveNfe,
  formatarDataNfe,
  nfeService,
  type NfeNote,
  type NfeThrottleState,
} from '@/services/nfe.service'

function periodoAtual(): string {
  const now = new Date()
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`
}

export function NfePage() {
  const navigate = useNavigate()
  const { success, error: showError, info } = useToast()
  const { companies, selectedCompanyId, selectCompany } = useCompany()
  const { beginDownload, endDownload } = useDownloadGuard()
  const [companyId, setCompanyId] = useState(selectedCompanyId ?? '')
  // '' = todos os meses (sem filtro de período na listagem).
  const [period, setPeriod] = useState(periodoAtual)
  // Otimista: libera o botão imediatamente; o config só desabilita se o recurso estiver desligado.
  const [habilitado, setHabilitado] = useState(true)
  const [running, setRunning] = useState(false)
  const [progress, setProgress] = useState(0)
  const [jobStatus, setJobStatus] = useState('')
  const [jobMessage, setJobMessage] = useState<string | null>(null)
  const [log, setLog] = useState<string[]>([])
  const [notes, setNotes] = useState<NfeNote[]>([])
  const [selected, setSelected] = useState<NfeNote | null>(null)
  const [manifestTipo, setManifestTipo] = useState<'210200'|'210210'|'210220'|'210240'>('210210')
  const [manifestJust, setManifestJust] = useState('')
  const [manifesting, setManifesting] = useState(false)
  const [manifestMsg, setManifestMsg] = useState<string | null>(null)
  const [reconsulting, setReconsulting] = useState(false)
  const [downloading, setDownloading] = useState<string | null>(null)
  const [throttle, setThrottle] = useState<NfeThrottleState | null>(null)
  const timer = useRef<number | null>(null)
  const logRef = useRef<HTMLDivElement | null>(null)
  const startRef = useRef(false)
  const finishedRef = useRef(false)
  const runIdRef = useRef(0)
  const pollingRef = useRef(false)
  const jobIdRef = useRef<string | null>(null)
  const resumingRef = useRef(false)
  const resumeCountRef = useRef(0)

  useEffect(() => {
    if (selectedCompanyId) setCompanyId(selectedCompanyId)
  }, [selectedCompanyId])

  useEffect(() => {
    nfeService.config().then((cfg) => {
      setHabilitado(cfg.habilitado)
    }).catch(() => undefined)
  }, [])

  const companyIdRef = useRef(companyId)
  useEffect(() => { companyIdRef.current = companyId }, [companyId])

  const carregarNotas = (id = companyIdRef.current) => {
    nfeService
      .list(id || undefined, period)
      .then((rows) => {
        setNotes(rows)
      })
      .catch(() => undefined)
  }

  useEffect(() => {
    // Troca de empresa/certificado: interrompe polling local e limpa estado para evitar convergência.
    runIdRef.current += 1
    if (timer.current) { window.clearInterval(timer.current); timer.current = null }
    startRef.current = false
    pollingRef.current = false
    resumingRef.current = false
    resumeCountRef.current = 0
    setRunning(false)
    setProgress(0)
    setJobStatus('')
    setJobMessage(null)
    setLog([])
    setNotes([])
    jobIdRef.current = null

    if (companyId) {
      nfeService.throttle(companyId).then((t) => {
        if (companyIdRef.current === companyId) setThrottle(t)
      }).catch(() => { if (companyIdRef.current === companyId) setThrottle(null) })
    } else {
      setThrottle(null)
    }
  }, [companyId])

  useEffect(() => {
    if (!companyId) return
    nfeService.list(companyId, period).then((rows) => {
      setNotes(rows)
    }).catch(() => undefined)
  }, [companyId, period])

  useEffect(() => {
    const elemento = logRef.current
    if (elemento) elemento.scrollTop = elemento.scrollHeight
  }, [log])

  const pararTimers = () => {
    if (timer.current) {
      window.clearInterval(timer.current)
      timer.current = null
    }
  }

  const cancelar = () => {
    runIdRef.current += 1
    pararTimers()
    startRef.current = false
    pollingRef.current = false
    setRunning(false)
    const jobId = jobIdRef.current
    jobIdRef.current = null
    if (jobId) void nfeService.cancelJob(jobId).catch(() => undefined)
  }

  useEffect(() => () => {
    pararTimers()
    startRef.current = false
    endDownload()
  }, [endDownload])

  const buscar = async () => {
    if (startRef.current || running) return
    if (!companyId) {
      info('Selecione uma empresa.')
      return
    }
    startRef.current = true
    finishedRef.current = false
    resumingRef.current = false
    resumeCountRef.current = 0
    pararTimers()
    const runId = ++runIdRef.current
    setRunning(true)
    setProgress(0)
    setJobStatus('')
    setJobMessage(null)
    setNotes([])
    setLog([`[${new Date().toLocaleTimeString('pt-BR')}] Consultando a SEFAZ (Ambiente Nacional)...`])
    beginDownload(cancelar)

    let jobId: string
    try {
      const job = await nfeService.startDownload(companyId)
      jobId = job.id
    } catch (err) {
      startRef.current = false
      setRunning(false)
      endDownload()
      showError('Não foi possível iniciar a busca', err instanceof Error ? err.message : undefined)
      return
    }
    if (runId !== runIdRef.current) return
    jobIdRef.current = jobId

    timer.current = window.setInterval(async () => {
      if (pollingRef.current || runId !== runIdRef.current) return
      pollingRef.current = true
      try {
        const job = await nfeService.getJob(jobId)
        if (runId !== runIdRef.current) return
        setProgress(job.progresso ?? 0)
        setJobStatus(String(job.status ?? ''))
        setJobMessage(job.mensagem?.trim() || null)
        if (job.log) setLog(String(job.log).split('\n').filter(Boolean))

        // O servidor pausa a etapa para não estourar limites da plataforma.
        // Retomamos automaticamente, sem o usuário precisar clicar de novo.
        if (job.status === 'interrompido') {
          if (resumingRef.current) return
          if (resumeCountRef.current >= 20) {
            pararTimers()
            startRef.current = false
            setRunning(false)
            endDownload()
            if (finishedRef.current) return
            finishedRef.current = true
            showError(
              'Busca pausada',
              'Não foi possível retomar automaticamente. Use "Buscar NF-e" para continuar.',
            )
            return
          }
          resumeCountRef.current += 1
          resumingRef.current = true
          void nfeService
            .resumeJob(jobId)
            .catch(() => undefined)
            .finally(() => {
              resumingRef.current = false
            })
          return
        }
        resumingRef.current = false

        if (job.status !== 'executando') {
          pararTimers()
          startRef.current = false
          setRunning(false)
          endDownload()
          if (!finishedRef.current) {
            finishedRef.current = true
            if (job.status === 'concluido') {
              success('Busca concluída!', `${job.baixadas} NF-e nova(s).`)
            } else if (job.status === 'com_erros' && job.baixadas > 0) {
              info(
                'Busca parcial',
                `${job.baixadas} NF-e nova(s). ${job.mensagem ?? ''}`.trim(),
              )
            } else {
              showError('Busca não concluída', job.mensagem ?? 'Tente novamente.')
            }
            carregarNotas()
          }
        }
      } catch (err) {
        pararTimers()
        startRef.current = false
        setRunning(false)
        endDownload()
        if (!finishedRef.current) {
          finishedRef.current = true
          showError('Falha ao acompanhar a busca', err instanceof Error ? err.message : undefined)
        }
      } finally {
        pollingRef.current = false
      }
    }, 1200)
  }

  const baixarXml = async (note: NfeNote) => {
    if (!note.xmlDisponivel) {
      info('O XML completo ainda não foi disponibilizado pela SEFAZ. Os metadados permanecem disponíveis.')
      return
    }
    setDownloading(note.id)
    try {
      await nfeService.downloadXml(note.id)
      success('XML baixado!', 'Enviado para a pasta Downloads.')
    } catch (err) {
      showError('Não foi possível baixar o XML', err instanceof Error ? err.message : undefined)
    } finally {
      setDownloading(null)
    }
  }

  async function handleManifest() {
    if (!selected || !companyId) return
    setManifesting(true)
    setManifestMsg(null)
    try {
      await nfeService.manifestar(companyId, selected.chave, manifestTipo, manifestJust || undefined)
      setManifestMsg('Manifestação enviada/registrada com sucesso.')
      setManifestJust('')
    } catch (e: any) {
      setManifestMsg(e?.message || 'Falha ao manifestar.')
    } finally {
      setManifesting(false)
    }
  }

  async function handleReconsultar() {
    if (!selected?.chave || !companyId) return
    setReconsulting(true)
    try {
      await nfeService.reconsultarPendencia(companyId, selected.chave)
      success('Reconsulta agendada', 'A pendência será consultada na próxima execução.')
      await carregarNotas()
    } catch (e) {
      showError('Não foi possível reabrir a pendência', e instanceof Error ? e.message : undefined)
    } finally {
      setReconsulting(false)
    }
  }

  const columns: Column<NfeNote>[] = [
    {
      key: 'nsu',
      header: 'NSU',
      render: (row) => <span className="tabular text-txt-secondary">{row.nsu}</span>,
    },
    {
      key: 'chave',
      header: 'Chave',
      render: (row) => (
          <div className="min-w-0 max-w-[220px]">
            <p className="truncate whitespace-nowrap font-mono text-xs text-txt-primary" title={row.chave}>
              {formatarChaveNfe(row.chave)}
            </p>
          <p className="text-xs text-txt-muted">Nº {row.numero || '—'} • Série {row.serie || '—'}</p>
        </div>
      ),
    },
    {
      key: 'data',
      header: 'Emissão',
      render: (row) => <span className="text-sm text-txt-secondary">{formatarDataNfe(row.emitidaEm)}</span>,
    },
    {
      key: 'valor',
      header: 'Valor',
      render: (row) => <span className="tabular text-sm font-medium text-txt-primary">{formatCurrency(row.valor)}</span>,
    },
    {
      key: 'situacao',
      header: 'Situação',
      render: (row) => (
        <div className="space-y-1">
          <StatusBadge status={row.situacao} />
          {!row.xmlDisponivel && (
            <span className="block text-[11px] font-medium text-warning-fg">Resumo disponível · XML pendente</span>
          )}
        </div>
      ),
    },
    {
      key: 'acoes',
      header: 'Ações',
      render: (row) => (
        <div className="flex gap-2">
          <Button variant="ghost" size="sm" onClick={() => setSelected(row)}>Detalhes</Button>
          <Button
            variant="ghost"
            size="icon"
            loading={downloading === row.id}
            disabled={!row.xmlDisponivel}
            aria-label={`Baixar XML da NF-e ${row.numero}`}
            onClick={() => void baixarXml(row)}
          >
            <Download className="h-4 w-4" />
          </Button>
        </div>
      ),
    },
  ]

  const jobFailed = jobStatus === 'falhou'
  const jobWarning = jobStatus === 'com_erros' || jobStatus === 'interrompido'
  const jobStatusLabel =
    jobStatus === 'falhou'
      ? 'falhou'
      : jobStatus === 'com_erros'
        ? 'concluída com erros'
        : jobStatus === 'interrompido'
          ? 'pausada'
          : jobStatus === 'concluido'
            ? 'concluída'
            : ''
  const progressBarClass = jobFailed
    ? 'bg-danger'
    : jobWarning
      ? 'bg-warning'
      : 'bg-accent'
  const jobMessageTitle = jobFailed
    ? 'Busca não concluída'
    : jobStatus === 'com_erros'
      ? 'Busca concluída com erros'
      : jobStatus === 'interrompido'
        ? 'Busca pausada para continuar'
        : 'Resumo da busca'
  const jobMessageClass = jobFailed
    ? 'border-danger-border bg-danger-soft text-danger-fg'
    : jobWarning
      ? 'border-warning-border bg-warning-soft text-warning-fg'
      : 'border-info-border bg-info-soft text-info-fg'

  return (
    <div>
      <header className="mb-6 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-txt-primary">NF-e recebida</h1>
          <p className="mt-1 text-sm text-txt-secondary">
            Download das NF-e de terceiros pelo Ambiente Nacional, sem manifestação nem emissão de eventos.
          </p>
        </div>
        <Button variant="secondary" size="sm" onClick={() => navigate('/nfe/emitidas')}>
          NF-e emitida →
        </Button>
      </header>

      <div className="grid items-start gap-5 lg:grid-cols-3">
        <Card className="p-5 lg:col-span-1">
          <h2 className="text-sm font-semibold text-txt-primary">Parâmetros</h2>
          <div className="mt-4 space-y-4">
            <div>
              <label className="mb-1.5 block text-xs font-medium text-txt-secondary" htmlFor="empresa-nfe">
                Empresa
              </label>
              <select
                id="empresa-nfe"
                className="field h-10 w-full px-3 text-sm focus:border-accent focus:ring-2 focus:ring-accent focus:outline-none"
                value={companyId}
                onChange={(event) => {
                  setCompanyId(event.target.value)
                  selectCompany(event.target.value)
                }}
              >
                <option value="">Selecione...</option>
                {companies.map((company) => (
                  <option key={company.id} value={company.id}>
                    {company.nomeExibicao || company.razaoSocial}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-medium text-txt-secondary" htmlFor="periodo-nfe">
                Mês das NF-e já baixadas
              </label>
              <div className="flex flex-wrap items-center gap-2">
                <input
                  id="periodo-nfe"
                  type="month"
                  aria-label="Mês das NF-e já baixadas"
                  className="field h-10 min-w-0 flex-1 px-3 text-sm focus:border-accent focus:ring-2 focus:ring-accent focus:outline-none disabled:opacity-60"
                  value={period}
                  disabled={!period}
                  onChange={(event) => setPeriod(event.target.value)}
                />
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  className="h-10 shrink-0"
                  onClick={() => setPeriod(period ? '' : periodoAtual())}
                >
                  {period ? 'Todos os meses' : 'Escolher mês'}
                </Button>
              </div>
              <p className="mt-1.5 text-[11px] text-txt-muted">
                {period
                  ? 'Filtra apenas a listagem; a busca continua por NSU.'
                  : 'Exibindo NF-e armazenadas de todos os meses.'}
              </p>
            </div>
            <div className="rounded-sm border border-line bg-subtle p-3">
              <p className="text-xs font-medium text-txt-secondary">
                Importar XML (NF-e recebida ou emitida)
              </p>
              <div className="mt-2">
                <ImportXmlButton
                  companyId={companyId}
                  disabled={running}
                  onImported={carregarNotas}
                  fullWidth
                />
              </div>
              <p className="mt-2 text-[11px] text-txt-muted">
                Útil para XMLs do ERP. A nota é classificada pelo emitente e aparece na aba de
                consulta correspondente.
              </p>
            </div>
            <p className="text-xs text-txt-muted">
              A consulta à SEFAZ é incremental por <strong>NSU</strong> e continua do último cursor salvo. O mês acima apenas filtra as NF-e já baixadas; ele não força uma consulta histórica nem perde documentos fora do período. Transporte/Citadas aparecem quando vierem nesses documentos.
            </p>
            {throttle?.bloqueado && (
              <div className="rounded-sm border border-warning-border bg-warning-soft p-3 text-xs text-warning-fg">
                <p className="font-semibold">Consulta temporariamente bloqueada pela SEFAZ</p>
                <p className="mt-1">Aguarde a liberação {throttle.liberadoAs ? `às ${throttle.liberadoAs}` : 'em breve'} antes de tentar novamente. Isso evita erro de consumo indevido (656).</p>
              </div>
            )}
            <Button fullWidth loading={running} loadingText="Buscando..." disabled={!habilitado} onClick={buscar}>
              <Play className="h-4 w-4" /> Buscar NF-e
            </Button>
          </div>
        </Card>

        <div className="flex min-w-0 flex-col gap-5 lg:col-span-2">
        <Card className="p-5">
          <div className="flex items-start justify-between gap-3">
            <div>
              <h2 className="text-sm font-semibold text-txt-primary">Andamento</h2>
              <p className="mt-0.5 text-xs text-txt-muted">
                {log.length ? `${log.length} linha(s) de log` : 'Aguardando a consulta à SEFAZ...'}
              </p>
            </div>
            <span className="tabular text-xs text-txt-muted">
              {progress}%{jobStatusLabel ? ` · ${jobStatusLabel}` : ''}
            </span>
          </div>
          <div className="mt-3 h-2 w-full overflow-hidden rounded-full bg-line">
            <div
              className={`h-full rounded-full transition-[width] duration-150 ${progressBarClass}`}
              style={{ width: `${progress}%` }}
              role="progressbar"
              aria-valuenow={progress}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-label="Progresso da busca de NF-e"
            />
          </div>
          {jobMessage && (
            <div
              role={jobFailed ? 'alert' : 'status'}
              className={`mt-3 rounded-sm border px-3 py-2 text-xs ${jobMessageClass}`}
            >
              <p className="font-semibold">{jobMessageTitle}</p>
              <p className="mt-1 break-words leading-snug opacity-90">{jobMessage}</p>
            </div>
          )}
          <div
            ref={logRef}
            className="mt-5 max-h-[260px] min-h-[145px] overflow-y-auto rounded-sm border border-line bg-subtle p-4 font-mono text-xs text-txt-secondary"
          >
            {log.length === 0 ? (
              <p className="text-txt-muted">O log da execução aparecerá aqui.</p>
            ) : (
              log.map((linha, index) => <p key={index} className="mb-1">{linha}</p>)
            )}
          </div>
        </Card>

        <Card className="min-w-0 p-5">
          <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="flex items-center gap-2 text-sm font-semibold text-txt-primary">
                <FileText className="h-4 w-4" /> NF-e recebidas
              </h2>
              <p className="mt-1 text-xs text-txt-muted">
                {period
                  ? `Mostra as NF-e armazenadas para esta empresa no mês selecionado (${period}), inclusive quando a SEFAZ entrega somente os metadados do resumo.`
                  : 'Mostra as NF-e armazenadas para esta empresa em todos os meses, inclusive quando a SEFAZ entrega somente os metadados do resumo.'}{' '}
                A consulta à SEFAZ é por NSU e pode baixar documentos de outros meses.
              </p>
            </div>
            <Button variant="secondary" size="sm" onClick={() => carregarNotas()}>
              <RefreshCw className="h-4 w-4" /> Atualizar lista
            </Button>
          </div>
          <Table
            columns={columns}
            data={notes}
            rowKey={(row) => row.id}
            className="max-h-[420px] min-w-0"
            empty={
              <div className="py-6 text-center text-sm text-txt-muted">
                {period ? (
                  <>
                    <p>
                      Nenhuma NF-e encontrada no mês selecionado ({period}). A consulta à
                      SEFAZ é por NSU e pode baixar notas de outros meses.
                    </p>
                    <Button
                      variant="secondary"
                      size="sm"
                      className="mt-3"
                      onClick={() => setPeriod('')}
                    >
                      Ver todos os meses
                    </Button>
                  </>
                ) : (
                  <p>
                    Nenhuma NF-e encontrada ainda. Clique em Buscar NF-e para consultar.
                  </p>
                )}
              </div>
            }
          />
        </Card>
        </div>
      </div>

      <Modal
        open={selected !== null}
        onOpenChange={(open) => { if (!open) { setSelected(null); setManifestMsg(null); setManifestJust('') } }}
        title={`NF-e nº ${selected?.numero ?? ''}`}
         description={selected?.xmlDisponivel ? 'Dados extraídos do XML consultado no Ambiente Nacional.' : 'Metadados recebidos da SEFAZ. O XML completo ainda não está disponível.'}
        size="md"
        footer={
          <Button variant="secondary" onClick={() => setSelected(null)}>Fechar</Button>
        }
      >
        {selected && (
          <dl className="grid gap-4 text-sm sm:grid-cols-2">
            <div><dt className="text-xs text-txt-muted">NSU</dt><dd className="tabular font-medium">{selected.nsu}</dd></div>
            <div><dt className="text-xs text-txt-muted">Emissão</dt><dd className="font-medium">{formatarDataNfe(selected.emitidaEm)}</dd></div>
            <div className="sm:col-span-2">
              <dt className="text-xs text-txt-muted">Chave de acesso</dt>
              <dd className="mt-1 break-all font-mono text-xs">{formatarChaveNfe(selected.chave)}</dd>
            </div>
            <div><dt className="text-xs text-txt-muted">Emitente</dt><dd className="font-medium">{maskCnpj(selected.emitenteCnpj) || '—'}</dd></div>
            <div><dt className="text-xs text-txt-muted">Destinatário</dt><dd className="font-medium">{maskCnpj(selected.destinatarioCnpj) || '—'}</dd></div>
            <div><dt className="text-xs text-txt-muted">Valor</dt><dd className="font-semibold">{formatCurrency(selected.valor)}</dd></div>
            <div><dt className="text-xs text-txt-muted">Situação</dt><dd><StatusBadge status={selected.situacao} /></dd></div>
            <div><dt className="text-xs text-txt-muted">Documento</dt><dd className="font-medium">{selected.xmlDisponivel ? 'XML completo disponível' : 'Somente resumo da SEFAZ'}</dd></div>
            {!selected.xmlDisponivel && (
              <div className="sm:col-span-2">
                <Button size="sm" variant="secondary" loading={reconsulting} onClick={() => void handleReconsultar()}>
                  Reconsultar XML pendente
                </Button>
              </div>
            )}
            {selected.statusSefaz && <div><dt className="text-xs text-txt-muted">Status SEFAZ</dt><dd className="font-medium">{selected.statusSefaz}</dd></div>}
            {selected.motivoSefaz && <div className="sm:col-span-2"><dt className="text-xs text-txt-muted">Motivo da SEFAZ</dt><dd className="font-medium">{selected.motivoSefaz}</dd></div>}
            {selected.protocoloSefaz && <div><dt className="text-xs text-txt-muted">Protocolo de autorização</dt><dd className="font-mono text-xs">{selected.protocoloSefaz}</dd></div>}
            {selected.contingenciaTipo && <div><dt className="text-xs text-txt-muted">Contingência</dt><dd className="font-medium">{selected.contingenciaTipo}</dd></div>}
            {selected.eventos && (
              <div className="sm:col-span-2">
                <dt className="text-xs text-txt-muted">Eventos</dt>
                <dd className="mt-1 max-h-32 overflow-y-auto break-all font-mono text-[11px] text-txt-secondary">
                  {selected.eventos}
                </dd>
              </div>
            )}
            <div className="sm:col-span-2 border-t pt-4">
              <dt className="text-xs text-txt-muted mb-2">Manifestacao do destinatario (manual)</dt>
              <dd className="space-y-2">
                <div className="flex flex-wrap gap-2">
                  <select className="h-9 rounded-md border border-border bg-surface px-2 text-sm" value={manifestTipo} onChange={(e)=>setManifestTipo(e.target.value as any)}>
                    <option value="210210">210210 - Ciencia da Operacao</option>
                    <option value="210200">210200 - Confirmacao da Operacao</option>
                    <option value="210220">210220 - Desconhecimento da Operacao</option>
                    <option value="210240">210240 - Operacao nao Realizada</option>
                  </select>
                  <Button size="sm" onClick={handleManifest} disabled={manifesting || !selected?.chave || !companyId}>{manifesting ? 'Enviando...' : 'Manifestar'}</Button>
                </div>
                {manifestTipo === '210240' && (
                  <input className="h-9 w-full rounded-md border border-border bg-surface px-3 text-sm" placeholder="Justificativa (obrigatoria para 210240, min. 15 caracteres)" value={manifestJust} onChange={(e)=>setManifestJust(e.target.value)} />
                )}
                {manifestMsg && <p className="text-xs text-txt-secondary">{manifestMsg}</p>}
                <p className="text-[11px] text-txt-muted">210200/210220/210240 sao acoes manuais e podem ter impacto fiscal/juridico. 210210 e ciencia/registro.</p>
              </dd>
            </div>
          </dl>
        )}
      </Modal>
    </div>
  )
}
