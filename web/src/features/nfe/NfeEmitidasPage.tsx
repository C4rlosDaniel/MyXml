import { Download, FileText, Info, Play, RefreshCw } from 'lucide-react'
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
import { formatCurrency, maskCnpj } from '@/lib/masks'
import { nfeService } from '@/services/nfe.service'
import {
  formatarChaveNfe,
  formatarDataNfe,
  nfeEmitidasService,
  type NfeEmitidaNote,
} from '@/services/nfeEmitidas.service'

const MAX_CHAVES = 100

function extrairChaves(texto: string): string[] {
  const encontradas = texto.match(/\d{44}/g) ?? []
  return [...new Set(encontradas)]
}

export function NfeEmitidasPage() {
  const navigate = useNavigate()
  const { success, error: showError, info } = useToast()
  const { companies, selectedCompanyId, selectCompany } = useCompany()
  const { beginDownload, endDownload } = useDownloadGuard()
  const [companyId, setCompanyId] = useState(selectedCompanyId ?? '')
  const [chavesTexto, setChavesTexto] = useState('')
  const [habilitado, setHabilitado] = useState(false)
  const [running, setRunning] = useState(false)
  const [progress, setProgress] = useState(0)
  const [log, setLog] = useState<string[]>([])
  const [notes, setNotes] = useState<NfeEmitidaNote[]>([])
  const [selected, setSelected] = useState<NfeEmitidaNote | null>(null)
  const [downloading, setDownloading] = useState<string | null>(null)
  const timer = useRef<number | null>(null)
  const logRef = useRef<HTMLDivElement | null>(null)
  const startRef = useRef(false)
  const finishedRef = useRef(false)
  const runIdRef = useRef(0)
  const pollingRef = useRef(false)
  const jobIdRef = useRef<string | null>(null)
  const resumingRef = useRef(false)
  const resumeCountRef = useRef(0)

  const chaves = extrairChaves(chavesTexto)

  useEffect(() => {
    if (selectedCompanyId) setCompanyId(selectedCompanyId)
  }, [selectedCompanyId])

  useEffect(() => {
    nfeService.config().then((cfg) => setHabilitado(cfg.habilitado)).catch(() => undefined)
  }, [])

  const carregarNotas = () => {
    nfeEmitidasService.list(companyId || undefined).then(setNotes).catch(() => undefined)
  }

  useEffect(() => {
    nfeEmitidasService.list(companyId || undefined).then(setNotes).catch(() => undefined)
  }, [companyId])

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
    if (jobId) void nfeEmitidasService.cancelJob(jobId).catch(() => undefined)
  }

  useEffect(() => () => {
    pararTimers()
    startRef.current = false
    endDownload()
  }, [endDownload])

  const importarArquivo = (event: React.ChangeEvent<HTMLInputElement>) => {
    const arquivo = event.target.files?.[0]
    event.target.value = ''
    if (!arquivo) return
    if (!/\.(txt|csv)$/i.test(arquivo.name)) {
      showError('Formato não suportado', 'Use um arquivo .txt ou .csv com as chaves.')
      return
    }
    const leitor = new FileReader()
    leitor.onload = () => {
      setChavesTexto((atual) =>
        [atual, String(leitor.result ?? '')].filter(Boolean).join('\n'),
      )
      success('Chaves importadas!', 'Confira a lista antes de consultar.')
    }
    leitor.readAsText(arquivo)
  }

  const consultar = async () => {
    if (startRef.current || running) return
    if (!companyId) {
      info('Selecione uma empresa.')
      return
    }
    if (!habilitado) {
      info('Consulta indisponível.', 'O download de NF-e ainda não está liberado.')
      return
    }
    if (chaves.length === 0) {
      info('Informe ao menos uma chave de 44 dígitos.')
      return
    }
    if (chaves.length > MAX_CHAVES) {
      showError('Muitas chaves', `O limite é de ${MAX_CHAVES} chaves por consulta.`)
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
    setLog([`[${new Date().toLocaleTimeString('pt-BR')}] Consultando a SEFAZ (NF-e emitida)...`])
    beginDownload(cancelar)

    let jobId: string
    try {
      const job = await nfeEmitidasService.start(companyId, chaves)
      jobId = job.id
    } catch (err) {
      startRef.current = false
      setRunning(false)
      endDownload()
      showError('Não foi possível iniciar a consulta', err instanceof Error ? err.message : undefined)
      return
    }
    if (runId !== runIdRef.current) return
    jobIdRef.current = jobId

    timer.current = window.setInterval(async () => {
      if (pollingRef.current || runId !== runIdRef.current) return
      pollingRef.current = true
      try {
        const job = await nfeEmitidasService.getJob(jobId)
        if (runId !== runIdRef.current) return
        setProgress(job.progresso ?? 0)
        if (job.log) setLog(String(job.log).split('\n').filter(Boolean))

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
              'Consulta pausada',
              'Não foi possível retomar automaticamente. Use "Consultar" novamente.',
            )
            return
          }
          resumeCountRef.current += 1
          resumingRef.current = true
          void nfeEmitidasService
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
              success('Consulta concluída!', `${job.consultadas} NF-e consultada(s).`)
            } else if (job.status === 'com_erros' && job.consultadas > 0) {
              info(
                'Consulta parcial',
                `${job.consultadas} NF-e consultada(s). ${job.mensagem ?? ''}`.trim(),
              )
            } else {
              showError('Consulta não concluída', job.mensagem ?? 'Tente novamente.')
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
          showError('Falha ao acompanhar a consulta', err instanceof Error ? err.message : undefined)
        }
      } finally {
        pollingRef.current = false
      }
    }, 1200)
  }

  const baixarXml = async (note: NfeEmitidaNote) => {
    setDownloading(note.id)
    try {
      await nfeEmitidasService.downloadXml(note.id)
      success('XML baixado!', 'Enviado para a pasta Downloads.')
    } catch (err) {
      showError('Não foi possível baixar o XML', err instanceof Error ? err.message : undefined)
    } finally {
      setDownloading(null)
    }
  }

  const columns: Column<NfeEmitidaNote>[] = [
    {
      key: 'chave',
      header: 'Chave',
      render: (row) => (
        <div className="max-w-[260px]">
          <p className="truncate font-mono text-xs text-txt-primary">{formatarChaveNfe(row.chave)}</p>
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
      render: (row) => <StatusBadge status={row.situacao} />,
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
            aria-label={`Baixar XML da NF-e ${row.numero}`}
            onClick={() => void baixarXml(row)}
          >
            <Download className="h-4 w-4" />
          </Button>
        </div>
      ),
    },
  ]

  return (
    <div>
      <header className="mb-6 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-txt-primary">NF-e emitida</h1>
          <p className="mt-1 text-sm text-txt-secondary">
            Consulta das notas emitidas pelo CNPJ, a partir das chaves informadas.
          </p>
        </div>
        <Button variant="secondary" size="sm" onClick={() => navigate('/nfe')}>
          ← NF-e recebida
        </Button>
      </header>

      {!habilitado && (
        <div className="mb-5 flex items-start gap-3 rounded-sm border border-line bg-subtle p-4">
          <Info className="mt-0.5 h-5 w-5 shrink-0 text-txt-muted" />
          <div className="text-sm text-txt-secondary">
            <p className="font-semibold text-txt-primary">Consulta indisponível</p>
            <p className="mt-1">
              O módulo NF-e está desabilitado no momento. Assim que um certificado A1 for
              cadastrado, as consultas poderão ser feitas aqui.
            </p>
          </div>
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-3">
        <Card className="p-5 lg:col-span-1">
          <h2 className="text-sm font-semibold text-txt-primary">Parâmetros</h2>
          <div className="mt-4 space-y-4">
            <div>
              <label className="mb-1.5 block text-xs font-medium text-txt-secondary" htmlFor="empresa-nfe-emitida">
                Empresa
              </label>
              <select
                id="empresa-nfe-emitida"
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
              <label className="mb-1.5 block text-xs font-medium text-txt-secondary" htmlFor="chaves-nfe-emitida">
                Chaves de acesso (44 dígitos, uma por linha)
              </label>
              <textarea
                id="chaves-nfe-emitida"
                className="field min-h-28 w-full p-3 font-mono text-xs focus:border-accent focus:ring-2 focus:ring-accent focus:outline-none"
                placeholder="35261130720420000294550010000000011000000019"
                value={chavesTexto}
                onChange={(event) => setChavesTexto(event.target.value)}
              />
              <p className="mt-1 text-xs text-txt-muted">
                {chaves.length} chave(s) válida(s) • máximo {MAX_CHAVES}
              </p>
            </div>

            <div>
              <label className="mb-1.5 block text-xs font-medium text-txt-secondary" htmlFor="importar-chaves">
                Importar de arquivo (.txt ou .csv)
              </label>
              <input
                id="importar-chaves"
                type="file"
                accept=".txt,.csv"
                className="w-full text-xs text-txt-secondary file:mr-2 file:rounded-sm file:border-0 file:bg-line file:px-3 file:py-2 file:text-xs file:font-medium file:text-txt-primary"
                onChange={importarArquivo}
              />
            </div>

            <Button
              fullWidth
              loading={running}
              loadingText="Consultando..."
              disabled={!habilitado || chaves.length === 0}
              onClick={consultar}
            >
              <Play className="h-4 w-4" /> Consultar emitidas
            </Button>
          </div>
        </Card>

        <Card className="p-5 lg:col-span-2">
          <div className="flex items-start justify-between gap-3">
            <div>
              <h2 className="text-sm font-semibold text-txt-primary">Andamento</h2>
              <p className="mt-0.5 text-xs text-txt-muted">
                {log.length ? `${log.length} linha(s) de log` : 'Aguardando a consulta à SEFAZ...'}
              </p>
            </div>
            <span className="tabular text-xs text-txt-muted">{progress}%</span>
          </div>
          <div className="mt-3 h-2 w-full overflow-hidden rounded-full bg-line">
            <div
              className="h-full rounded-full bg-accent transition-[width] duration-150"
              style={{ width: `${progress}%` }}
              role="progressbar"
              aria-valuenow={progress}
              aria-valuemin={0}
              aria-valuemax={100}
            />
          </div>
          <div
            ref={logRef}
            className="mt-5 max-h-56 min-h-32 overflow-y-auto rounded-sm border border-line bg-subtle p-4 font-mono text-xs text-txt-secondary"
          >
            {log.length === 0 ? (
              <p className="text-txt-muted">O log da execução aparecerá aqui.</p>
            ) : (
              log.map((linha, index) => <p key={index} className="mb-1">{linha}</p>)
            )}
          </div>
          <div className="mt-4">
            <Button variant="secondary" size="sm" onClick={carregarNotas}>
              <RefreshCw className="h-4 w-4" /> Atualizar lista
            </Button>
          </div>
        </Card>
      </div>

      <Card className="mt-5 p-5">
        <h2 className="mb-4 flex items-center gap-2 text-sm font-semibold text-txt-primary">
          <FileText className="h-4 w-4" /> NF-e emitidas consultadas
        </h2>
        <Table
          columns={columns}
          data={notes}
          rowKey={(row) => row.id}
          empty={<p className="py-10 text-center text-sm text-txt-muted">Nenhuma NF-e consultada ainda.</p>}
        />
      </Card>

      <Modal
        open={selected !== null}
        onOpenChange={(open) => !open && setSelected(null)}
        title={`NF-e nº ${selected?.numero ?? ''}`}
        description="Dados extraídos do XML consultado na SEFAZ."
        size="md"
        footer={<Button variant="secondary" onClick={() => setSelected(null)}>Fechar</Button>}
      >
        {selected && (
          <dl className="grid gap-4 text-sm sm:grid-cols-2">
            <div><dt className="text-xs text-txt-muted">Emissão</dt><dd className="font-medium">{formatarDataNfe(selected.emitidaEm)}</dd></div>
            <div><dt className="text-xs text-txt-muted">Série</dt><dd className="font-medium">{selected.serie || '—'}</dd></div>
            <div className="sm:col-span-2">
              <dt className="text-xs text-txt-muted">Chave de acesso</dt>
              <dd className="mt-1 break-all font-mono text-xs">{formatarChaveNfe(selected.chave)}</dd>
            </div>
            <div><dt className="text-xs text-txt-muted">Emitente</dt><dd className="font-medium">{maskCnpj(selected.emitenteCnpj) || '—'}</dd></div>
            <div><dt className="text-xs text-txt-muted">Destinatário</dt><dd className="font-medium">{maskCnpj(selected.destinatarioCnpj) || '—'}</dd></div>
            <div><dt className="text-xs text-txt-muted">Valor</dt><dd className="font-semibold">{formatCurrency(selected.valor)}</dd></div>
            <div><dt className="text-xs text-txt-muted">Situação</dt><dd><StatusBadge status={selected.situacao} /></dd></div>
          </dl>
        )}
      </Modal>
    </div>
  )
}
