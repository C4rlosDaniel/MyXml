import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { License, Profile } from '@/types'

const mocks = vi.hoisted(() => ({
  getCurrentProfile: vi.fn(),
  signIn: vi.fn(),
  signOut: vi.fn(),
  getMyLicense: vi.fn(),
}))

vi.mock('@/services/config', () => ({ isMockMode: true }))
vi.mock('@/services/api.client', () => ({ apiRequest: vi.fn().mockResolvedValue(undefined) }))
vi.mock('@/services/auth.service', () => ({
  authService: {
    getCurrentProfile: mocks.getCurrentProfile,
    signIn: mocks.signIn,
    signOut: mocks.signOut,
  },
}))
vi.mock('@/services/license.service', () => ({
  licenseService: { getMyLicense: mocks.getMyLicense },
}))
vi.mock('@/services/device.service', () => ({
  deviceService: {
    bindWithCode: vi.fn(),
    authenticatePasskey: vi.fn(),
    registerPasskey: vi.fn(),
  },
}))

import { AuthProvider, useAuth } from './AuthProvider'

const gestor: Profile = {
  id: 'gestor-1',
  fullName: 'Gestor',
  email: 'informatica@clubepirassununga.com.br',
  cnpjResponsavel: null,
  role: 'gestor',
  createdAt: '',
}

const licencaAtiva: License = {
  id: 'lic-1',
  userId: gestor.id,
  userName: gestor.fullName,
  userEmail: gestor.email,
  status: 'ativo',
  validUntil: null,
  activatedBy: null,
  maxCertificadosEmpresas: null,
  createdAt: '',
  updatedAt: '',
}

function StateProbe() {
  const { profile, license, loading, isAuthorized, signIn } = useAuth()
  const state = loading
    ? 'loading'
    : !profile
      ? 'login'
      : !isAuthorized
        ? 'license-pending'
        : 'app'
  return (
    <div>
      <span data-testid="state">{state}</span>
      <span data-testid="license">{license?.status ?? 'none'}</span>
      <button type="button" onClick={() => void signIn('informatica@clubepirassununga.com.br', 'senha')}>
        entrar
      </button>
    </div>
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  mocks.getCurrentProfile.mockResolvedValue(null)
  mocks.getMyLicense.mockResolvedValue(null)
  mocks.signIn.mockResolvedValue(gestor)
})

describe('AuthProvider', () => {
  it('não pisca a tela de validação de licença no login enquanto a licença carrega', async () => {
    let resolverLicenca: (license: License) => void = () => {}
    mocks.getMyLicense.mockReturnValue(
      new Promise<License>((resolve) => {
        resolverLicenca = resolve
      }),
    )

    render(
      <AuthProvider>
        <StateProbe />
      </AuthProvider>,
    )
    await waitFor(() => expect(screen.getByTestId('state')).toHaveTextContent('login'))

    fireEvent.click(screen.getByRole('button', { name: 'entrar' }))
    await waitFor(() => expect(mocks.getMyLicense).toHaveBeenCalledWith(gestor.id))
    expect(screen.getByTestId('state')).toHaveTextContent('login')

    await act(async () => {
      resolverLicenca(licencaAtiva)
    })
    await waitFor(() => expect(screen.getByTestId('state')).toHaveTextContent('app'))
    expect(screen.getByTestId('license')).toHaveTextContent('ativo')
  })

  it('ao restaurar a sessão só libera o app depois de carregar a licença', async () => {
    mocks.getCurrentProfile.mockResolvedValue(gestor)
    let resolverLicenca: (license: License) => void = () => {}
    mocks.getMyLicense.mockReturnValue(
      new Promise<License>((resolve) => {
        resolverLicenca = resolve
      }),
    )

    render(
      <AuthProvider>
        <StateProbe />
      </AuthProvider>,
    )
    expect(screen.getByTestId('state')).toHaveTextContent('loading')
    await waitFor(() => expect(mocks.getMyLicense).toHaveBeenCalledWith(gestor.id))
    expect(screen.getByTestId('state')).toHaveTextContent('loading')

    await act(async () => {
      resolverLicenca(licencaAtiva)
    })
    await waitFor(() => expect(screen.getByTestId('state')).toHaveTextContent('app'))
  })
})
