import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { addDaysIso, brTodayIso, formatBrDate } from './historyShared'

const {
  listMock,
  listActorsMock,
  exportCategoriesMock,
  exportFileMock,
  toastSuccessMock,
} = vi.hoisted(() => ({
  listMock: vi.fn(),
  listActorsMock: vi.fn(),
  exportCategoriesMock: vi.fn(),
  exportFileMock: vi.fn(),
  toastSuccessMock: vi.fn(),
}))

vi.mock('@/design-system', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/design-system')>()
  return {
    ...actual,
    useToast: () => ({
      success: toastSuccessMock,
      error: vi.fn(),
      info: vi.fn(),
      warning: vi.fn(),
      toast: vi.fn(),
      clear: vi.fn(),
    }),
  }
})

vi.mock('@/services/history.service', () => ({
  historyService: {
    list: listMock,
    listActors: listActorsMock,
    get: vi.fn(),
    exportCategories: exportCategoriesMock,
    exportFile: exportFileMock,
    listNotifications: vi.fn(),
    markNotificationRead: vi.fn(),
    markAllNotificationsRead: vi.fn(),
    recordTermsAccepted: vi.fn(),
  },
}))

import { HistoryPage } from './HistoryPage'

const categoriesDefault = {
  categories: [
    { module: 'acesso', label: 'Acesso', count: 12 },
    { module: 'documentos', label: 'Documentos', count: 84 },
    { module: 'empresas', label: 'Empresas', count: 3 },
  ],
  total: 99,
}

function renderPage() {
  return render(
    <MemoryRouter>
      <HistoryPage />
    </MemoryRouter>,
  )
}

async function openExportDialog(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole('button', { name: /Exportar/i }))
  const dialog = await screen.findByRole('dialog', { name: 'Exportar histórico de ações' })
  await waitFor(() => {
    expect(within(dialog).getByRole('checkbox', { name: 'Documentos (84)' })).toBeInTheDocument()
  })
  return dialog
}

describe('HistoryPage exportação', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    listMock.mockResolvedValue({ items: [], total: 0, limit: 30, offset: 0 })
    listActorsMock.mockResolvedValue([{ id: 'u1', name: 'Ana', email: 'ana@x.com' }])
    exportCategoriesMock.mockResolvedValue(categoriesDefault)
    exportFileMock.mockResolvedValue(undefined)
  })

  it('abre o modal sem baixar e mostra período, categorias, resumo e formato', async () => {
    const user = userEvent.setup()
    renderPage()

    const dialog = await openExportDialog(user)

    expect(exportFileMock).not.toHaveBeenCalled()
    expect(
      within(dialog).getByText('Escolha o que deseja incluir no arquivo.'),
    ).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: '7 dias' })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
    expect(within(dialog).getByRole('checkbox', { name: 'Acesso (12)' })).toBeChecked()
    expect(within(dialog).getByRole('checkbox', { name: 'Documentos (84)' })).toBeChecked()
    expect(within(dialog).getByRole('checkbox', { name: 'Empresas (3)' })).toBeChecked()
    expect(within(dialog).getByRole('radio', { name: 'Excel (.xlsx)' })).toBeChecked()

    const today = brTodayIso()
    const start = addDaysIso(today, -7)
    expect(
      within(dialog).getByText(
        `Serão exportados 99 registros de Acesso, Documentos e Empresas, de ${formatBrDate(
          start,
        )} a ${formatBrDate(today)}, em formato Excel.`,
      ),
    ).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: 'Exportar 99 registros' })).toBeEnabled()

    // Troca de formato atualiza o resumo.
    await user.click(within(dialog).getByRole('radio', { name: 'CSV' }))
    expect(within(dialog).getByText(/em formato CSV\.$/)).toBeInTheDocument()

    // Desmarcar categoria reduz contagem e resumo.
    await user.click(within(dialog).getByRole('checkbox', { name: 'Empresas (3)' }))
    expect(within(dialog).getByRole('button', { name: 'Exportar 96 registros' })).toBeEnabled()
    expect(
      within(dialog).getByText(/Serão exportados 96 registros de Acesso e Documentos,/),
    ).toBeInTheDocument()

    // Limpar seleção desabilita exportação e exibe mensagem.
    await user.click(within(dialog).getByRole('button', { name: 'Limpar seleção' }))
    expect(within(dialog).getAllByText('Selecione ao menos uma categoria.').length).toBeGreaterThan(0)
    expect(within(dialog).getByRole('button', { name: 'Exportar 0 registros' })).toBeDisabled()

    await user.click(within(dialog).getByRole('button', { name: 'Selecionar todas' }))
    expect(within(dialog).getByRole('button', { name: 'Exportar 99 registros' })).toBeEnabled()
  })

  it('atualiza contagens e resumo ao trocar o período', async () => {
    const user = userEvent.setup()
    exportCategoriesMock.mockImplementation(async (filters: { period?: string }) => {
      if (filters.period === 'today') {
        return {
          categories: [
            { module: 'acesso', label: 'Acesso', count: 1 },
            { module: 'documentos', label: 'Documentos', count: 2 },
            { module: 'empresas', label: 'Empresas', count: 0 },
          ],
          total: 3,
        }
      }
      return categoriesDefault
    })
    renderPage()

    const dialog = await openExportDialog(user)
    await user.click(within(dialog).getByRole('button', { name: 'Hoje' }))

    await waitFor(() => {
      expect(within(dialog).getByRole('checkbox', { name: 'Documentos (2)' })).toBeInTheDocument()
    })
    expect(
      within(dialog).getByText(/Serão exportados 3 registros de Acesso e Documentos,/),
    ).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: 'Exportar 3 registros' })).toBeEnabled()
    expect(exportCategoriesMock).toHaveBeenLastCalledWith({ period: 'today' })
  })

  it('valida datas personalizadas e bloqueia exportação inválida', async () => {
    const user = userEvent.setup()
    renderPage()
    const dialog = await openExportDialog(user)
    const today = brTodayIso()

    await user.click(within(dialog).getByRole('button', { name: 'Personalizado' }))
    const fromInput = within(dialog).getByLabelText('Data inicial') as HTMLInputElement
    const toInput = within(dialog).getByLabelText('Data final') as HTMLInputElement

    expect(
      within(dialog).getByText(`${formatBrDate(today)} a ${formatBrDate(today)}`),
    ).toBeInTheDocument()

    // Data final anterior à inicial.
    fireEvent.change(fromInput, { target: { value: addDaysIso(today, -2) } })
    fireEvent.change(toInput, { target: { value: addDaysIso(today, -5) } })
    expect(
      await within(dialog).findByText(
        'A data final deve ser igual ou posterior à data inicial.',
      ),
    ).toBeInTheDocument()
    expect(within(dialog).getByText('Informe um período válido para continuar.')).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: /Exportar \d/ })).toBeDisabled()

    // Data final futura.
    fireEvent.change(fromInput, { target: { value: today } })
    fireEvent.change(toInput, { target: { value: addDaysIso(today, 1) } })
    expect(
      await within(dialog).findByText('A data final não pode ser futura.'),
    ).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: /Exportar \d/ })).toBeDisabled()

    // Datas válidas voltam a carregar contagens.
    fireEvent.change(toInput, { target: { value: today } })
    await waitFor(() => {
      expect(within(dialog).getByRole('checkbox', { name: 'Documentos (84)' })).toBeInTheDocument()
    })
    expect(exportCategoriesMock).toHaveBeenLastCalledWith({
      period: 'custom',
      date_from: today,
      date_to: today,
    })
    expect(within(dialog).getByRole('button', { name: 'Exportar 99 registros' })).toBeEnabled()
  })

  it('exibe filtros ativos, aplica por padrão e permite desligar', async () => {
    const user = userEvent.setup()
    exportFileMock.mockImplementation(
      () =>
        new Promise<void>((resolve) => {
          resolveExport = resolve
        }),
    )
    let resolveExport: (() => void) | undefined
    renderPage()

    await user.click(screen.getByRole('button', { name: 'Filtros' }))
    await user.selectOptions(screen.getByLabelText('Resultado'), 'falha')

    const dialog = await openExportDialog(user)
    expect(within(dialog).getByText('Resultado: Falha')).toBeInTheDocument()
    const filterSwitch = within(dialog).getByRole('switch', {
      name: 'Aplicar os filtros atuais na exportação',
    })
    expect(filterSwitch).toHaveAttribute('aria-checked', 'true')
    expect(exportCategoriesMock).toHaveBeenLastCalledWith({ period: '7d', result: 'falha' })
    expect(within(dialog).getByText(/com os filtros atuais, em formato Excel\./)).toBeInTheDocument()

    // Desligar filtros refaz contagem sem o filtro e remove do resumo.
    await user.click(filterSwitch)
    await waitFor(() => {
      expect(exportCategoriesMock).toHaveBeenLastCalledWith({ period: '7d' })
    })
    expect(filterSwitch).toHaveAttribute('aria-checked', 'false')
    expect(
      within(dialog).queryByText(/com os filtros atuais/),
    ).not.toBeInTheDocument()

    // Ligar de novo e exportar.
    await user.click(filterSwitch)
    await waitFor(() => {
      expect(exportCategoriesMock).toHaveBeenLastCalledWith({ period: '7d', result: 'falha' })
    })
    await user.click(within(dialog).getByRole('button', { name: 'Exportar 99 registros' }))

    const today = brTodayIso()
    const start = addDaysIso(today, -7)
    const filename = `historico-acoes_${start}_a_${today}.xlsx`
    expect(exportFileMock).toHaveBeenCalledWith(
      {
        period: '7d',
        modules: ['acesso', 'documentos', 'empresas'],
        format: 'xlsx',
        result: 'falha',
      },
      filename,
    )
    expect(within(dialog).getByRole('button', { name: 'Gerando arquivo...' })).toBeDisabled()
    expect(within(dialog).getByRole('button', { name: 'Hoje' })).toBeDisabled()

    await act(async () => {
      resolveExport?.()
    })
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    })
    expect(toastSuccessMock).toHaveBeenCalledWith(`Exportação concluída: ${filename}`)
  })

  it('mantém o modal aberto em caso de erro, preserva seleção e permite tentar novamente', async () => {
    const user = userEvent.setup()
    exportFileMock
      .mockRejectedValueOnce(new Error('Não foi possível gerar o arquivo.'))
      .mockResolvedValueOnce(undefined)
    renderPage()
    const dialog = await openExportDialog(user)

    await user.click(within(dialog).getByRole('radio', { name: 'PDF' }))
    await user.click(within(dialog).getByRole('checkbox', { name: 'Empresas (3)' }))
    await user.click(within(dialog).getByRole('button', { name: 'Exportar 96 registros' }))

    expect(await within(dialog).findByText('Não foi possível gerar o arquivo.')).toBeInTheDocument()
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(within(dialog).getByRole('radio', { name: 'PDF' })).toBeChecked()
    expect(within(dialog).getByRole('checkbox', { name: 'Empresas (3)' })).not.toBeChecked()

    await user.click(within(dialog).getByRole('button', { name: 'Tentar novamente' }))
    await waitFor(() => {
      expect(exportFileMock).toHaveBeenCalledTimes(2)
    })
    const today = brTodayIso()
    const start = addDaysIso(today, -7)
    expect(exportFileMock).toHaveBeenLastCalledWith(
      {
        period: '7d',
        modules: ['acesso', 'documentos'],
        format: 'pdf',
      },
      `historico-acoes_${start}_a_${today}.pdf`,
    )
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    })
    expect(toastSuccessMock).toHaveBeenCalledWith(
      `Exportação concluída: historico-acoes_${start}_a_${today}.pdf`,
    )
  })

  it('mostra estado sem registros e desabilita exportação', async () => {
    const user = userEvent.setup()
    exportCategoriesMock.mockResolvedValue({
      categories: [{ module: 'acesso', label: 'Acesso', count: 0 }],
      total: 0,
    })
    renderPage()
    const dialog = await openExportDialogForZero(user)

    expect(
      within(dialog).getByText('Nenhum registro encontrado com essas opções.'),
    ).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: 'Exportar 0 registros' })).toBeDisabled()
  })
})

async function openExportDialogForZero(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole('button', { name: /Exportar/i }))
  const dialog = await screen.findByRole('dialog', { name: 'Exportar histórico de ações' })
  await waitFor(() => {
    expect(within(dialog).getByRole('checkbox', { name: 'Acesso (0)' })).toBeInTheDocument()
  })
  return dialog
}
