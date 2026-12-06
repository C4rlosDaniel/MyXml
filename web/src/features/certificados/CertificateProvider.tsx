import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { cadastrosService } from '@/services/cadastros.service'

const STORAGE_KEY = 'myxml-selected-certificate'

interface CertificateRecord {
  fingerprintSha256: string
  companyId: string
  cnpj: string
  razaoSocial: string
  validoAte?: string | null
  titular?: string | null
}

interface CertificateContextValue {
  certificates: CertificateRecord[]
  selectedCertificate: CertificateRecord | null
  loading: boolean
  selectCertificate: (fingerprint: string) => void
  refreshCertificates: () => Promise<void>
  hasCertificate: boolean
}

const CertificateContext = createContext<CertificateContextValue | null>(null)

export function CertificateProvider({ children }: { children: ReactNode }) {
  const [certificates, setCertificates] = useState<CertificateRecord[]>([])
  const [selectedFingerprint, setSelectedFingerprint] = useState<string | null>(() =>
    localStorage.getItem(STORAGE_KEY),
  )
  const [loading, setLoading] = useState(true)

  const refreshCertificates = useCallback(async () => {
    setLoading(true)
    try {
      const certs = await cadastrosService.listUserCertificates()
      setCertificates(certs)

      // Se não houver certificado selecionado ou ele não existe mais, seleciona o primeiro
      const selected = certs.find((c) => c.fingerprintSha256 === selectedFingerprint)
      const first = certs[0] ?? null
      if (!selected && first) {
        setSelectedFingerprint(first.fingerprintSha256)
        localStorage.setItem(STORAGE_KEY, first.fingerprintSha256)
      } else if (!first) {
        setSelectedFingerprint(null)
        localStorage.removeItem(STORAGE_KEY)
      }
    } catch (err) {
      // Se a API não estiver disponível ou o endpoint não existir, permite continuar sem certificados
      console.warn('Não foi possível carregar certificados:', err)
      setCertificates([])
      if (selectedFingerprint) {
        setSelectedFingerprint(null)
        localStorage.removeItem(STORAGE_KEY)
      }
    } finally {
      setLoading(false)
    }
  }, [selectedFingerprint])

  useEffect(() => {
    void refreshCertificates()
  }, [refreshCertificates])

  const selectCertificate = useCallback((fingerprint: string) => {
    setSelectedFingerprint(fingerprint)
    localStorage.setItem(STORAGE_KEY, fingerprint)
  }, [])

  const selectedCertificate = useMemo(
    () => certificates.find((c) => c.fingerprintSha256 === selectedFingerprint) ?? null,
    [certificates, selectedFingerprint],
  )

  const hasCertificate = certificates.length > 0

  const value = useMemo<CertificateContextValue>(
    () => ({
      certificates,
      selectedCertificate,
      loading,
      selectCertificate,
      refreshCertificates,
      hasCertificate,
    }),
    [certificates, selectedCertificate, loading, selectCertificate, refreshCertificates, hasCertificate],
  )

  return <CertificateContext.Provider value={value}>{children}</CertificateContext.Provider>
}

export function useCertificate() {
  const context = useContext(CertificateContext)
  if (!context) throw new Error('useCertificate deve ser usado dentro de CertificateProvider')
  return context
}
