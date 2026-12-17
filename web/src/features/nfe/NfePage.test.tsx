import { act, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { NfePage } from './NfePage'

vi.mock('@/design-system', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/design-system')>()
  return {
    ...actual,
    useToast: () => ({
      success: vi.fn(),
      error: vi.fn(),
      info: vi.fn(),
    }),
  }
})

const mocks = vi.hoisted(() => ({
  config: vi.fn(),
  throttle: vi.fn(),
  list: vi.fn(),
  startDownload: vi.fn(),
  getJob: vi.fn(),
  cancelJob: vi.fn(),
  resumeJob: vi.fn(),
}))

vi.mock('@/services/nfe.service', () => ({
  nfeService: {
    config: mocks.config,
    throttle: mocks.throttle,
    list: mocks.list,
    startDownload: mocks.startDownload,
    getJob: mocks.getJob,
    cancelJob: mocks.cancelJob,
    resumeJob: mocks.resumeJob,
  },
  formatarChaveNfe: (chave: string) => chave,
  formatarDataNfe: (data: string | null) => data ?? '—',
}))

vi.mock('@/features/empresas/CompanyProvider', () => ({
  useCompany: () => ({
    companies: [{ id: 'empresa-a', nomeExibicao: 'Empresa A', razaoSocial: 'Empresa A' }],
    selectedCompanyId: 'empresa-a',
    selectCompany: vi.fn(),
  }),
}))

vi.mock('@/features/download/DownloadGuard', () => ({
  useDownloadGuard: () => ({ beginDownload: vi.fn(), endDownload: vi.fn() }),
}))

vi.mock('./ImportXmlButton', () => ({
  ImportXmlButton: () => null,
}))

const jobBase = {
  id: 'job-1',
  progresso: 23,
  baixadas: 0,
  ja_existiam: 0,
  erros: 1,
  nsuIni: 0,
  nsuFim: 0,
}

async function flushPromises() {
  await act(async () => {
    await Promise.resolve()
    await Promise.resolve()
    await Promise.resolve()
  })
}

async function iniciarBusca() {
  render(
    <MemoryRouter>
      <NfePage />
    </MemoryRouter>,
  )
  await flushPromises()
  const botao = screen.getByRole('button', { name: /Buscar NF-e/i })
  expect(botao).not.toBeDisabled()
  fireEvent.click(botao)
  await flushPromises()
}

describe('NfePage — andamento da busca', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: false })
    mocks.config.mockResolvedValue({ habilitado: true, ambiente: 'homologacao' })
    mocks.throttle.mockResolvedValue({
      liberadoEm: null,
      liberadoAs: null,
      bloqueado: false,
      ultimoCstat: null,
      consecutive656: 0,
      motivo: null,
      pausado: false,
    })
    mocks.list.mockResolvedValue([])
    mocks.cancelJob.mockResolvedValue(undefined)
    mocks.resumeJob.mockResolvedValue(undefined)
    mocks.startDownload.mockResolvedValue({ ...jobBase, status: 'executando', mensagem: null, log: null })
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.clearAllMocks()
  })

  it('mostra a causa da falha na área de andamento e no log', async () => {
    mocks.getJob.mockResolvedValue({
      ...jobBase,
      status: 'falhou',
      mensagem: 'O CNPJ cadastrado para esta empresa é inválido. Corrija em Empresas.',
      log: '[0] Consultando...\nFalha: O CNPJ cadastrado para esta empresa é inválido.',
    })

    await iniciarBusca()
    await act(async () => {
      vi.advanceTimersByTime(1200)
      await Promise.resolve()
      await Promise.resolve()
      await Promise.resolve()
    })

    expect(screen.getByText('23% · falhou')).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('Busca não concluída')
    expect(screen.getByRole('alert')).toHaveTextContent(
      'O CNPJ cadastrado para esta empresa é inválido. Corrija em Empresas.',
    )
    expect(screen.getByText(/Falha: O CNPJ cadastrado/)).toBeInTheDocument()
  })

  it('permite ver todos os meses e voltar ao filtro mensal', async () => {
    render(
      <MemoryRouter>
        <NfePage />
      </MemoryRouter>,
    )
    await flushPromises()

    expect(mocks.list).toHaveBeenCalledWith(
      'empresa-a',
      expect.stringMatching(/^\d{4}-\d{2}$/),
    )
    expect(screen.getByText(/Nenhuma NF-e encontrada no mês selecionado/)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Todos os meses' }))
    await flushPromises()

    expect(mocks.list).toHaveBeenLastCalledWith('empresa-a', '')
    expect(
      screen.getByText('Nenhuma NF-e encontrada ainda. Clique em Buscar NF-e para consultar.'),
    ).toBeInTheDocument()
    expect(screen.getByText('Exibindo NF-e armazenadas de todos os meses.')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Escolher mês' }))
    await flushPromises()

    expect(mocks.list).toHaveBeenLastCalledWith(
      'empresa-a',
      expect.stringMatching(/^\d{4}-\d{2}$/),
    )
  })

  it('distingue busca concluída com erros de falha e explica o filtro de mês vazio', async () => {
    mocks.getJob.mockResolvedValue({
      ...jobBase,
      status: 'com_erros',
      progresso: 100,
      mensagem:
        '0 nota(s) nova(s) até o NSU 57600. Houve 2 item(ns) com erro, mas o NSU avançou até 57600; a próxima busca continua do próximo NSU.',
      log: '[57600] XML em quarentena: Chave NF-e incoerente com o XML.',
    })

    await iniciarBusca()
    await act(async () => {
      vi.advanceTimersByTime(1200)
      await Promise.resolve()
      await Promise.resolve()
      await Promise.resolve()
    })

    expect(screen.getByText('100% · concluída com erros')).toBeInTheDocument()
    expect(screen.queryByText(/· falhou/)).not.toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent('Busca concluída com erros')
    expect(screen.getByRole('status')).toHaveTextContent('Houve 2 item(ns) com erro')
    expect(
      screen.getByText(/Nenhuma NF-e encontrada no mês selecionado/),
    ).toHaveTextContent('consulta à SEFAZ é por NSU e pode baixar notas de outros meses')
  })
})
