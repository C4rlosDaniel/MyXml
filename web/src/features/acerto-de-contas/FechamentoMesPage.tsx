import { CalendarRange, ChevronLeft, ChevronRight, Download, FileSpreadsheet, FileText, Package } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Button, Card, Input, useToast } from '@/design-system'
import { useCompany } from '@/features/empresas/CompanyProvider'
import {
  fechamentoService,
  type FechamentoEmpresa,
  type FechamentoParte,
  type FechamentoPayload,
  type FechamentoResumo,
  type FechamentoTipo,
} from '@/services/fechamento.service'

const MESES = ['JAN', 'FEV', 'MAR', 'ABR', 'MAI', 'JUN', 'JUL', 'AGO', 'SET', 'OUT', 'NOV', 'DEZ']

type GrupoTipo = 'nfe' | 'nfse' | 'nfce'
type Categoria = 'recebidas' | 'emitidas' | 'transportadas'

interface OpcaoTipo {
  tipo: GrupoTipo
  categoria: Categoria
  label: string
  disabled?: boolean
  tooltip?: string
}

const OPCOES: Record<GrupoTipo, OpcaoTipo[]> = {
  nfe: [
    { tipo: 'nfe', categoria: 'recebidas', label: 'Recebidas' },
    { tipo: 'nfe', categoria: 'emitidas', label: 'Emitidas' },
    { tipo: 'nfe', categoria: 'transportadas', label: 'Transportadas' },
  ],
  nfse: [
    { tipo: 'nfse', categoria: 'recebidas', label: 'Recebidas' },
    { tipo: 'nfse', categoria: 'emitidas', label: 'Emitidas' },
  ],
  nfce: [
    { tipo: 'nfce', categoria: 'recebidas', label: 'Recebidas', tooltip: 'Disponível quando houver NFC-e recebida/terceiros classificada no sistema.' },
    { tipo: 'nfce', categoria: 'emitidas', label: 'Emitidas' },
    { tipo: 'nfce', categoria: 'transportadas', label: 'Transportadas', tooltip: 'Disponível quando houver NFC-e de transporte classificada no sistema.' },
  ],
}

const GRUPOS: Array<{ tipo: GrupoTipo; titulo: string }> = [
  { tipo: 'nfe', titulo: 'NFe' },
  { tipo: 'nfse', titulo: 'NFSe' },
  { tipo: 'nfce', titulo: 'NFCe' },
]

function chaveTipo(t: FechamentoTipo) { return `${t.tipo}:${t.categoria}` }

function chaveParte(p: FechamentoParte) { return `${p.tipo}:${p.categoria}:${p.numero}` }

function resumirDias(dias: number[], mes: number): string {
  if (!dias.length) return 'Sem data'
  const ordenados = [...new Set(dias)].sort((a, b) => a - b)
  const fmt = (d: number) => `${String(d).padStart(2, '0')}/${String(mes).padStart(2, '0')}`
  const trechos: string[] = []
  let inicio = ordenados[0]
  let anterior = ordenados[0]
  for (let i = 1; i <= ordenados.length; i += 1) {
    const atual = ordenados[i]
    if (i === ordenados.length || atual !== anterior + 1) {
      trechos.push(inicio === anterior ? fmt(inicio) : `${fmt(inicio)} a ${fmt(anterior)}`)
      if (i < ordenados.length) {
        inicio = atual
        anterior = atual
      }
    } else {
      anterior = atual
    }
  }
  return trechos.join(', ')
}

export function FechamentoMesPage() {
  const toast = useToast()
  const { selectedCompanyId } = useCompany()
  const now = new Date()
  const [ano, setAno] = useState(now.getFullYear())
  const [mes, setMes] = useState<number | null>(null)
  const [empresas, setEmpresas] = useState<FechamentoEmpresa[]>([])
  const [loadingEmpresas, setLoadingEmpresas] = useState(true)
  const [buscaEmpresa, setBuscaEmpresa] = useState('')
  const [selecionadas, setSelecionadas] = useState<Record<string, boolean>>({})
  const [tiposSelecionados, setTiposSelecionados] = useState<Record<string, boolean>>({
    'nfe:recebidas': true,
    'nfe:emitidas': true,
  })
  const [incluirPdf, setIncluirPdf] = useState<Record<GrupoTipo, boolean>>({ nfe: false, nfse: false, nfce: false })
  const [incluirRelatorioPdf, setIncluirRelatorioPdf] = useState(true)
  const [resumo, setResumo] = useState<FechamentoResumo | null>(null)
  const [confirmando, setConfirmando] = useState(false)
  const [baixando, setBaixando] = useState(false)
  const [baixandoRelatorioPdf, setBaixandoRelatorioPdf] = useState(false)
  const [baixandoExcel, setBaixandoExcel] = useState(false)
  const [baixandoAmbos, setBaixandoAmbos] = useState(false)
  const [parteBaixando, setParteBaixando] = useState<string | null>(null)
  const [erro, setErro] = useState<string | null>(null)

  useEffect(() => {
    let ativo = true
    setLoadingEmpresas(true)
    fechamentoService.listarEmpresas()
      .then((items) => {
        if (!ativo) return
        setEmpresas(items)
        const aptas = items.filter((e) => e.busca_automatica_ativa)
        const inicial: Record<string, boolean> = {}
        if (selectedCompanyId && aptas.some((e) => e.id === selectedCompanyId)) {
          inicial[selectedCompanyId] = true
        } else if (aptas.length === 1) {
          inicial[aptas[0].id] = true
        }
        setSelecionadas(inicial)
      })
      .catch((e: Error) => { if (ativo) setErro(e.message || 'Não foi possível carregar as empresas.') })
      .finally(() => { if (ativo) setLoadingEmpresas(false) })
    return () => { ativo = false }
  }, [selectedCompanyId])

  // Ao trocar filtros, limpa resumo/confirmação
  useEffect(() => { setResumo(null); setConfirmando(false); setErro(null) }, [ano, mes, selecionadas, tiposSelecionados, incluirPdf, incluirRelatorioPdf])

  const empresasFiltradas = useMemo(() => {
    const q = buscaEmpresa.trim().toLowerCase()
    if (!q) return empresas
    return empresas.filter((e) => `${e.nome_exibicao} ${e.razao_social} ${e.cnpj}`.toLowerCase().includes(q))
  }, [empresas, buscaEmpresa])

  const empresasAptas = empresas.filter((e) => e.busca_automatica_ativa)
  const nenhumaApta = !loadingEmpresas && empresasAptas.length === 0
  const empresasSelecionadas = empresas.filter((e) => selecionadas[e.id] && e.busca_automatica_ativa).map((e) => e.id)

  const tiposPayload: FechamentoTipo[] = useMemo(() => {
    const out: FechamentoTipo[] = []
    for (const g of GRUPOS) {
      for (const op of OPCOES[g.tipo]) {
        if (tiposSelecionados[chaveTipo(op)]) out.push({ tipo: op.tipo, categoria: op.categoria })
      }
    }
    return out
  }, [tiposSelecionados])

  const foraRetencao = useMemo(() => {
    // regra: 100 dias. Calcula localmente apenas para UX; backend é a fonte final.
    if (!mes) return false
    const fimMes = new Date(ano, mes, 1) // 1º dia do mês seguinte local
    const corte = new Date()
    corte.setDate(corte.getDate() - 100)
    return fimMes <= corte
  }, [ano, mes])

  const incluirPdfPayload = !foraRetencao && Object.entries(incluirPdf).some(([tipo, v]) => v && OPCOES[tipo as GrupoTipo].some((op) => tiposSelecionados[chaveTipo(op)]))

  const mesFuturo = (m: number) => {
    if (ano < now.getFullYear()) return false
    if (ano > now.getFullYear()) return true
    return m > now.getMonth() + 1
  }

  const periodoSelecionado = mes !== null
  const podeBaixar = periodoSelecionado && empresasSelecionadas.length > 0 && tiposPayload.length > 0 && !baixando
  const gerandoRelatorio = baixandoRelatorioPdf || baixandoExcel || baixandoAmbos
  const ocupado = baixando || gerandoRelatorio || parteBaixando !== null
  const podeBaixarRelatorio = podeBaixar && !gerandoRelatorio && parteBaixando === null
  const partesAgrupadas = useMemo(() => {
    const grupos: Array<{
      key: string
      tipoLabel: string
      categoriaLabel: string
      total: number
      partes: FechamentoParte[]
    }> = []
    for (const parte of resumo?.partes ?? []) {
      const key = `${parte.tipo}:${parte.categoria}`
      let grupo = grupos.find((g) => g.key === key)
      if (!grupo) {
        grupo = {
          key,
          tipoLabel: parte.tipo_label,
          categoriaLabel: parte.categoria_label,
          total: 0,
          partes: [],
        }
        grupos.push(grupo)
      }
      grupo.total += parte.total
      grupo.partes.push(parte)
    }
    return grupos
  }, [resumo])

  function toggleEmpresa(id: string, apta: boolean) {
    if (!apta) return
    setSelecionadas((prev) => ({ ...prev, [id]: !prev[id] }))
  }

  function toggleTodasEmpresas() {
    const todasAptasSelecionadas = empresasAptas.length > 0 && empresasAptas.every((e) => selecionadas[e.id])
    const next: Record<string, boolean> = {}
    if (!todasAptasSelecionadas) {
      for (const e of empresasAptas) next[e.id] = true
    }
    setSelecionadas(next)
  }

  function toggleTipo(tipo: GrupoTipo, categoria: Categoria) {
    const k = `${tipo}:${categoria}`
    setTiposSelecionados((prev) => {
      const next = { ...prev, [k]: !prev[k] }
      // se desmarcou tudo do grupo, desliga PDF
      const algum = OPCOES[tipo].some((op) => next[chaveTipo(op)])
      if (!algum) setIncluirPdf((p) => ({ ...p, [tipo]: false }))
      return next
    })
  }

  function grupoTemSelecionado(tipo: GrupoTipo) {
    return OPCOES[tipo].some((op) => tiposSelecionados[chaveTipo(op)])
  }

  function montarPayload(extra?: Partial<FechamentoPayload>): FechamentoPayload | null {
    if (!mes) return null
    return {
      ano,
      mes,
      empresas: empresasSelecionadas,
      tipos: tiposPayload,
      incluir_pdf: incluirPdfPayload,
      incluir_relatorio_pdf: incluirRelatorioPdf,
      ...extra,
    }
  }

  async function handleBaixar() {
    setErro(null)
    if (!podeBaixar || !mes) return
    if (!confirmando) {
      setBaixando(true)
      try {
        const payload = { ano, mes, empresas: empresasSelecionadas, tipos: tiposPayload, incluir_pdf: incluirPdfPayload, incluir_relatorio_pdf: incluirRelatorioPdf }
        const r = await fechamentoService.resumo(payload)
        setResumo(r)
        if (r.total === 0) {
          setErro('Nenhum documento encontrado neste período.')
          setConfirmando(false)
        } else {
          setConfirmando(true)
        }
      } catch (e: any) {
        setErro(e?.message || 'Não foi possível calcular o resumo do fechamento.')
      } finally {
        setBaixando(false)
      }
      return
    }

    // confirmação já exibida
    setBaixando(true)
    try {
      const nome = `fechamento_${ano}-${String(mes).padStart(2, '0')}.zip`
      await fechamentoService.download({ ano, mes, empresas: empresasSelecionadas, tipos: tiposPayload, incluir_pdf: incluirPdfPayload, incluir_relatorio_pdf: incluirRelatorioPdf }, nome)
      toast.success('Fechamento gerado. O download foi iniciado.')
      setConfirmando(false)
    } catch (e: any) {
      setErro(e?.message || 'Não foi possível gerar o fechamento. Tente novamente.')
    } finally {
      setBaixando(false)
    }
  }

  async function handleBaixarRelatorioPdf() {
    setErro(null)
    const payload = montarPayload()
    if (!podeBaixarRelatorio || !payload) return
    setBaixandoRelatorioPdf(true)
    try {
      const nome = `relatorio_fechamento_${ano}-${String(mes).padStart(2, '0')}.pdf`
      await fechamentoService.relatorioPdf(payload, nome)
      toast.success('Relatório PDF do fechamento gerado. O download foi iniciado.')
    } catch (e: any) {
      setErro(e?.message || 'Não foi possível gerar o relatório PDF do fechamento. Tente novamente.')
    } finally {
      setBaixandoRelatorioPdf(false)
    }
  }

  async function handleBaixarRelatorioExcel() {
    setErro(null)
    const payload = montarPayload()
    if (!podeBaixarRelatorio || !payload) return
    setBaixandoExcel(true)
    try {
      const nome = `relatorio_fechamento_${ano}-${String(mes).padStart(2, '0')}.xlsx`
      await fechamentoService.relatorioExcel(payload, nome)
      toast.success('Relatório Excel do fechamento gerado. O download foi iniciado.')
    } catch (e: any) {
      setErro(e?.message || 'Não foi possível gerar o relatório Excel do fechamento. Tente novamente.')
    } finally {
      setBaixandoExcel(false)
    }
  }

  async function handleBaixarAmbosRelatorios() {
    setErro(null)
    const payload = montarPayload()
    if (!podeBaixarRelatorio || !payload) return
    setBaixandoAmbos(true)
    try {
      const nome = `relatorios_fechamento_${ano}-${String(mes).padStart(2, '0')}.zip`
      await fechamentoService.relatoriosZip(payload, nome)
      toast.success('Relatórios PDF e Excel gerados. O download foi iniciado.')
    } catch (e: any) {
      setErro(e?.message || 'Não foi possível gerar os relatórios do fechamento. Tente novamente.')
    } finally {
      setBaixandoAmbos(false)
    }
  }

  async function handleBaixarParte(parte: FechamentoParte) {
    setErro(null)
    const payload = montarPayload({
      parte: { tipo: parte.tipo, categoria: parte.categoria, numero: parte.numero },
    })
    if (!podeBaixar || !payload || ocupado) return
    const chave = chaveParte(parte)
    setParteBaixando(chave)
    try {
      const nome = `fechamento_${ano}-${String(mes).padStart(2, '0')}_${parte.tipo_label}_${parte.categoria_label}_parte${parte.numero}.zip`
      await fechamentoService.download(payload, nome)
      toast.success(`${parte.rotulo} (${parte.total} nota(s)) gerada. O download foi iniciado.`)
    } catch (e: any) {
      setErro(e?.message || `Não foi possível gerar a ${parte.rotulo}. Tente novamente.`)
    } finally {
      setParteBaixando(null)
    }
  }

  const resumoLinhas = useMemo(() => {
    if (!resumo) return []
    const linhas: string[] = []
    for (const emp of resumo.empresas) {
      for (const g of emp.grupos) {
        if (g.total === 0) continue
        linhas.push(`${emp.empresa} — ${g.tipo_label} ${g.categoria_label}: ${g.total} (${g.com_arquivos} com arquivos, ${g.somente_metadados} somente metadados por retenção de 100 dias)`)
      }
    }
    return linhas
  }, [resumo])

  return (
    <div>
      <header className="mb-6 flex items-center gap-3">
        <span className="flex h-9 w-9 items-center justify-center rounded-sm bg-accent-soft text-primary-fg">
          <CalendarRange className="h-4 w-4" />
        </span>
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-txt-primary">Fechamento de mês</h1>
          <p className="mt-1 text-sm text-txt-secondary">Gere um pacote com os documentos fiscais já baixados pelo sistema, organizados por empresa e período.</p>
        </div>
      </header>

      {nenhumaApta && (
        <div className="mb-4 rounded-md border border-warning-border bg-warning-soft px-4 py-3 text-sm text-warning-fg">
          Nenhuma empresa está apta para o Fechamento de mês. Ative a <a className="underline font-medium" href="/configuracoes">Busca automática do certificado em Configurações</a> para usar esta função.
        </div>
      )}

      <Card className="mb-4 p-5">
        <div className="flex items-center justify-center gap-4">
          <button type="button" className="rounded-sm border border-line bg-surface p-2 text-txt-secondary hover:bg-hover disabled:opacity-40" onClick={() => setAno((a) => a - 1)} aria-label="Ano anterior">
            <ChevronLeft className="h-4 w-4" />
          </button>
          <div className="min-w-[96px] text-center text-2xl font-semibold tracking-tight text-txt-primary">{ano}</div>
          <button type="button" className="rounded-sm border border-line bg-surface p-2 text-txt-secondary hover:bg-hover disabled:opacity-40" onClick={() => setAno((a) => {
            const na = a + 1
            if (na === now.getFullYear() && mes && mes > now.getMonth() + 1) setMes(null)
            if (na > now.getFullYear()) setMes(null)
            return na
          })} disabled={ano >= now.getFullYear()} aria-label="Próximo ano">
            <ChevronRight className="h-4 w-4" />
          </button>
        </div>

        <div className="mt-5 grid grid-cols-6 gap-2 sm:grid-cols-12">
          {MESES.map((nome, idx) => {
            const m = idx + 1
            const disabled = mesFuturo(m)
            const ativo = mes === m
            return (
              <button
                key={nome}
                type="button"
                disabled={disabled}
                onClick={() => setMes(m)}
                className={[
                  'rounded-sm border-2 px-2 py-2 text-xs font-semibold transition-colors',
                  ativo
                    ? 'border-orange-500 bg-orange-50 text-orange-700 dark:bg-orange-500/10 dark:text-orange-400'
                    : 'border-line bg-surface text-txt-secondary hover:bg-hover',
                  disabled ? 'opacity-40 cursor-not-allowed hover:bg-surface' : '',
                ].join(' ')}
              >
                {nome}
              </button>
            )
          })}
        </div>
      </Card>

      {!periodoSelecionado && (
        <div className="mb-4 rounded-md border border-line bg-bg-subtle px-4 py-3 text-sm text-txt-secondary">
          Selecione o <span className="font-medium text-txt-primary">ano</span> e o <span className="font-medium text-txt-primary">mês</span> para continuar.
        </div>
      )}

      <Card className={`mb-4 p-5 ${!periodoSelecionado ? 'opacity-60 pointer-events-none' : ''}`}>
        <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <h2 className="text-base font-semibold text-txt-primary">Selecione a empresa</h2>
          <div className="w-full sm:w-72">
            <Input label="Buscar empresa" value={buscaEmpresa} onChange={(e) => setBuscaEmpresa(e.target.value)} placeholder="Filtre por nome ou CNPJ" />
          </div>
        </div>

        <div className="overflow-x-auto rounded-md border border-line">
          <table className="min-w-full text-sm">
            <thead className="bg-bg-subtle text-left text-txt-secondary">
              <tr>
                <th className="w-10 px-3 py-2">
                  <input type="checkbox" checked={empresasAptas.length > 0 && empresasAptas.every((e) => selecionadas[e.id])} onChange={toggleTodasEmpresas} aria-label="Selecionar empresas aptas" />
                </th>
                <th className="px-3 py-2 font-medium">Nome</th>
                <th className="px-3 py-2 font-medium">CNPJ</th>
                <th className="px-3 py-2 font-medium">Busca automática</th>
              </tr>
            </thead>
            <tbody>
              {loadingEmpresas ? (
                <tr><td colSpan={4} className="px-3 py-6 text-center text-txt-muted">Carregando empresas...</td></tr>
              ) : empresasFiltradas.length === 0 ? (
                <tr><td colSpan={4} className="px-3 py-6 text-center text-txt-muted">Nenhuma empresa encontrada.</td></tr>
              ) : empresasFiltradas.map((e) => {
                const apta = e.busca_automatica_ativa
                const checked = !!selecionadas[e.id]
                return (
                  <tr key={e.id} className={['border-t border-line', checked ? 'bg-bg-subtle' : 'bg-surface', !apta ? 'opacity-60' : ''].join(' ')}>
                    <td className="px-3 py-2">
                      <input
                        type="checkbox"
                        checked={checked}
                        disabled={!apta}
                        onChange={() => toggleEmpresa(e.id, apta)}
                        title={apta ? undefined : 'Ative a Busca automática do certificado em Configurações para usar o Fechamento de mês.'}
                      />
                    </td>
                    <td className="px-3 py-2 text-txt-primary">
                      <div className="font-medium">{e.nome_exibicao || e.razao_social}</div>
                      {!apta && (
                        <div className="mt-1 text-xs text-txt-muted">
                          Ative a Busca automática do certificado em <a className="underline" href="/configuracoes">Configurações</a> para usar o Fechamento de mês.
                        </div>
                      )}
                    </td>
                    <td className="px-3 py-2 text-txt-secondary tabular-nums">{e.cnpj}</td>
                    <td className="px-3 py-2">
                      {apta ? <span className="text-xs font-medium text-success-fg">Ativa</span> : <span className="text-xs font-medium text-txt-muted">Inativa</span>}
                      {e.ultima_sincronizacao && <div className="text-[11px] text-txt-muted">Última: {new Date(e.ultima_sincronizacao).toLocaleString('pt-BR')}</div>}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </Card>

      <Card className={`mb-4 p-5 ${!periodoSelecionado ? 'opacity-60 pointer-events-none' : ''}`}>
        <h2 className="mb-4 text-base font-semibold text-txt-primary">Escolha quais documentos fiscais</h2>
        <div className="grid gap-4 md:grid-cols-3">
          {GRUPOS.map((grupo) => {
            const algum = grupoTemSelecionado(grupo.tipo)
            return (
              <div key={grupo.tipo} className="rounded-md border border-line bg-surface p-4">
                <div className="mb-3 text-sm font-semibold text-txt-primary">{grupo.titulo}</div>
                <div className="space-y-2">
                  {OPCOES[grupo.tipo].map((op) => {
                    const k = chaveTipo(op)
                    return (
                      <label key={k} className={['flex items-center gap-2 text-sm', op.disabled ? 'text-txt-muted opacity-60' : 'text-txt-secondary'].join(' ')} title={op.tooltip}>
                        <input type="checkbox" checked={!!tiposSelecionados[k]} disabled={op.disabled} onChange={() => toggleTipo(op.tipo, op.categoria)} />
                        <span>{op.label}</span>
                      </label>
                    )
                  })}
                  <div className="border-t border-line pt-2">
                    <label className={['flex items-center gap-2 text-sm', (!algum || foraRetencao) ? 'text-txt-muted opacity-60' : 'text-txt-secondary'].join(' ')}>
                      <input
                        type="checkbox"
                        checked={!!incluirPdf[grupo.tipo] && !foraRetencao}
                        disabled={!algum || foraRetencao}
                        onChange={(e) => setIncluirPdf((p) => ({ ...p, [grupo.tipo]: e.target.checked }))}
                      />
                      <span>Incluir DANFEs em PDF</span>
                    </label>
                    {!algum && <p className="mt-1 text-[11px] text-txt-muted">Marque um tipo do grupo para habilitar.</p>}
                    {foraRetencao && <p className="mt-1 text-[11px] text-txt-muted">Mês fora da retenção de 100 dias: XML e DANFEs em PDF indisponíveis.</p>}
                  </div>
                </div>
              </div>
            )
          })}
        </div>
        <div className="mt-4 rounded-md border border-line bg-bg-subtle px-4 py-3">
          <label className="flex items-start gap-2.5">
            <input
              type="checkbox"
              className="mt-0.5"
              checked={incluirRelatorioPdf}
              onChange={(e) => setIncluirRelatorioPdf(e.target.checked)}
            />
            <span>
              <span className="block text-sm font-medium text-txt-primary">Relatório PDF do fechamento</span>
              <span className="mt-1 block text-xs text-txt-secondary">
                Inclui no pacote ZIP um relatório consolidado com resumo e detalhamento dos documentos. O mesmo relatório também pode ser baixado separadamente, mesmo em meses fora da retenção.
              </span>
            </span>
          </label>
        </div>
      </Card>

      <Card className={`p-5 ${!periodoSelecionado ? 'opacity-60 pointer-events-none' : ''}`}>
        <div className="flex flex-col gap-4 md:flex-row md:items-start md:justify-between">
          <div className="flex-1">
            <h2 className="text-base font-semibold text-txt-primary">Fazer o download</h2>
            <p className="mt-1 text-sm text-txt-secondary">O fechamento usa apenas documentos já baixados pelo sistema. Nenhuma consulta será feita à SEFAZ.</p>

            {(foraRetencao || resumo?.aviso_retencao) && (
              <div className="mt-3 rounded-md border border-warning-border bg-warning-soft px-3 py-2 text-sm text-warning-fg">
                {resumo?.aviso_retencao || 'Este mês passou de 100 dias. Os arquivos XML/PDF não estão mais disponíveis; o download trará somente o relatório com os metadados.'}
              </div>
            )}

            {confirmando && resumo && resumo.total > 0 && (
              <div className="mt-3 rounded-md border border-line bg-bg-subtle px-3 py-3 text-sm text-txt-secondary">
                <p className="font-medium text-txt-primary">Confirme o fechamento antes de baixar:</p>
                <ul className="mt-2 list-disc space-y-1 pl-5">
                  {resumoLinhas.map((l, i) => <li key={i}>{l}</li>)}
                </ul>
                <p className="mt-2 text-xs text-txt-muted">Total: {resumo.total} documento(s). {resumo.total_com_arquivos} com arquivos, {resumo.total_somente_metadados} somente metadados.</p>
                {resumo.incluir_relatorio_pdf && (
                  <p className="mt-1 text-xs text-txt-muted">O pacote incluirá também o relatório consolidado em PDF (resumo e detalhamento dos documentos).</p>
                )}
              </div>
            )}

            {resumo && resumo.partes.length > 0 && (
              <div className="mt-4 rounded-md border border-line bg-surface px-3 py-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-sm font-medium text-txt-primary">Partes para download</p>
                  <span className="text-xs text-txt-muted">
                    Até {resumo.tamanho_parte} notas por parte, na ordem de emissão (mais antigas primeiro).
                  </span>
                </div>
                <div className="mt-3 space-y-4">
                  {partesAgrupadas.map((grupo) => (
                    <div key={grupo.key}>
                      <p className="text-sm font-semibold text-txt-primary">
                        {grupo.tipoLabel} {grupo.categoriaLabel} — {grupo.total} nota(s)
                      </p>
                      <ul className="mt-2 space-y-2">
                        {grupo.partes.map((parte) => {
                          const chave = chaveParte(parte)
                          const baixandoEsta = parteBaixando === chave
                          const diasTexto = resumirDias(parte.dias, mes ?? 1)
                          return (
                            <li key={chave} className="flex flex-col gap-2 rounded-sm border border-line bg-bg-subtle px-3 py-2 sm:flex-row sm:items-center sm:justify-between">
                              <div className="text-sm text-txt-secondary">
                                <span className="font-medium text-txt-primary">{parte.rotulo}</span>
                                <span> — {parte.total} nota(s)</span>
                                <span className="block text-xs text-txt-muted">Dias: {diasTexto}</span>
                              </div>
                              <Button
                                variant="secondary"
                                onClick={() => handleBaixarParte(parte)}
                                disabled={!podeBaixar || (ocupado && !baixandoEsta)}
                                loading={baixandoEsta}
                                aria-label={`Baixar ${parte.rotulo} de ${grupo.tipoLabel} ${grupo.categoriaLabel}`}
                              >
                                {!baixandoEsta && <Download className="h-4 w-4" />}
                                Baixar {parte.rotulo}
                              </Button>
                            </li>
                          )
                        })}
                      </ul>
                    </div>
                  ))}
                </div>
                {incluirPdfPayload && (
                  <p className="mt-3 text-xs text-txt-muted">Com DANFEs em PDF habilitado, cada parte pode incluir até 200 documentos com arquivo.</p>
                )}
              </div>
            )}

            {erro && <div className="mt-3 rounded-md border border-danger-border bg-danger-soft px-3 py-2 text-sm text-danger-fg">{erro}</div>}

            {baixando && <p className="mt-3 text-xs text-txt-muted">A primeira geração pode demorar um pouco (inicialização do serviço). Aguarde...</p>}
            {baixandoRelatorioPdf && <p className="mt-3 text-xs text-txt-muted">Gerando o relatório PDF do fechamento. Aguarde...</p>}
            {baixandoExcel && <p className="mt-3 text-xs text-txt-muted">Gerando o relatório Excel do fechamento. Aguarde...</p>}
            {baixandoAmbos && <p className="mt-3 text-xs text-txt-muted">Gerando os relatórios Excel e PDF do fechamento. Aguarde...</p>}
          </div>

          <div className="flex flex-wrap items-center gap-3">
            {confirmando && !ocupado && (
              <Button variant="secondary" onClick={() => { setConfirmando(false); setResumo(null) }}>Cancelar</Button>
            )}
            <Button
              variant="secondary"
              onClick={handleBaixarRelatorioExcel}
              disabled={!podeBaixarRelatorio}
              loading={baixandoExcel}
              aria-label="Baixar relatório Excel do fechamento"
            >
              {!baixandoExcel && <FileSpreadsheet className="h-4 w-4" />}
              Relatório Excel
            </Button>
            <Button
              variant="secondary"
              onClick={handleBaixarRelatorioPdf}
              disabled={!podeBaixarRelatorio}
              loading={baixandoRelatorioPdf}
              aria-label="Baixar relatório PDF do fechamento"
            >
              {!baixandoRelatorioPdf && <FileText className="h-4 w-4" />}
              Relatório PDF
            </Button>
            <Button
              variant="secondary"
              onClick={handleBaixarAmbosRelatorios}
              disabled={!podeBaixarRelatorio}
              loading={baixandoAmbos}
              aria-label="Baixar relatórios PDF e Excel do fechamento"
            >
              {!baixandoAmbos && <Package className="h-4 w-4" />}
              Baixar ambos relatórios
            </Button>
            <Button onClick={handleBaixar} disabled={!podeBaixar || gerandoRelatorio || parteBaixando !== null} loading={baixando} aria-label={confirmando ? 'Confirmar e baixar fechamento' : 'Calcular fechamento'}>
              {!baixando && <Download className="h-4 w-4" />}
              {confirmando ? 'Confirmar e baixar' : 'Baixar'}
            </Button>
          </div>
        </div>
      </Card>
    </div>
  )
}
