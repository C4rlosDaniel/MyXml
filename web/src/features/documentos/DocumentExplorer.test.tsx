import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, useSearchParams } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { DocumentItem } from '@/services/documents.service'
import type { Tag } from '@/services/tags.service'

const {
  listMock,
  listQueryMock,
  toastSuccess,
  toastError,
  toastInfo,
  updateTagMock,
  openDanfeMock,
  getDanfeUrlMock,
  downloadDanfeMock,
  tagsListMock,
  bulkTagMock,
  applyTagsMock,
  getJobMock,
  toastMock,
  facetsMock,
  selectionStateMock,
} = vi.hoisted(() => ({
  listMock: vi.fn(),
  listQueryMock: vi.fn(),
  toastSuccess: vi.fn(),
  toastError: vi.fn(),
  toastInfo: vi.fn(),
  updateTagMock: vi.fn(),
  openDanfeMock: vi.fn().mockResolvedValue(undefined),
  getDanfeUrlMock: vi.fn().mockResolvedValue({ url: 'blob:dante', revoke: vi.fn() }),
  downloadDanfeMock: vi.fn().mockResolvedValue(undefined),
  tagsListMock: vi.fn(),
  bulkTagMock: vi.fn().mockResolvedValue(undefined),
  applyTagsMock: vi.fn().mockResolvedValue({
    async: false, affected: 1, added: 1, removed: 0,
    message: 'et-1 adicionada a 1 nota',
    undo: [{ tagId: 'et-1', action: 'remove' }],
  }),
  getJobMock: vi.fn().mockResolvedValue(null),
  toastMock: vi.fn(),
  facetsMock: vi.fn(),
  selectionStateMock: vi.fn().mockResolvedValue({ total: 0, tags: [] }),
}))

vi.mock('@/features/empresas/CompanyProvider', () => ({
  useCompany: () => ({ selectedCompanyId: 'co-1', companies: [], selectedCompany: null }),
}))

vi.mock('@/features/auth/AuthProvider', () => ({
  useAuth: () => ({ profile: { id: 'user-1', role: 'admin' } }),
}))

vi.mock('@/design-system', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/design-system')>()
  return {
    ...actual,
    useToast: () => ({ toast: toastMock, success: toastSuccess, error: toastError, info: toastInfo }),
  }
})

vi.mock('@/services/documents.service', () => ({
  documentsService: {
    list: listMock,
    listQuery: listQueryMock,
    getSyncState: vi.fn().mockResolvedValue({ lastFullSyncAt: null, status: null }),
    downloadZip: vi.fn().mockResolvedValue(undefined),
      facets: facetsMock,
  },
}))

vi.mock('@/services/nfeEmitidas.service', () => ({
  nfeEmitidasService: {
    openDanfe: openDanfeMock,
    getDanfeBlobUrl: getDanfeUrlMock,
    downloadDanfe: downloadDanfeMock,
  },
}))

vi.mock('@/services/tags.service', () => ({
  tagsService: {
    list: tagsListMock,
    create: vi.fn().mockResolvedValue({ id: 'et-2', name: 'nova', color: '#3b82f6' }),
    update: updateTagMock,
    remove: vi.fn().mockResolvedValue(undefined),
    setStatus: vi.fn().mockResolvedValue(undefined),
    apply: applyTagsMock,
    unapply: vi.fn().mockResolvedValue(undefined),
    getJob: getJobMock,
    bulk: bulkTagMock,
    selectionState: selectionStateMock,
  },
}))

import { DocumentExplorer } from './DocumentExplorer'
import { NfeDocumentsPage } from './NfeDocumentsPage'
import { getBreadcrumbs } from '@/features/layout/breadcrumbs'

function doc(numero: string, valor: number): DocumentItem {
  return {
    id: numero,
    companyId: 'co-1',
    documentType: 'nfce',
    tipoLabel: 'NFC-e',
    chave: `3526113072042000010365001000000123${numero.padStart(10, '0')}`.slice(0, 44),
    numero,
    serie: '1',
    emitidaEm: '2026-11-20T10:00:00Z',
    valor,
    situacao: 'autorizada',
    emitenteCnpj: '',
    destinatarioCnpj: '30720420000103',
    emitenteNome: '',
    destinatarioNome: 'Villa Santa Maria',
    storagePath: 'mock.xml',
    xmlDisponivel: true,
    tags: [],
    documentoNivel: 'completo',
  }
}

function UrlProbe() {
  const [sp] = useSearchParams()
  return <span data-testid="url">{sp.toString()}</span>
}

function renderExplorer(entry = '/documentos/nfce') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[entry]}>
        <UrlProbe />
        <DocumentExplorer title="NFC-e" types={['nfce']} />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  listQueryMock.mockRejectedValue(new Error('index off'))
  listMock.mockResolvedValue({ items: [doc('1000', 100), doc('1001', 200)], total: 2, page: 1, pageSize: 15, valorTotal: null, source: 'legacy' })
  tagsListMock.mockResolvedValue([
    { id: 'et-1', companyId: 'co-1', name: 'et-1', color: '#3b82f6', createdAt: '', status: 'ativa', usageCount: 0 },
  ] satisfies Tag[])
  updateTagMock.mockResolvedValue({ id: 'et-1', name: 'renomeada', color: '#22c55e' })
  facetsMock.mockResolvedValue({
    source: 'document_index',
    capabilities: {
      status: true, numero: true, serie: true, valor: true, chave: true, origem: true,
      cfop: true, finalidade: true, eventos: true, nivel: true,
      autorizada_em: true, formas_pagamento: true, consumidor_documento: true,
      tipo_operacao: true, natureza_operacao: true, modalidade_frete: true,
      transportador: true, citada_como: true, competencia: true, municipio: true,
      codigo_servico: true, iss_retido: true, aliquota: true,
      prestador: true, tomador: true, intermediario: true, manifestacao: false,
    },
    manifestacao_enabled: false,
    statuses: [], cfops: [], eventos: [], finalidades: [], niveis: [],
    formas_pagamento: [], tipos_operacao: [], naturezas: [], modalidades_frete: [],
    citadas_como: [], municipios: [], codigos_servico: [], transportadores: [],
  })
  selectionStateMock.mockResolvedValue({ total: 0, tags: [] })
})

describe('DocumentExplorer — pacote (a)', () => {
  it('Ver nota abre modal de detalhes e não navega', async () => {
    renderExplorer()
    await screen.findAllByText('1000 / 1')
    await userEvent.click(screen.getAllByRole('button', { name: 'Ver nota 1000' })[0])
    const dialog = await screen.findByRole('dialog', { name: /Detalhes da nota/i })
    expect(within(dialog).getByText('Chave de acesso')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Baixar XML' })).toBeEnabled()
    expect(screen.getByTestId('url').textContent).not.toContain('detalhe')
  })

  it('esconde o valor total quando o servidor não fornece valor_total', async () => {
    renderExplorer()
    await screen.findAllByText('1000 / 1')
    expect(screen.getByTestId('valor-total')).toHaveTextContent('2 notas')
    expect(screen.getByTestId('valor-total')).not.toHaveTextContent('R$')
    expect(screen.getByTestId('valor-total')).not.toHaveTextContent('indisponível')
  })

  it('mostra o valor total somente quando vem do servidor', async () => {
    listQueryMock.mockResolvedValue({
      items: [doc('1000', 100), doc('1001', 200)], total: 2, page: 1, pageSize: 15,
      valorTotal: 300, source: 'document_index',
    })
    renderExplorer()
    await screen.findAllByText('1000 / 1')
    await waitFor(() =>
      expect(screen.getByTestId('valor-total')).toHaveTextContent('Valor total das 2 notas: R$ 300,00'),
    )
  })

  it('não filtra no cliente por campo e mantém q_field na URL', async () => {
    renderExplorer('/documentos/nfce?q=1000&q_field=numero')
    await screen.findAllByText('1000 / 1')
    expect(screen.getAllByText('1001 / 1').length).toBeGreaterThan(0)
    expect(screen.getByTestId('url').textContent).toContain('q_field=numero')
    expect(listQueryMock).toHaveBeenCalledWith(expect.objectContaining({ qField: 'numero' }))
    expect(screen.getByRole('option', { name: 'Número' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Valor' })).toBeDisabled()
  })

  it('breadcrumb das telas de consulta nunca cai em Página', () => {
    expect(getBreadcrumbs('/documentos/nfe', '?aba=recebidas')).toEqual(['Fiscal', 'NF-e', 'Recebidas'])
    expect(getBreadcrumbs('/documentos/nfe', '?aba=emitidas')).toEqual(['Fiscal', 'NF-e', 'Emitidas'])
    expect(getBreadcrumbs('/documentos/nfce')).toEqual(['Fiscal', 'NFC-e'])
    expect(getBreadcrumbs('/documentos/nfse')).toEqual(['Fiscal', 'NFS-e'])
  })

  it('abas NF-e atualizam a URL e aceitam deep link', async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const { unmount } = render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={['/documentos/nfe']}>
          <UrlProbe />
          <NfeDocumentsPage />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    await screen.findAllByText('1000 / 1')
    expect(screen.getByRole('tab', { name: 'Recebidas' })).toHaveAttribute('aria-selected', 'true')
    await userEvent.click(screen.getByRole('tab', { name: 'Emitidas' }))
    await waitFor(() => expect(screen.getByTestId('url').textContent).toContain('aba=emitidas'))
    unmount()

    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={['/documentos/nfe?aba=emitidas']}>
          <NfeDocumentsPage />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    await screen.findAllByText('1000 / 1')
    expect(screen.getByRole('tab', { name: 'Emitidas' })).toHaveAttribute('aria-selected', 'true')
  })

  it('contador de Filtros ignora o período', async () => {
    renderExplorer()
    await screen.findAllByText('1000 / 1')
    const filtros = screen.getByRole('button', { name: /Abrir filtros avançados/i })
    expect(filtros).toHaveTextContent('Filtros')
    expect(filtros).not.toHaveTextContent('·')
    fireEvent.change(screen.getByLabelText('Período de emissão'), { target: { value: 'personalizado' } })
    fireEvent.change(screen.getByLabelText('Emissão até'), { target: { value: '' } })
    fireEvent.change(screen.getByLabelText('Emissão de'), { target: { value: '2026-01-01' } })
    await waitFor(() => expect(screen.getByText(/Emissão: a partir de/)).toBeInTheDocument())
    expect(filtros).not.toHaveTextContent('·')
  })

  it('Esc fecha o drawer e devolve o foco ao botão Filtros', async () => {
    renderExplorer()
    await screen.findAllByText('1000 / 1')
    const filtros = screen.getByRole('button', { name: /Abrir filtros avançados/i })
    await userEvent.click(filtros)
    expect(await screen.findByRole('dialog', { name: 'Filtros avançados' })).toBeInTheDocument()
    await userEvent.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Filtros avançados' })).not.toBeInTheDocument())
    await waitFor(() => expect(document.activeElement).toBe(filtros))
  })

  it('renomear e trocar cor da etiqueta chama tagsService.update', async () => {
    renderExplorer()
    await screen.findAllByText('1000 / 1')
    await userEvent.click(screen.getAllByRole('checkbox', { name: 'Selecionar 1000' })[0])
    await userEvent.click(screen.getByRole('button', { name: /Etiquetas/i }))
    await userEvent.click(await screen.findByRole('button', { name: 'Gerenciar etiquetas' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Editar et-1' }))
    const input = await screen.findByLabelText('Nome')
    fireEvent.change(input, { target: { value: 'renomeada' } })
    await userEvent.click(screen.getByRole('button', { name: 'Cor #22c55e' }))
    await userEvent.click(screen.getByRole('button', { name: 'Salvar' }))
    await waitFor(() =>
      expect(updateTagMock).toHaveBeenCalledWith('et-1', { name: 'renomeada', color: '#22C55E' }),
    )
  })

  it('filtro de etiqueta usa tag_ids na URL', async () => {
    renderExplorer()
    await screen.findAllByText('1000 / 1')
    await userEvent.click(screen.getByRole('button', { name: /Abrir filtros avançados/i }))
    const dialog = await screen.findByRole('dialog', { name: 'Filtros avançados' })
    await userEvent.click(within(dialog).getByLabelText('et-1'))
    await userEvent.click(within(dialog).getByRole('button', { name: /^Aplicar/ }))
    await waitFor(() => expect(screen.getByTestId('url').textContent).toContain('tag_ids=et-1'))
    expect(screen.getByTestId('url').textContent).not.toContain('&tag=')
  })

  it('DANFE habilitado para notas com XML autorizado', async () => {
    const emitida = { ...doc('2000', 300), documentType: 'nfe_emitida' as const }
    listMock.mockResolvedValue({ items: [emitida], total: 1, page: 1, pageSize: 15, valorTotal: null, source: 'legacy' })
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={['/documentos/nfe?aba=emitidas']}>
          <DocumentExplorer title="NF-e" types={['nfe_emitida']} />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    await screen.findAllByText('2000 / 1')
    await userEvent.click(screen.getAllByRole('button', { name: 'Ver nota 2000' })[0])
    const dialog = await screen.findByRole('dialog', { name: /Detalhes da nota/i })
    const danfe = within(dialog).getByRole('button', { name: /Visualizar DANFE/i })
    expect(danfe).toBeEnabled()
    await userEvent.click(danfe)
    expect(await screen.findByText('DANFE NF-e')).toBeInTheDocument()
  })

  it('sem etiquetas criadas, o painel oferece criar a primeira', async () => {
    tagsListMock.mockResolvedValue([])
    renderExplorer()
    await screen.findAllByText('1000 / 1')
    await userEvent.click(screen.getAllByRole('checkbox', { name: 'Selecionar 1000' })[0])
    await userEvent.click(screen.getByRole('button', { name: /Etiquetas/i }))
    expect(await screen.findByRole('button', { name: 'Criar primeira etiqueta' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Aplicar alterações' })).toBeDisabled()
  })

  it('marca uma etiqueta e aplica citando o nome e a quantidade de notas', async () => {
    renderExplorer()
    await screen.findAllByText('1000 / 1')
    await userEvent.click(screen.getAllByRole('checkbox', { name: 'Selecionar 1000' })[0])
    await userEvent.click(screen.getByRole('button', { name: /Etiquetas/i }))
    const linha = await screen.findByRole('checkbox', { name: 'et-1, não marcada' })
    expect(linha).toHaveAttribute('aria-checked', 'false')
    expect(screen.queryByRole('button', { name: 'Adicionar et-1 a 1 nota' })).not.toBeInTheDocument()
    await userEvent.click(linha)
    expect(linha).toHaveAttribute('aria-checked', 'true')
    await userEvent.click(screen.getByRole('button', { name: 'Adicionar et-1 a 1 nota' }))
    await waitFor(() => expect(applyTagsMock).toHaveBeenCalledWith(expect.objectContaining({
      companyId: 'co-1',
      changes: [expect.objectContaining({ tagId: 'et-1', action: 'add' })],
    })))
    await waitFor(() => expect(toastMock).toHaveBeenCalledWith(expect.objectContaining({
      kind: 'success',
      actions: [expect.objectContaining({ label: 'Desfazer' })],
    })))
  })

  it('erro de carregamento mostra botão Tentar novamente', async () => {
    listMock.mockRejectedValueOnce(new Error('falha de rede'))
    renderExplorer()
    expect(await screen.findByText('Não foi possível carregar os documentos.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /Tentar novamente/i }))
    expect((await screen.findAllByText('1000 / 1')).length).toBeGreaterThan(0)
  })

  it('oferece selecionar todas do periodo e atualiza contador', async () => {
    renderExplorer()
    await screen.findAllByText('1000 / 1')
    const master = screen.getByRole('checkbox', { name: 'Selecionar todas' }) as HTMLInputElement
    expect(master).toBeInTheDocument()
    await userEvent.click(master)
    await waitFor(() => expect(screen.getByRole('checkbox', { name: 'Selecionar todas' })).toBeChecked())
    const txt = screen.getByText(/Selecionadas:/).textContent || ''
    const m = txt.match(/Selecionadas:\s*(\d+)\s*\/\s*(\d+)/)
    expect(m?.[1]).toBe(m?.[2])
    expect(Number(m?.[2])).toBeGreaterThan(0)
    await userEvent.click(screen.getByRole('checkbox', { name: 'Selecionar todas' }))
    await waitFor(() => expect(screen.getByRole('checkbox', { name: 'Selecionar todas' })).not.toBeChecked())
    expect(screen.getByText(/Selecionadas:/).textContent).toMatch(/Selecionadas:\s*0\s*\/\s*\d+/)
  })
})

describe('NF-e — abas Transporte e Citadas', () => {
  it('breadcrumb reconhece as novas abas', () => {
    expect(getBreadcrumbs('/documentos/nfe', '?aba=transporte')).toEqual(['Fiscal', 'NF-e', 'Transporte'])
    expect(getBreadcrumbs('/documentos/nfe', '?aba=citadas')).toEqual(['Fiscal', 'NF-e', 'Citadas'])
  })

  it('renderiza as quatro abas e navega para Transporte e Citadas', async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={['/documentos/nfe']}>
          <UrlProbe />
          <NfeDocumentsPage />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    await screen.findAllByText('1000 / 1')
    expect(screen.getByRole('tab', { name: 'Recebidas' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByRole('tab', { name: 'Transporte' })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Citadas' })).toBeInTheDocument()

    await userEvent.click(screen.getByRole('tab', { name: 'Transporte' }))
    await waitFor(() => expect(screen.getByTestId('url').textContent).toContain('aba=transporte'))
    expect(screen.getByRole('tab', { name: 'Transporte' })).toHaveAttribute('aria-selected', 'true')
    await waitFor(() => expect(listQueryMock).toHaveBeenCalledWith(expect.objectContaining({ aba: 'transporte' })))

    await userEvent.click(screen.getByRole('tab', { name: 'Citadas' }))
    await waitFor(() => expect(screen.getByTestId('url').textContent).toContain('aba=citadas'))
    expect(screen.getByRole('tab', { name: 'Citadas' })).toHaveAttribute('aria-selected', 'true')
  })

  it('deep link direto em Citadas seleciona a aba', async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={['/documentos/nfe?aba=citadas']}>
          <NfeDocumentsPage />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    await screen.findAllByText('1000 / 1')
    expect(screen.getByRole('tab', { name: 'Citadas' })).toHaveAttribute('aria-selected', 'true')
  })
})

describe('Período padrão na Consulta', () => {
  function todayIso() {
    const hoje = new Date()
    hoje.setHours(12, 0, 0, 0)
    return hoje.toISOString().slice(0, 10)
  }

  it.each<[string, 'nfce' | 'nfe_recebida' | 'nfe_emitida' | 'nfse']>([
    ['NFC-e', 'nfce'],
    ['NF-e recebida', 'nfe_recebida'],
    ['NF-e emitida', 'nfe_emitida'],
    ['NFS-e', 'nfse'],
  ])('%s abre com o período Hoje e mantém as demais opções', async (_label, tipo) => {
    listQueryMock.mockResolvedValue({
      items: [], total: 0, page: 1, pageSize: 15, valorTotal: 0, source: 'document_index',
    })
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={['/documentos']}>
          <UrlProbe />
          <DocumentExplorer title="Consulta" types={[tipo]} />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    await waitFor(() => expect(listQueryMock).toHaveBeenCalled())
    expect(screen.getByLabelText('Período de emissão')).toHaveValue('hoje')
    expect(
      screen.getByRole('option', { name: tipo === 'nfce' ? 'Últimos 90 dias' : 'Todo o período' }),
    ).toBeInTheDocument()
    const filtros = listQueryMock.mock.calls[0][0]
    expect(filtros.issueFrom).toBe(todayIso())
    expect(filtros.issueTo).toBe(todayIso())
    expect(filtros.dateField).toBe('emitida_em')
    expect(screen.getByTestId('url').textContent).not.toContain('period=')
  })

  it('trocar para Todo o período remove o corte e limpar o filtro volta para Hoje', async () => {
    listQueryMock.mockResolvedValue({
      items: [], total: 0, page: 1, pageSize: 15, valorTotal: 0, source: 'document_index',
    })
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={['/documentos']}>
          <UrlProbe />
          <DocumentExplorer title="Consulta" types={['nfe_recebida']} />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    await waitFor(() => expect(listQueryMock).toHaveBeenCalled())

    fireEvent.change(screen.getByLabelText('Período de emissão'), { target: { value: 'padrao' } })
    await waitFor(() => expect(listQueryMock.mock.calls.at(-1)?.[0].issueFrom).toBeUndefined())
    expect(screen.getByTestId('url').textContent).toContain('period=padrao')

    await userEvent.click(screen.getByRole('button', { name: /Emissão:/ }))
    await waitFor(() => {
      const ultimo = listQueryMock.mock.calls.at(-1)?.[0]
      expect(ultimo.issueFrom).toBe(todayIso())
      expect(ultimo.issueTo).toBe(todayIso())
    })
    expect(screen.getByLabelText('Período de emissão')).toHaveValue('hoje')
  })
})

describe('Gerenciador de colunas', () => {
  it('busca, oculta e restaura colunas', async () => {
    renderExplorer()
    await screen.findAllByText('1000 / 1')
    await userEvent.click(screen.getByRole('button', { name: 'Colunas' }))
    const painel = await screen.findByRole('dialog', { name: 'Colunas' })

    const busca = within(painel).getByLabelText('Buscar coluna')
    await userEvent.type(busca, 'chave')
    expect(within(painel).getByRole('checkbox', { name: 'Chave de acesso' })).toBeInTheDocument()
    expect(within(painel).queryByRole('checkbox', { name: 'Valor' })).not.toBeInTheDocument()

    fireEvent.change(busca, { target: { value: '' } })
    await userEvent.click(within(painel).getByRole('checkbox', { name: 'Valor' }))
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Valor' })).not.toBeInTheDocument())

    await userEvent.click(within(painel).getByRole('button', { name: 'Restaurar colunas padrão' }))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Valor' })).toBeInTheDocument())
  })
})

describe('Cabeçalho interativo da tabela', () => {
  function headerKeys() {
    return Array.from(document.querySelectorAll('thead th[data-col-key]')).map((th) => th.getAttribute('data-col-key'))
  }

  function bodyRowKeys() {
    const firstRow = document.querySelector('tbody tr')
    return firstRow
      ? Array.from(firstRow.querySelectorAll('td[data-col-key]')).map((td) => td.getAttribute('data-col-key'))
      : []
  }

  it('mostra dica de reorganização, fecha e lembra a escolha no localStorage', async () => {
    const { unmount } = renderExplorer()
    await screen.findAllByText('1000 / 1')

    const dica = screen.getByRole('note')
    expect(dica).toHaveTextContent('Arraste os títulos das colunas para reorganizá-las.')
    await userEvent.click(screen.getByRole('button', { name: 'Fechar dica' }))
    expect(screen.queryByRole('note')).not.toBeInTheDocument()
    expect(localStorage.getItem('myxml-col-hint-dismissed-user-1')).toBe('1')

    unmount()
    renderExplorer()
    await screen.findAllByText('1000 / 1')
    expect(screen.queryByRole('note')).not.toBeInTheDocument()
  })

  it('exibe alças, tooltips, divisores e mantém a seleção fixa na primeira coluna', async () => {
    renderExplorer()
    await screen.findAllByText('1000 / 1')

    expect(headerKeys()[0]).toBe('sel')
    expect(screen.queryByTestId('drag-handle-sel')).not.toBeInTheDocument()
    expect(screen.getByTestId('drag-handle-emissao')).toBeInTheDocument()

    const selHeader = document.querySelector('th[data-col-key="sel"]')
    expect(selHeader).not.toHaveAttribute('aria-grabbed')
    expect(selHeader).not.toHaveAttribute('title', 'Arraste para mover')

    const emissao = screen.getByRole('columnheader', { name: /Emissão/ })
    expect(emissao).toHaveAttribute('title', 'Arraste para mover')
    expect(emissao).toHaveAttribute('aria-grabbed', 'false')
    expect(emissao).toHaveAttribute('tabindex', '0')

    const divisor = screen.getByRole('separator', { name: 'Redimensionar coluna Emissão' })
    expect(divisor).toHaveAttribute('title', 'Arraste para redimensionar')
  })

  it('reordena com Alt + setas, alinha linhas e persiste a ordem', async () => {
    renderExplorer()
    await screen.findAllByText('1000 / 1')
    expect(headerKeys().slice(0, 4)).toEqual(['sel', 'ver', 'emissao', 'numero'])

    const emissao = screen.getByRole('columnheader', { name: /Emissão/ })
    emissao.focus()
    fireEvent.keyDown(emissao, { key: 'ArrowRight', altKey: true })

    await waitFor(() => expect(headerKeys().slice(0, 4)).toEqual(['sel', 'ver', 'numero', 'emissao']))
    expect(bodyRowKeys().slice(0, 4)).toEqual(['sel', 'ver', 'numero', 'emissao'])
    const salvo = JSON.parse(localStorage.getItem('myxml-cols-v3-user-1-nfce-all') || '[]') as string[]
    expect(salvo.indexOf('numero')).toBeLessThan(salvo.indexOf('emissao'))
  })

  it('arrasta coluna com indicador visual e aplica a nova ordem ao soltar', async () => {
    renderExplorer()
    await screen.findAllByText('1000 / 1')

    const emissao = document.querySelector('th[data-col-key="emissao"]') as HTMLTableCellElement
    const numero = document.querySelector('th[data-col-key="numero"]') as HTMLTableCellElement
    emissao.getBoundingClientRect = () => ({ left: 200, right: 312, top: 0, bottom: 40, width: 112, height: 40, x: 200, y: 0, toJSON: () => ({}) })
    numero.getBoundingClientRect = () => ({ left: 312, right: 452, top: 0, bottom: 40, width: 140, height: 40, x: 312, y: 0, toJSON: () => ({}) })

    fireEvent.pointerDown(emissao, { clientX: 240, clientY: 10, pointerId: 1, button: 0, pointerType: 'mouse' })
    fireEvent.pointerMove(window, { clientX: 430, clientY: 10, pointerId: 1, pointerType: 'mouse' })

    await waitFor(() => expect(screen.getByTestId('column-drop-indicator')).toBeInTheDocument())
    expect(emissao.className).toContain('opacity-60')

    fireEvent.pointerUp(window, { clientX: 430, clientY: 10, pointerId: 1, pointerType: 'mouse' })
    await waitFor(() => expect(headerKeys().slice(0, 4)).toEqual(['sel', 'ver', 'numero', 'emissao']))
    expect(bodyRowKeys().slice(0, 4)).toEqual(['sel', 'ver', 'numero', 'emissao'])
  })

  it('redimensiona coluna pelo divisor respeitando o mínimo e persiste a largura', async () => {
    renderExplorer()
    await screen.findAllByText('1000 / 1')

    const divisor = screen.getByRole('separator', { name: 'Redimensionar coluna Número' })
    fireEvent.pointerDown(divisor, { clientX: 300, clientY: 10, pointerId: 1, button: 0, pointerType: 'mouse' })
    fireEvent.pointerMove(window, { clientX: 380, clientY: 10, pointerId: 1, pointerType: 'mouse' })
    fireEvent.pointerUp(window, { clientX: 380, clientY: 10, pointerId: 1, pointerType: 'mouse' })

    await waitFor(() => {
      const larguras = JSON.parse(localStorage.getItem('myxml-cols-v3-user-1-nfce-all:widths') || '{}') as Record<string, number>
      expect(larguras.numero).toBe(220)
    })
    const col = document.querySelector('colgroup col') as HTMLTableColElement
    expect(col).toBeTruthy()

    const divisor2 = screen.getByRole('separator', { name: 'Redimensionar coluna Número' })
    fireEvent.pointerDown(divisor2, { clientX: 300, clientY: 10, pointerId: 2, button: 0, pointerType: 'mouse' })
    fireEvent.pointerMove(window, { clientX: -100, clientY: 10, pointerId: 2, pointerType: 'mouse' })
    fireEvent.pointerUp(window, { clientX: -100, clientY: 10, pointerId: 2, pointerType: 'mouse' })

    await waitFor(() => {
      const larguras = JSON.parse(localStorage.getItem('myxml-cols-v3-user-1-nfce-all:widths') || '{}') as Record<string, number>
      expect(larguras.numero).toBe(80)
    })
  })

  it('restaura colunas padrão e limpa larguras personalizadas', async () => {
    localStorage.setItem('myxml-cols-v3-user-1-nfce-all', JSON.stringify(['ver', 'numero', 'emissao', 'tagAction']))
    localStorage.setItem('myxml-cols-v3-user-1-nfce-all:widths', JSON.stringify({ numero: 260 }))
    renderExplorer()
    await screen.findAllByText('1000 / 1')
    expect(headerKeys().slice(0, 4)).toEqual(['sel', 'ver', 'numero', 'emissao'])

    await userEvent.click(screen.getByRole('button', { name: 'Colunas' }))
    const painel = await screen.findByRole('dialog', { name: 'Colunas' })
    await userEvent.click(within(painel).getByRole('button', { name: 'Restaurar colunas padrão' }))

    await waitFor(() => expect(headerKeys().slice(0, 4)).toEqual(['sel', 'ver', 'emissao', 'numero']))
    await waitFor(() => {
      const larguras = JSON.parse(localStorage.getItem('myxml-cols-v3-user-1-nfce-all:widths') || '{}') as Record<string, number>
      expect(larguras).toEqual({})
    })
  })
})
