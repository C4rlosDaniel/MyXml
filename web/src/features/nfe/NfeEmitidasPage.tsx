import { Copy, Download, FileText, KeyRound, Play, RefreshCw, Search, Tag as TagIcon, Trash2, Upload } from 'lucide-react'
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
import { useAuth } from '@/features/auth/AuthProvider'
import { useDownloadGuard } from '@/features/download/DownloadGuard'
import { useCompany } from '@/features/empresas/CompanyProvider'
import { ImportXmlButton } from './ImportXmlButton'
import { formatCurrency, maskCnpj } from '@/lib/masks'
import { nfeService } from '@/services/nfe.service'
import {
  formatarChaveNfe,
  formatarDataNfe,
  nfeEmitidasService,
  type NfeEmitidaIntegracao,
  type NfeEmitidaNote,
} from '@/services/nfeEmitidas.service'
import { apiBaseUrl } from '@/services/config'
import { tagsService, type Tag } from '@/services/tags.service'

const MAX_CHAVES = 100

function extrairChaves(texto: string): string[] {
  const encontradas = texto.match(/\d{44}/g) ?? []
  return [...new Set(encontradas)]
}

function dataHoje(): string {
  const agora = new Date()
  const local = new Date(agora.getTime() - agora.getTimezoneOffset() * 60000)
  return local.toISOString().slice(0, 10)
}

function inicioDoMes(): string {
  return `${dataHoje().slice(0, 7)}-01`
}

function formatarPeriodo(valor: string): string {
  if (!valor) return ''
  const [ano, mes, dia] = valor.split('-')
  if (!ano || !mes || !dia) return valor
  return `${dia}/${mes}/${ano}`
}

function formatarDataHora(valor: string | null): string {
  if (!valor) return '—'
  const data = new Date(valor)
  return Number.isNaN(data.getTime()) ? valor : data.toLocaleString('pt-BR')
}

export function NfeEmitidasPage() {
  const navigate = useNavigate()
  const { success, error: showError, info } = useToast()
  const { companies, selectedCompanyId, selectCompany } = useCompany()
  const { profile } = useAuth()
  const { beginDownload, endDownload } = useDownloadGuard()
  const canManageTags = profile?.role === 'admin' || profile?.role === 'gestor'
  const [companyId, setCompanyId] = useState(selectedCompanyId ?? '')
  const [dataInicial, setDataInicial] = useState(inicioDoMes)
  const [dataFinal, setDataFinal] = useState(dataHoje)
  const [chavesTexto, setChavesTexto] = useState('')
  // Otimista: libera o botão imediatamente; o config só desabilita se o recurso estiver desligado.
  const [habilitado, setHabilitado] = useState(true)
  const [running, setRunning] = useState(false)
  const [progress, setProgress] = useState(0)
  const [log, setLog] = useState<string[]>([])
  const [notes, setNotes] = useState<NfeEmitidaNote[]>([])
  const [selected, setSelected] = useState<NfeEmitidaNote | null>(null)
  const [downloading, setDownloading] = useState<string | null>(null)
  const [tags, setTags] = useState<Tag[]>([])
  const [tagsOpen, setTagsOpen] = useState(false)
  const [newTagName, setNewTagName] = useState('')
  const [newTagColor, setNewTagColor] = useState('#F26522')
  const [docTags, setDocTags] = useState<Tag[]>([])
  const [docTagsLoading, setDocTagsLoading] = useState(false)
  const [checkResult, setCheckResult] = useState<{ok:boolean; resumo:string; itens:{item:string;status:string;detalhe:string}[]} | null>(null)
  const [checking, setChecking] = useState(false)
  const [loteImporting, setLoteImporting] = useState(false)
  const [integracaoOpen, setIntegracaoOpen] = useState(false)
  const [integracao, setIntegracao] = useState<NfeEmitidaIntegracao | null>(null)
  const [integracaoLoading, setIntegracaoLoading] = useState(false)
  const [tokenGerado, setTokenGerado] = useState('')
  const [tokenAviso, setTokenAviso] = useState('')
  const timer = useRef<number | null>(null)
  const logRef = useRef<HTMLDivElement | null>(null)
  const startRef = useRef(false)
  const finishedRef = useRef(false)
  const runIdRef = useRef(0)
  const pollingRef = useRef(false)
  const jobIdRef = useRef<string | null>(null)
  const resumingRef = useRef(false)
  const resumeCountRef = useRef(0)
  const companyIdRef = useRef(companyId)
  const loteRef = useRef<HTMLInputElement>(null)

  const chaves = extrairChaves(chavesTexto)
  const periodoValido = Boolean(dataInicial && dataFinal && dataInicial <= dataFinal)
  const endpointIngestao = `${apiBaseUrl.replace(/\/$/, '')}${integracao?.endpoint ?? '/nfe/emitidas/ingest'}`

  useEffect(() => {
    if (selectedCompanyId) setCompanyId(selectedCompanyId)
  }, [selectedCompanyId])

  useEffect(() => {
    nfeService.config().then((cfg) => setHabilitado(cfg.habilitado)).catch(() => undefined)
  }, [])

  const carregarNotas = () => {
    nfeEmitidasService
      .list(companyId || undefined, { dataInicial, dataFinal })
      .then(setNotes)
      .catch(() => undefined)
  }

  useEffect(() => {
    nfeEmitidasService
      .list(companyId || undefined, { dataInicial, dataFinal })
      .then(setNotes)
      .catch(() => undefined)
  }, [companyId, dataInicial, dataFinal])

  const carregarTags = () => {
    if (!companyId) {
      setTags([])
      return
    }
    tagsService.list(companyId).then(setTags).catch(() => undefined)
  }

  useEffect(() => {
    carregarTags()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [companyId])

  useEffect(() => {
    setCheckResult(null)
    if (!selected || !companyId) {
      setDocTags([])
      return
    }
    setDocTagsLoading(true)
    tagsService
      .listForDocument(companyId, 'nfe_emitida', selected.chave)
      .then(setDocTags)
      .catch(() => setDocTags([]))
      .finally(() => setDocTagsLoading(false))
  }, [selected, companyId])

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

  useEffect(() => {
    if (companyIdRef.current === companyId) return
    companyIdRef.current = companyId
    runIdRef.current += 1
    pararTimers()
    startRef.current = false
    pollingRef.current = false
    resumingRef.current = false
    resumeCountRef.current = 0
    jobIdRef.current = null
    setRunning(false)
    setProgress(0)
    setLog([])
    setNotes([])
    setSelected(null)
    setCheckResult(null)
    endDownload()
  }, [companyId, endDownload])

  const criarTag = async () => {
    if (!companyId || !newTagName.trim()) return
    try {
      await tagsService.create(companyId, newTagName.trim(), newTagColor)
      setNewTagName('')
      carregarTags()
      success('Etiqueta criada!', 'Agora você pode aplicá-la nas notas.')
    } catch (err) {
      showError('Não foi possível criar a etiqueta', err instanceof Error ? err.message : undefined)
    }
  }

  const excluirTag = async (tagId: string) => {
    try {
      await tagsService.remove(tagId)
      carregarTags()
      if (selected) {
        setDocTags((prev) => prev.filter((t) => t.id !== tagId))
      }
      success('Etiqueta excluída.')
    } catch (err) {
      showError('Não foi possível excluir a etiqueta', err instanceof Error ? err.message : undefined)
    }
  }

  const alternarTagDocumento = async (tagId: string) => {
    if (!companyId || !selected) return
    const aplicada = docTags.some((t) => t.id === tagId)
    try {
      if (aplicada) {
        await tagsService.unapply(companyId, 'nfe_emitida', selected.chave, [tagId])
        setDocTags((prev) => prev.filter((t) => t.id !== tagId))
      } else {
        await tagsService.apply(companyId, 'nfe_emitida', selected.chave, [tagId])
        const tag = tags.find((t) => t.id === tagId)
        if (tag) setDocTags((prev) => [...prev, tag])
      }
    } catch (err) {
      showError('Não foi possível atualizar a etiqueta', err instanceof Error ? err.message : undefined)
    }
  }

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

  const iniciarAcompanhamento = (jobId: string) => {
    const runId = runIdRef.current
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
              'Não foi possível retomar automaticamente. Use a busca novamente.',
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
            const processadas = job.consultadas + job.ja_existiam
            if (job.status === 'concluido') {
              success('Consulta concluída!', `${processadas} NF-e processada(s).`)
            } else if (job.status === 'com_erros' && processadas > 0) {
              info(
                'Consulta parcial',
                `${processadas} NF-e processada(s). ${job.mensagem ?? ''}`.trim(),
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

  const acompanharLote = (jobId: string, mensagem: string) => {
    startRef.current = true
    finishedRef.current = false
    resumingRef.current = false
    resumeCountRef.current = 0
    pararTimers()
    runIdRef.current += 1
    setRunning(true)
    setProgress(0)
    setLog([`[${new Date().toLocaleTimeString('pt-BR')}] ${mensagem}`])
    beginDownload(cancelar)
    jobIdRef.current = jobId
    iniciarAcompanhamento(jobId)
  }

  const importarLote = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const arquivo = event.target.files?.[0]
    event.target.value = ''
    if (!arquivo) return
    if (!companyId) {
      info('Selecione uma empresa.')
      return
    }
    if (startRef.current || running) {
      info('Aguarde a consulta atual terminar para importar outro lote.')
      return
    }
    setLoteImporting(true)
    try {
      const resultado = await nfeEmitidasService.importarLote(companyId, arquivo)
      if (resultado.job) {
        acompanharLote(
          resultado.job.id,
          `Lote importado: ${resultado.novas} chave(s) nova(s). Consultando a SEFAZ...`,
        )
        info('Lote importado', resultado.mensagem ?? 'Consultando as chaves na SEFAZ.')
      } else if (resultado.ok) {
        success('Lote processado', resultado.mensagem ?? 'Nenhuma chave nova.')
      } else {
        info('Lote recebido', resultado.mensagem ?? 'Nenhuma chave nova.')
      }
      if (resultado.rejeitadas > 0 && resultado.detalhes.length > 0) {
        info(
          `${resultado.rejeitadas} chave(s) rejeitada(s)`,
          resultado.detalhes.slice(0, 2).map((item) => item.motivo).join(' • '),
        )
      }
      carregarNotas()
    } catch (err) {
      showError('Não foi possível importar o lote', err instanceof Error ? err.message : undefined)
    } finally {
      setLoteImporting(false)
    }
  }

  const abrirIntegracao = async () => {
    if (!companyId) {
      info('Selecione uma empresa.')
      return
    }
    setIntegracaoOpen(true)
    setTokenGerado('')
    setTokenAviso('')
    setIntegracaoLoading(true)
    try {
      setIntegracao(await nfeEmitidasService.integracao(companyId))
    } catch (err) {
      showError('Não foi possível carregar a integração', err instanceof Error ? err.message : undefined)
    } finally {
      setIntegracaoLoading(false)
    }
  }

  const gerarToken = async () => {
    if (!companyId) return
    setIntegracaoLoading(true)
    try {
      const resultado = await nfeEmitidasService.gerarToken(companyId)
      setTokenGerado(resultado.token)
      setTokenAviso(resultado.aviso)
      setIntegracao(await nfeEmitidasService.integracao(companyId))
      success('Token gerado!', 'Copie agora; ele não será exibido novamente.')
    } catch (err) {
      showError('Não foi possível gerar o token', err instanceof Error ? err.message : undefined)
    } finally {
      setIntegracaoLoading(false)
    }
  }

  const revogarToken = async () => {
    if (!companyId) return
    setIntegracaoLoading(true)
    try {
      await nfeEmitidasService.revogarToken(companyId)
      setTokenGerado('')
      setTokenAviso('')
      setIntegracao(await nfeEmitidasService.integracao(companyId))
      success('Token revogado.', 'A integração desta empresa foi desativada.')
    } catch (err) {
      showError('Não foi possível revogar o token', err instanceof Error ? err.message : undefined)
    } finally {
      setIntegracaoLoading(false)
    }
  }

  const copiarToken = async () => {
    try {
      await navigator.clipboard.writeText(tokenGerado)
      success('Token copiado!', 'Guarde em local seguro e use no seu coletor.')
    } catch {
      info('Copie manualmente', 'Selecione o token exibido e copie com Ctrl+C.')
    }
  }

  const copiarEndpoint = async () => {
    try {
      await navigator.clipboard.writeText(endpointIngestao)
      success('Endereço copiado!', 'Cole esse endereço na configuração da integração do ERP.')
    } catch {
      info('Copie manualmente', 'Selecione o endereço e copie com Ctrl+C.')
    }
  }

  const copiarDetalhesIntegracao = async () => {
    const detalhes = [
      `URL (POST): ${endpointIngestao}`,
      'Header: X-Integration-Token: SEU_TOKEN',
      'Content-Type: application/json',
      'Body: {"chaves":["CHAVE_44_DIGITOS"]}',
      'Disparo: ao emitir/autorizar NF-e (modelo 55).',
    ].join('\n')
    try {
      await navigator.clipboard.writeText(detalhes)
      success('Detalhes copiados!', 'Envie ao responsável pelo ERP e substitua SEU_TOKEN pelo token gerado.')
    } catch {
      info('Copie manualmente', 'Não foi possível copiar automaticamente.')
    }
  }

  const consultar = async () => {
    if (startRef.current || running) return
    if (!companyId) {
      info('Selecione uma empresa.')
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
    runIdRef.current += 1
    setRunning(true)
    setProgress(0)
    setLog([`[${new Date().toLocaleTimeString('pt-BR')}] Consultando a SEFAZ (NF-e emitida)...`])
    beginDownload(cancelar)

    try {
      const job = await nfeEmitidasService.start(companyId, chaves)
      jobIdRef.current = job.id
      iniciarAcompanhamento(job.id)
    } catch (err) {
      startRef.current = false
      setRunning(false)
      endDownload()
      showError('Não foi possível iniciar a consulta', err instanceof Error ? err.message : undefined)
    }
  }

  const buscarPeriodo = async () => {
    if (startRef.current || running) return
    if (!companyId) {
      info('Selecione uma empresa.')
      return
    }
    if (!periodoValido) {
      info('Informe um período válido. A data inicial deve ser menor ou igual à data final.')
      return
    }

    startRef.current = true
    finishedRef.current = false
    resumingRef.current = false
    resumeCountRef.current = 0
    pararTimers()
    runIdRef.current += 1
    setRunning(true)
    setProgress(0)
    setLog([
      `[${new Date().toLocaleTimeString('pt-BR')}] Buscando NF-e emitidas de ${formatarPeriodo(dataInicial)} a ${formatarPeriodo(dataFinal)}...`,
    ])
    beginDownload(cancelar)

    try {
      const resultado = await nfeEmitidasService.startByPeriod(companyId, dataInicial, dataFinal)
      if (!resultado.iniciada || !resultado.job) {
        startRef.current = false
        setRunning(false)
        endDownload()
        info(
          'Nenhuma nota no período',
          resultado.mensagem ?? 'Importe as chaves ou o XML do ERP para este período.',
        )
        carregarNotas()
        return
      }
      jobIdRef.current = resultado.job.id
      iniciarAcompanhamento(resultado.job.id)
    } catch (err) {
      startRef.current = false
      setRunning(false)
      endDownload()
      showError('Não foi possível buscar o período', err instanceof Error ? err.message : undefined)
    }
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

  const abrirDanfe = async (note: NfeEmitidaNote) => {
    try {
      await nfeEmitidasService.openDanfe(note.id)
    } catch (err) {
      showError('Não foi possível abrir o DANFE', err instanceof Error ? err.message : undefined)
    }
  }

  const baixarDanfe = async (note: NfeEmitidaNote) => {
    try {
      await nfeEmitidasService.downloadDanfe(note.id)
      success('DANFE baixado!', 'PDF enviado para a pasta Downloads.')
    } catch (err) {
      showError('Não foi possível baixar o DANFE', err instanceof Error ? err.message : undefined)
    }
  }

  const conferirNota = async (note: NfeEmitidaNote) => {
    setChecking(true)
    try {
      const res = await nfeEmitidasService.check(note.id)
      setCheckResult(res as any)
    } catch (err) {
      showError('Não foi possível conferir a nota', err instanceof Error ? err.message : undefined)
    } finally {
      setChecking(false)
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
        <div className="flex flex-wrap gap-2">
          <Button variant="ghost" size="sm" onClick={() => setSelected(row)}>Detalhes</Button>
          <Button variant="ghost" size="sm" onClick={() => void abrirDanfe(row)}>DANFE</Button>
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
            A SEFAZ não disponibiliza lista automática de NF-e emitidas pelo próprio CNPJ.
            O MyXml atualiza automaticamente as chaves já conhecidas e permite consultar
            chaves específicas ou importar notas novas.
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="secondary" size="sm" onClick={() => void abrirIntegracao()}>
            <KeyRound className="h-4 w-4" /> Integração
          </Button>
          <Button variant="secondary" size="sm" onClick={() => setTagsOpen(true)}>
            <TagIcon className="h-4 w-4" /> Etiquetas
          </Button>
          <Button variant="secondary" size="sm" onClick={() => navigate('/nfe')}>
            ← NF-e recebida
          </Button>
        </div>
      </header>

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

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1.5 block text-xs font-medium text-txt-secondary" htmlFor="data-inicial-nfe-emitida">
                  Data inicial
                </label>
                <input
                  id="data-inicial-nfe-emitida"
                  type="date"
                  className="field h-10 w-full px-3 text-sm focus:border-accent focus:ring-2 focus:ring-accent focus:outline-none"
                  value={dataInicial}
                  max={dataFinal || undefined}
                  onChange={(event) => setDataInicial(event.target.value)}
                />
              </div>
              <div>
                <label className="mb-1.5 block text-xs font-medium text-txt-secondary" htmlFor="data-final-nfe-emitida">
                  Data final
                </label>
                <input
                  id="data-final-nfe-emitida"
                  type="date"
                  className="field h-10 w-full px-3 text-sm focus:border-accent focus:ring-2 focus:ring-accent focus:outline-none"
                  value={dataFinal}
                  min={dataInicial || undefined}
                  onChange={(event) => setDataFinal(event.target.value)}
                />
              </div>
            </div>

            <Button
              fullWidth
              loading={running}
              loadingText="Buscando..."
              disabled={!habilitado || !companyId || !periodoValido}
              onClick={buscarPeriodo}
            >
              <Search className="h-4 w-4" /> Buscar por período
            </Button>

            <p className="text-[11px] leading-relaxed text-txt-muted">
              A SEFAZ não lista as NF-e emitidas pelo próprio CNPJ. A busca por período
              usa as notas já importadas ou consultadas e atualiza na SEFAZ aquelas que
              possuem chave de acesso.
            </p>

            <div className="border-t border-line pt-4">
              <p className="text-xs font-semibold text-txt-secondary">Consultar chaves específicas</p>
              <p className="mt-1 text-[11px] text-txt-muted">
                Cole as chaves (uma por linha) ou importe um arquivo .txt/.csv para consultar/atualizar na SEFAZ.
              </p>

              <div className="mt-3">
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
                  {chaves.length} chave(s) válida(s). Máximo de {MAX_CHAVES}.
                </p>
              </div>

              <div className="mt-3">
                <label className="mb-1.5 block text-xs font-medium text-txt-secondary" htmlFor="importar-chaves">
                  Carregar chaves de arquivo (.txt ou .csv)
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
                className="mt-3"
                loading={running}
                loadingText="Consultando..."
                disabled={!habilitado || chaves.length === 0}
                onClick={consultar}
              >
                <Play className="h-4 w-4" /> Consultar chaves na SEFAZ
              </Button>
            </div>

            <div className="rounded-sm border border-line bg-subtle p-3">
              <p className="text-xs font-medium text-txt-secondary">Trazer notas para o sistema</p>
              <p className="mt-1 text-[11px] text-txt-muted">
                Para notas novas, importe o XML do ERP ou envie um lote (ZIP/XML/TXT/CSV).
                O MyXml extrai as chaves, valida o CNPJ emitente e consulta na SEFAZ.
              </p>
              <div className="mt-3">
                <ImportXmlButton
                  companyId={companyId}
                  disabled={running}
                  onImported={carregarNotas}
                  fullWidth
                />
              </div>
              <input
                ref={loteRef}
                type="file"
                accept=".zip,.xml,.csv,.txt"
                className="hidden"
                onChange={(event) => void importarLote(event)}
              />
              <Button
                fullWidth
                variant="secondary"
                className="mt-2"
                loading={loteImporting}
                loadingText="Enviando lote..."
                disabled={running || !companyId}
                onClick={() => loteRef.current?.click()}
              >
                <Upload className="h-4 w-4" /> Importar lote (ZIP/XML/TXT/CSV)
              </Button>
            </div>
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
        <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-txt-primary">
            <FileText className="h-4 w-4" /> NF-e emitidas no período
          </h2>
          {periodoValido && (
            <p className="text-xs text-txt-muted">
              Notas de {formatarPeriodo(dataInicial)} a {formatarPeriodo(dataFinal)}: {notes.length}
            </p>
          )}
        </div>
        <Table
          columns={columns}
          data={notes}
          rowKey={(row) => row.id}
          empty={
            <p className="py-10 text-center text-sm text-txt-muted">
              Nenhuma NF-e emitida no período. Importe as chaves ou o XML do ERP e tente novamente.
            </p>
          }
        />
      </Card>

      <Modal
        open={selected !== null}
        onOpenChange={(open) => !open && setSelected(null)}
        title={`NF-e nº ${selected?.numero ?? ''}`}
        description="Dados extraídos do XML consultado na SEFAZ."
        size="md"
        footer={
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" loading={checking} onClick={() => selected && void conferirNota(selected)}>Conferir nota</Button>
            <Button variant="secondary" onClick={() => selected && void abrirDanfe(selected)}>Visualizar DANFE</Button>
            <Button variant="secondary" onClick={() => selected && void baixarDanfe(selected)}>Baixar DANFE</Button>
            <Button variant="secondary" onClick={() => setSelected(null)}>Fechar</Button>
          </div>
        }
      >
        {selected && (
          <div className="space-y-5">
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

            <div className="border-t border-line pt-4">
              <p className="text-xs font-medium text-txt-muted">Conferência da nota</p>
              {!checkResult ? (
                <p className="mt-2 text-xs text-txt-muted">Clique em “Conferir nota” para validar chave, protocolo, CNPJ e totais localmente.</p>
              ) : (
                <div className="mt-2 space-y-2">
                  {checkResult.itens.map((it, idx) => (
                    <div key={idx} className="flex items-start justify-between gap-3 rounded-sm border border-line px-3 py-2 text-xs">
                      <div>
                        <p className="font-medium text-txt-primary">{it.item}</p>
                        <p className="text-txt-muted">{it.detalhe}</p>
                      </div>
                      <span className={it.status === 'ok' ? 'text-green-700' : it.status === 'atencao' ? 'text-amber-700' : 'text-red-700'}>{it.status === 'ok' ? 'OK' : it.status === 'atencao' ? 'Atenção' : 'Erro'}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="border-t border-line pt-4">
              <p className="text-xs font-medium text-txt-muted">Etiquetas</p>
              <div className="mt-2 flex flex-wrap gap-2">
                {docTagsLoading ? (
                  <span className="text-xs text-txt-muted">Carregando...</span>
                ) : docTags.length === 0 ? (
                  <span className="text-xs text-txt-muted">Nenhuma etiqueta aplicada.</span>
                ) : (
                  docTags.map((tag) => (
                    <span
                      key={tag.id}
                      className="inline-flex items-center gap-1 rounded-full border border-line px-2 py-1 text-xs"
                      style={tag.color ? { borderColor: tag.color, color: tag.color } : undefined}
                    >
                      {tag.name}
                    </span>
                  ))
                )}
              </div>
              {tags.length > 0 && (
                <div className="mt-3 flex flex-wrap gap-2">
                  {tags.map((tag) => {
                    const aplicada = docTags.some((t) => t.id === tag.id)
                    return (
                      <button
                        key={tag.id}
                        type="button"
                        onClick={() => void alternarTagDocumento(tag.id)}
                        className={`rounded-full border px-2 py-1 text-xs ${aplicada ? 'bg-accent-soft border-accent-border text-primary-fg' : 'border-line text-txt-secondary hover:bg-hover'}`}
                      >
                        {aplicada ? '✓ ' : '+ '}{tag.name}
                      </button>
                    )
                  })}
                </div>
              )}
            </div>
          </div>
        )}
      </Modal>

      <Modal
        open={tagsOpen}
        onOpenChange={setTagsOpen}
        title="Etiquetas"
        description={
          canManageTags
            ? 'Crie etiquetas para organizar as notas por empresa. Ex.: Bar, Mercado, Posto.'
            : 'Selecione as etiquetas que deseja aplicar às notas desta empresa.'
        }
        size="md"
        footer={<Button variant="secondary" onClick={() => setTagsOpen(false)}>Fechar</Button>}
      >
        <div className="space-y-4">
          {canManageTags && (
            <div className="flex flex-wrap gap-2">
              <input
                aria-label="Nome da etiqueta"
                className="field h-10 min-w-[180px] flex-1 px-3 text-sm"
                placeholder="Nome da etiqueta"
                value={newTagName}
                onChange={(e) => setNewTagName(e.target.value)}
              />
              <input
                aria-label="Cor da etiqueta"
                type="color"
                value={newTagColor}
                onChange={(e) => setNewTagColor(e.target.value)}
                className="h-10 w-12 rounded-sm border border-line bg-transparent p-1"
              />
              <Button onClick={() => void criarTag()} disabled={!companyId || !newTagName.trim()}>Criar</Button>
            </div>
          )}

          <div className="space-y-2">
            {tags.length === 0 ? (
              <p className="text-sm text-txt-muted">Nenhuma etiqueta criada para esta empresa.</p>
            ) : (
              tags.map((tag) => (
                <div key={tag.id} className="flex items-center justify-between gap-3 rounded-sm border border-line px-3 py-2">
                  <div className="flex items-center gap-2">
                    <span className="h-3 w-3 rounded-full" style={{ backgroundColor: tag.color ?? 'var(--accent)' }} />
                    <span className="text-sm text-txt-primary">{tag.name}</span>
                  </div>
                  {canManageTags && (
                    <Button variant="ghost" size="sm" onClick={() => void excluirTag(tag.id)} aria-label={`Excluir etiqueta ${tag.name}`}>
                      <Trash2 className="h-4 w-4" />
                    </Button>
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      </Modal>

      <Modal
        open={integracaoOpen}
        onOpenChange={setIntegracaoOpen}
        title="Integração da NF-e emitida"
        description="Envie as chaves do seu ERP, exportação ou script para o MyXml consultar a SEFAZ."
        size="lg"
        footer={<Button variant="secondary" onClick={() => setIntegracaoOpen(false)}>Fechar</Button>}
      >
        <div className="space-y-5 text-sm">
          <div className="rounded-sm border border-line bg-subtle p-4">
            <p className="font-medium text-txt-primary">Como funciona</p>
            <p className="mt-1 text-xs leading-relaxed text-txt-secondary">
              Quando seu ERP/sistema emite uma NF-e, ele pode avisar o MyXml automaticamente.
              Para isso, o ERP precisa de duas informações: o <strong>Endereço</strong> (para onde enviar)
              e o <strong>Token</strong> (a senha da sua empresa). Ao receber a chave da nota, o MyXml
              consulta a SEFAZ pelo certificado e baixa o XML. Nada é emitido nem cancelado pelo MyXml.
            </p>
          </div>

          {integracaoLoading && (
            <p className="text-xs text-txt-muted">Carregando integração...</p>
          )}

          {!integracaoLoading && integracao && (
            <>
              <div>
                <p className="text-xs font-medium text-txt-muted">Endereço (endpoint)</p>
                <p className="mt-1 text-[11px] text-txt-muted">
                  Endereço para o ERP/sistema enviar as chaves da sua empresa.
                </p>
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  <code className="min-w-0 flex-1 break-all rounded-sm border border-line bg-subtle px-3 py-2 font-mono text-[11px] text-txt-secondary">
                    {endpointIngestao}
                  </code>
                  <Button size="sm" variant="secondary" onClick={() => void copiarEndpoint()}>
                    <Copy className="h-4 w-4" /> Copiar
                  </Button>
                </div>
                <div className="mt-2">
                  <Button size="sm" variant="ghost" onClick={() => void copiarDetalhesIntegracao()}>
                    <Copy className="h-4 w-4" /> Copiar detalhes para o ERP
                  </Button>
                  <p className="mt-1 text-[11px] text-txt-muted">
                    Inclui URL, header, formato e exemplo (substitua SEU_TOKEN pelo token gerado).
                  </p>
                </div>
              </div>

              <div>
                <p className="text-xs font-medium text-txt-muted">Token ativo</p>
                {integracao.token ? (
                  <div className="mt-1 rounded-sm border border-line p-3">
                    <p className="font-mono text-xs text-txt-primary">
                      {integracao.token.prefixo}••••••••
                    </p>
                    <p className="mt-1 text-xs text-txt-muted">
                      Criado em {formatarDataHora(integracao.token.criadoEm)}.
                      {integracao.token.ultimoUsoEm
                        ? ` Último uso em ${formatarDataHora(integracao.token.ultimoUsoEm)}.`
                        : ' Ainda não utilizado.'}
                    </p>
                  </div>
                ) : (
                  <p className="mt-1 text-xs text-txt-muted">
                    Nenhum token ativo. Gere um token para liberar a integração desta empresa.
                  </p>
                )}
                <div className="mt-3 flex flex-wrap gap-2">
                  <Button size="sm" loading={integracaoLoading} onClick={() => void gerarToken()}>
                    <KeyRound className="h-4 w-4" />
                    {integracao.token ? 'Gerar novo token' : 'Gerar token'}
                  </Button>
                  {integracao.token && (
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => void revogarToken()}
                    >
                      Revogar token
                    </Button>
                  )}
                </div>
                {integracao.token && (
                  <p className="mt-2 text-[11px] text-txt-muted">
                    Gerar um novo token revoga o anterior automaticamente. O segredo só
                    aparece uma vez.
                  </p>
                )}
              </div>

              {tokenGerado && (
                <div className="rounded-sm border border-accent-border bg-accent-soft p-4">
                  <p className="text-xs font-semibold text-txt-primary">Copie o token agora</p>
                  <div className="mt-2 flex flex-wrap items-center gap-2">
                    <code className="min-w-0 flex-1 break-all rounded-sm bg-surface px-3 py-2 font-mono text-xs text-txt-primary">
                      {tokenGerado}
                    </code>
                    <Button size="sm" variant="secondary" onClick={() => void copiarToken()}>
                      <Copy className="h-4 w-4" /> Copiar
                    </Button>
                  </div>
                  <p className="mt-2 text-[11px] text-txt-muted">{tokenAviso}</p>
                </div>
              )}

              <div>
                <p className="text-xs font-medium text-txt-muted">Última ingestão</p>
                {integracao.ultimaIngestao ? (
                  <div className="mt-1 text-xs text-txt-secondary">
                    <p>
                      {formatarDataHora(integracao.ultimaIngestao.criadoEm)} •{' '}
                      {integracao.ultimaIngestao.origem}
                      {integracao.ultimaIngestao.nomeArquivo
                        ? ` • ${integracao.ultimaIngestao.nomeArquivo}`
                        : ''}
                    </p>
                    <p className="mt-1">
                      {integracao.ultimaIngestao.novas} nova(s),{' '}
                      {integracao.ultimaIngestao.duplicadas} duplicada(s),{' '}
                      {integracao.ultimaIngestao.rejeitadas} rejeitada(s).
                    </p>
                  </div>
                ) : (
                  <p className="mt-1 text-xs text-txt-muted">
                    Nenhuma ingestão registrada ainda.
                  </p>
                )}
              </div>
            </>
          )}
        </div>
      </Modal>
    </div>
  )
}
