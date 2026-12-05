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
}))

vi.mock('@/features/empresas/CompanyProvider', () => ({
  useCompany: () => ({ selectedCompanyId: 'co-1', companies: [], selectedCompany: null }),
}))

vi.mock('@/features/auth/AuthProvider', () => ({
  useAuth: () => ({ profile: { id: 'user-1' } }),
}))

vi.mock('@/design-system', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/design-system')>()
  return {
    ...actual,
    useToast: () => ({ success: toastSuccess, error: toastError, info: toastInfo }),
  }
})

vi.mock('@/services/documents.service', () => ({
  documentsService: {
    list: listMock,
    listQuery: listQueryMock,
    getSyncState: vi.fn().mockResolvedValue({ lastFullSyncAt: null, status: null }),
    downloadZip: vi.fn().mockResolvedValue(undefined),
    exportXlsx: vi.fn().mockResolvedValue(undefined),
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
    apply: vi.fn().mockResolvedValue(undefined),
    unapply: vi.fn().mockResolvedValue(undefined),
    bulk: bulkTagMock,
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
  return render(
    <MemoryRouter initialEntries={[entry]}>
      <UrlProbe />
      <DocumentExplorer title="NFC-e" types={['nfce']} />
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  listQueryMock.mockRejectedValue(new Error('index off'))
  listMock.mockResolvedValue({ items: [doc('1000', 100), doc('1001', 200)], total: 2, page: 1, pageSize: 15, valorTotal: null, source: 'legacy' })
  tagsListMock.mockResolvedValue([
    { id: 'et-1', companyId: 'co-1', name: 'et-1', color: '#3b82f6', createdAt: '' },
  ] satisfies Tag[])
  updateTagMock.mockResolvedValue({ id: 'et-1', name: 'renomeada', color: '#22c55e' })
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
    const { unmount } = render(
      <MemoryRouter initialEntries={['/documentos/nfe']}>
        <UrlProbe />
        <NfeDocumentsPage />
      </MemoryRouter>,
    )
    await screen.findAllByText('1000 / 1')
    expect(screen.getByRole('tab', { name: 'Recebidas' })).toHaveAttribute('aria-selected', 'true')
    await userEvent.click(screen.getByRole('tab', { name: 'Emitidas' }))
    await waitFor(() => expect(screen.getByTestId('url').textContent).toContain('aba=emitidas'))
    unmount()

    render(
      <MemoryRouter initialEntries={['/documentos/nfe?aba=emitidas']}>
        <NfeDocumentsPage />
      </MemoryRouter>,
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
    fireEvent.change(screen.getByLabelText('Período de emissão'), { target: { value: '30' } })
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
    await userEvent.click(await screen.findByRole('menuitem', { name: 'Gerenciar etiquetas' }))
    const input = await screen.findByLabelText('Nome da etiqueta et-1')
    fireEvent.change(input, { target: { value: 'renomeada' } })
    await userEvent.click(screen.getByRole('button', { name: 'Cor #22c55e para et-1' }))
    await userEvent.click(screen.getByRole('button', { name: 'Salvar' }))
    await waitFor(() =>
      expect(updateTagMock).toHaveBeenCalledWith('et-1', { name: 'renomeada', color: '#22c55e' }),
    )
  })

  it('filtro de etiqueta usa tag_ids na URL', async () => {
    renderExplorer()
    await screen.findAllByText('1000 / 1')
    await userEvent.click(screen.getByRole('button', { name: /Abrir filtros avançados/i }))
    const dialog = await screen.findByRole('dialog', { name: 'Filtros avançados' })
    await userEvent.click(within(dialog).getByLabelText('et-1'))
    await userEvent.click(within(dialog).getByRole('button', { name: 'Aplicar' }))
    await waitFor(() => expect(screen.getByTestId('url').textContent).toContain('tag_ids=et-1'))
    expect(screen.getByTestId('url').textContent).not.toContain('&tag=')
  })

  it('DANFE habilitado para NF-e emitida e desabilitado para outros tipos', async () => {
    const emitida = { ...doc('2000', 300), documentType: 'nfe_emitida' as const }
    listMock.mockResolvedValue({ items: [emitida], total: 1, page: 1, pageSize: 15, valorTotal: null, source: 'legacy' })
    render(
      <MemoryRouter initialEntries={['/documentos/nfe?aba=emitidas']}>
        <DocumentExplorer title="NF-e" types={['nfe_emitida']} />
      </MemoryRouter>,
    )
    await screen.findAllByText('2000 / 1')
    await userEvent.click(screen.getAllByRole('button', { name: 'Ver nota 2000' })[0])
    const dialog = await screen.findByRole('dialog', { name: /Detalhes da nota/i })
    const danfe = within(dialog).getByRole('button', { name: /DANFE/i })
    expect(danfe).toBeEnabled()
    await userEvent.click(danfe)
    await waitFor(() => expect(getDanfeUrlMock).toHaveBeenCalledWith('2000'))
    expect(await screen.findByTitle('DANFE')).toBeInTheDocument()
  })

  it('sem etiquetas criadas, o menu mostra apenas Gerenciar etiquetas', async () => {
    tagsListMock.mockResolvedValue([])
    renderExplorer()
    await screen.findAllByText('1000 / 1')
    await userEvent.click(screen.getAllByRole('checkbox', { name: 'Selecionar 1000' })[0])
    await userEvent.click(screen.getByRole('button', { name: /Etiquetas/i }))
    expect(await screen.findByRole('menuitem', { name: 'Gerenciar etiquetas' })).toBeInTheDocument()
    expect(screen.queryByRole('menuitem', { name: 'Aplicar etiqueta' })).not.toBeInTheDocument()
    expect(screen.queryByRole('menuitem', { name: 'Remover etiqueta' })).not.toBeInTheDocument()
  })

  it('Aplicar/Remover etiqueta só aparecem depois que uma etiqueta é selecionada', async () => {
    renderExplorer()
    await screen.findAllByText('1000 / 1')
    await userEvent.click(screen.getAllByRole('checkbox', { name: 'Selecionar 1000' })[0])
    await userEvent.click(screen.getByRole('button', { name: /Etiquetas/i }))
    expect(await screen.findByRole('menuitemradio', { name: 'et-1' })).toBeInTheDocument()
    expect(screen.queryByRole('menuitem', { name: 'Aplicar etiqueta' })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('menuitemradio', { name: 'et-1' }))
    expect(await screen.findByRole('menuitem', { name: 'Aplicar etiqueta' })).toBeInTheDocument()
    expect(screen.getByRole('menuitem', { name: 'Remover etiqueta' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('menuitem', { name: 'Aplicar etiqueta' }))
    await waitFor(() => expect(bulkTagMock).toHaveBeenCalledWith('co-1', expect.any(Array), ['et-1'], 'apply'))
  })

  it('erro de carregamento mostra botão Tentar novamente', async () => {
    listMock.mockRejectedValueOnce(new Error('falha de rede'))
    renderExplorer()
    expect(await screen.findByText('Não foi possível carregar os documentos.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /Tentar novamente/i }))
    expect((await screen.findAllByText('1000 / 1')).length).toBeGreaterThan(0)
  })
})
