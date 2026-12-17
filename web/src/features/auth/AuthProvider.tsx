import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import type { License, Profile } from '@/types'
import { authService } from '@/services/auth.service'
import { isMockMode } from '@/services/config'
import { deviceService, type DeviceStatus } from '@/services/device.service'
import { licenseService } from '@/services/license.service'

interface AuthContextValue {
  profile: Profile | null
  license: License | null
  loading: boolean
  isAuthorized: boolean
  mockMode: boolean
  device: DeviceStatus | null
  deviceLoading: boolean
  deviceReady: boolean
  deviceError: string | null
  pendingPasskeySetup: boolean
  signIn: (email: string, password: string) => Promise<void>
  signOut: () => Promise<void>
  refreshLicense: () => Promise<void>
  refreshDevice: () => Promise<void>
  bindDevice: (code: string) => Promise<void>
  verifyDevicePasskey: () => Promise<void>
  registerDevicePasskey: () => Promise<void>
  finishDeviceSetup: () => void
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [profile, setProfile] = useState<Profile | null>(null)
  const [license, setLicense] = useState<License | null>(null)
  const [loading, setLoading] = useState(true)
  const [device, setDevice] = useState<DeviceStatus | null>(null)
  const [deviceLoading, setDeviceLoading] = useState(false)
  const [deviceError, setDeviceError] = useState<string | null>(null)
  const [pendingPasskeySetup, setPendingPasskeySetup] = useState(false)

  const loadDevice = useCallback(async (current: Profile | null) => {
    // Vínculo de máquina/cookie desativado por ora: acesso por login + licença.
    if (!current) {
      setDevice(null)
      setDeviceError(null)
      return
    }
    setDevice({
      required: false,
      bound: true,
      has_passkey: false,
      webauthn_available: false,
      machine: null,
    })
    setDeviceError(null)
    setDeviceLoading(false)
  }, [])

  const loadSession = useCallback(async () => {
    const current = await authService.getCurrentProfile()
    const currentLicense = current ? await licenseService.getMyLicense(current.id) : null
    // Perfil e licença são aplicados juntos para nunca renderizar a tela de
    // validação de licença por um instante enquanto a licença ainda carrega.
    setProfile(current)
    setLicense(currentLicense)
    await loadDevice(current)
  }, [loadDevice])

  useEffect(() => {
    loadSession().finally(() => setLoading(false))
  }, [loadSession])

  const signIn = useCallback(
    async (email: string, password: string) => {
      const logged = await authService.signIn(email, password)
      const currentLicense = await licenseService.getMyLicense(logged.id)
      setProfile(logged)
      setLicense(currentLicense)
      await loadDevice(logged)
      try {
        const { apiRequest } = await import('@/services/api.client')
        await apiRequest('/history/events/login', { method: 'POST' })
      } catch {
        // auditoria não deve bloquear login
      }
    },
    [loadDevice],
  )

  const signOut = useCallback(async () => {
    try {
      const { apiRequest } = await import('@/services/api.client')
      await apiRequest('/history/events/logout', { method: 'POST' })
    } catch {
      // ignora
    }
    await authService.signOut()
    setProfile(null)
    setLicense(null)
  }, [])

  const refreshLicense = useCallback(async () => {
    if (profile) setLicense(await licenseService.getMyLicense(profile.id))
  }, [profile])

  const refreshDevice = useCallback(async () => {
    await loadDevice(profile)
  }, [loadDevice, profile])

  const bindDevice = useCallback(
    async (code: string) => {
      const status = await deviceService.bindWithCode(code)
      setDevice(status)
      setDeviceError(null)
      // Por ora: ao validar o código, o dispositivo fica autenticado e o
      // código é inutilizado. Sem etapa de reconhecimento/passkey.
      setPendingPasskeySetup(false)
    },
    [],
  )

  const verifyDevicePasskey = useCallback(async () => {
    const status = await deviceService.authenticatePasskey()
    setDevice(status)
    setDeviceError(null)
  }, [])

  const registerDevicePasskey = useCallback(async () => {
    await deviceService.registerPasskey()
    await loadDevice(profile)
    setPendingPasskeySetup(false)
  }, [loadDevice, profile])

  const finishDeviceSetup = useCallback(() => {
    setPendingPasskeySetup(false)
  }, [])

  const isAuthorized = useMemo(() => {
    if (!profile) return false
    // Admin sempre acessa o painel; contador depende de licença ativa e vigente.
    if (profile.role === 'admin') return true
    if (license?.status !== 'ativo') return false
    return !license.validUntil || new Date(license.validUntil) > new Date()
  }, [profile, license])

  const deviceReady = useMemo(() => {
    if (!profile) return false
    if (isMockMode || profile.role === 'admin') return true
    if (deviceLoading) return false
    if (!device) return false
    if (!device.required) return true
    if (pendingPasskeySetup) return false
    return device.bound
  }, [profile, device, deviceLoading, pendingPasskeySetup])

  const value = useMemo<AuthContextValue>(
    () => ({
      profile,
      license,
      loading,
      isAuthorized,
      mockMode: isMockMode,
      device,
      deviceLoading,
      deviceReady,
      deviceError,
      pendingPasskeySetup,
      signIn,
      signOut,
      refreshLicense,
      refreshDevice,
      bindDevice,
      verifyDevicePasskey,
      registerDevicePasskey,
      finishDeviceSetup,
    }),
    [
      profile,
      license,
      loading,
      isAuthorized,
      device,
      deviceLoading,
      deviceReady,
      deviceError,
      pendingPasskeySetup,
      signIn,
      signOut,
      refreshLicense,
      refreshDevice,
      bindDevice,
      verifyDevicePasskey,
      registerDevicePasskey,
      finishDeviceSetup,
    ],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth deve ser usado dentro de AuthProvider')
  return context
}
