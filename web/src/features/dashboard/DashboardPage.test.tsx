import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { FileText } from 'lucide-react'
import { DashboardPage, StatCard, type CardState } from './DashboardPage'

vi.mock('@/design-system', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/design-system')>()
  return { ...actual, useToast: () => ({ success: vi.fn() }) }
})

const mocks = vi.hoisted(() => ({
  list: vi.fn(),
  getSyncState: vi.fn(),
  certificateStatus: vi.fn(),
  syncConfig: vi.fn(),
  companyId: 'empresa-a',
}))

vi.mock('@/features/auth/AuthProvider', () => ({ useAuth: () => ({ profile: { id: 'user-1', role: 'admin' } }) }))
vi.mock('@/features/empresas/CompanyProvider', () => ({
  useCompany: () => ({
    selectedCompanyId: mocks.companyId,
    selectedCompany: { id: mocks.companyId, nomeExibicao: 'Empresa', razaoSocial: 'Empresa', cnpj: '12345678000190' },
  }),
}))
vi.mock('@/services/documents.service', () => ({
  documentsService: { list: mocks.list, getSyncState: mocks.getSyncState },
}))
vi.mock('@/services/cadastros.service', () => ({
  cadastrosService: { getCertificateStatus: mocks.certificateStatus },
}))
vi.mock('@/services/sync.service', () => ({ syncService: { config: mocks.syncConfig } }))
vi.mock('@/services/nfe.service', () => ({ nfeService: { certificateCheck: vi.fn() } }))

function renderStatCard(state: CardState, value = '0', hint = 'Não cadastrado', onRetry = vi.fn()) {
  const view = render(<StatCard label="Certificado A1" value={value} hint={hint} icon={FileText} state={state} onRetry={onRetry} />)
  return { ...view, onRetry }
}

function renderDashboard() {
  return render(<MemoryRouter><DashboardPage /></MemoryRouter>)
}

function indicadores() {
  return screen.getByLabelText('Indicadores')
}

beforeEach(() => {
  vi.clearAllMocks()
  Object.defineProperty(window, 'matchMedia', {
    writable: true,
    value: vi.fn().mockReturnValue({ matches: true, media: '', addEventListener: vi.fn(), removeEventListener: vi.fn() }),
  })
  mocks.companyId = 'empresa-a'
  mocks.list.mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 50 })
  mocks.getSyncState.mockResolvedValue({ lastFullSyncAt: null, status: null })
  mocks.certificateStatus.mockResolvedValue({ cadastrado: false })
  mocks.syncConfig.mockResolvedValue({ autoSyncEnabled: false })
})

describe('StatCard', () => {
  it('loading mostra skeleton sem valor padrão, apoio falso, nem texto real', () => {
    const { container } = renderStatCard('loading', 'R$ 0,00', 'Cadastre em Cadastros')
    expect(container.querySelector('[aria-busy="true"]')).not.toBeNull()
    expect(container.querySelectorAll('.skeleton-shimmer').length).toBeGreaterThan(0)
    expect(container.querySelector('.skeleton-shimmer')).toHaveAttribute('aria-hidden', 'true')
    expect(container.querySelector('.motion-reduce\\:animate-none')).not.toBeNull()
    expect(container.textContent).not.toContain('R$ 0,00')
    expect(container.textContent).not.toContain('Não cadastrado')
    expect(container.textContent).not.toContain('Inativa')
    expect(container.textContent).not.toContain('Cadastre em Cadastros')
    expect(screen.getByText('Certificado A1')).toBeInTheDocument()
  })

  it('loaded exibe valor real inclusive vazio legítimo', () => {
    renderStatCard('loaded', '0', 'Não cadastrado')
    expect(screen.getByText('0')).toBeInTheDocument()
    expect(screen.getByText('Não cadastrado')).toBeInTheDocument()
  })

  it('erro discreto + Tentar novamente, sem valor padrão', async () => {
    const { container, onRetry } = renderStatCard('error', '0', 'Cadastre em Cadastros')
    expect(screen.getByRole('alert')).toHaveTextContent('Não foi possível carregar')
    expect(screen.queryByText('Não cadastrado')).not.toBeInTheDocument()
    expect(container.textContent).not.toContain('R$ 0,00')
    await userEvent.click(screen.getByRole('button', { name: /Tentar novamente/i }))
    expect(onRetry).toHaveBeenCalledTimes(1)
  })

  it('cards independentes: um carregando, outro carregado', () => {
    render(
      <>
        <StatCard label="Documentos no sistema" value="0" hint="x" icon={FileText} state="loaded" />
        <StatCard label="Certificado A1" value="Ativo" hint="x" icon={FileText} state="loading" />
      </>,
    )
    expect(screen.getByText('0')).toBeInTheDocument()
    expect(screen.queryByText('Não cadastrado')).not.toBeInTheDocument()
  })
})

describe('Dashboard — escopo por empresa e carga', () => {
  it('empresa legítima vazia mostra 0 / Não cadastrado / Inativa só após resposta', async () => {
    renderDashboard()
    const area = indicadores()
    expect(within(area).queryByText('0')).not.toBeInTheDocument()
    expect(within(area).queryByText('Não cadastrado')).not.toBeInTheDocument()
    expect(within(area).queryByText('Inativa')).not.toBeInTheDocument()
    expect(within(area).queryByText(/R\$\s*0,00/)).not.toBeInTheDocument()
    await waitFor(() => expect(within(area).getAllByText('0').length).toBeGreaterThan(0))
    expect(within(area).getAllByText(/R\$\s*0,00/).length).toBeGreaterThan(0)
    expect(within(area).getAllByText('Não cadastrado').length).toBeGreaterThan(0)
    expect(within(area).getAllByText('Inativa').length).toBeGreaterThan(0)
  })

  it('troca de empresa limpa valores antigos e resposta atrasada não sobrescreve', async () => {
    let resolveOld!: (value: unknown) => void
    const oldPromise = new Promise((resolve) => { resolveOld = resolve })
    mocks.list.mockImplementation((filtros: { companyId: string }) => {
      if (filtros.companyId === 'empresa-a') return oldPromise
      return Promise.resolve({ items: [], total: 0, page: 1, pageSize: 50 })
    })
    const view = renderDashboard()
    expect(mocks.list).toHaveBeenCalledWith(expect.objectContaining({ companyId: 'empresa-a' }))

    mocks.companyId = 'empresa-b'
    view.rerender(<MemoryRouter><DashboardPage /></MemoryRouter>)
    await waitFor(() => expect(within(indicadores()).getAllByText('0').length).toBeGreaterThan(0))

    resolveOld({ items: [], total: 999, page: 1, pageSize: 50 })
    await Promise.resolve()
    expect(within(indicadores()).queryByText('999')).not.toBeInTheDocument()
    expect(mocks.list).toHaveBeenCalledWith(expect.objectContaining({ companyId: 'empresa-b' }))
  })
})
