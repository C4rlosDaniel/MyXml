import { Loader2 } from 'lucide-react'
import { useEffect } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { Logo } from '@/components/Logo'
import { useToast } from '@/design-system'
import { LicensesPage } from '@/features/admin/LicensesPage'
import { useAuth } from '@/features/auth/AuthProvider'
import { useCertificate } from '@/features/certificados/CertificateProvider'
import { CertificateSelectPage } from '@/features/auth/CertificateSelectPage'
import { LicensePendingPage } from '@/features/auth/LicensePendingPage'
import { LoginPage } from '@/features/auth/LoginPage'
import { CompaniesPage } from '@/features/cadastros/CompaniesPage'
import { DashboardPage } from '@/features/dashboard/DashboardPage'
import { DownloadGuardProvider } from '@/features/download/DownloadGuard'
import { DownloadPage } from '@/features/download/DownloadPage'
import { CompanyProvider } from '@/features/empresas/CompanyProvider'
import { CertificateProvider } from '@/features/certificados/CertificateProvider'
import { HistoryPage } from '@/features/historico/HistoryPage'
import { AppShell } from '@/features/layout/AppShell'
import { NfeEmitidasPage } from '@/features/nfe/NfeEmitidasPage'
import { NfePage } from '@/features/nfe/NfePage'
import { NfsePage } from '@/features/nfse/NfsePage'
import { NoteDetailPage } from '@/features/notas/NoteDetailPage'
import { NotesPage } from '@/features/notas/NotesPage'
import { SpedPage } from '@/features/sped/SpedPage'
import { SettingsPage } from '@/features/configuracoes/SettingsPage'
import { NfeDocumentsPage } from '@/features/documentos/NfeDocumentsPage'
import { NfceDocumentsPage } from '@/features/documentos/NfceDocumentsPage'
import { NfseDocumentsPage } from '@/features/documentos/NfseDocumentsPage'

function Splash() {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-5">
      <Logo className="h-20" />
      <Loader2 className="h-5 w-5 animate-spin text-primary-fg" aria-label="Carregando" />
    </div>
  )
}

export default function App() {
  const { profile, loading: authLoading, isAuthorized } = useAuth()
  const { selectedCertificate, loading: certLoading } = useCertificate()
  const { clear: clearToasts } = useToast()

  // Toda entrada no sistema começa clara; ao sair, limpa avisos da sessão.
  useEffect(() => {
    if (!profile) {
      document.documentElement.dataset.theme = 'light'
      localStorage.setItem('myxml-theme', 'light')
      localStorage.setItem('myxml-theme-v2', '1')
      clearToasts()
    }
  }, [profile, clearToasts])

  if (authLoading || certLoading) return <Splash />
  if (!profile) return <LoginPage />
  if (!isAuthorized) return <LicensePendingPage />

  return (
    <DownloadGuardProvider>
      <CertificateProvider>
        <CompanyProvider>
          {(!selectedCertificate || certLoading) && (
            <CertificateSelectPage />
          )}
          {selectedCertificate && (
            <Routes>
              <Route element={<AppShell />}>
                <Route index element={<DashboardPage />} />
                <Route path="notas" element={<NotesPage />} />
                <Route path="notas/:id" element={<NoteDetailPage />} />
                <Route path="baixar" element={<DownloadPage />} />
                <Route path="empresas" element={<CompaniesPage />} />
                <Route path="historico" element={<HistoryPage />} />
                <Route path="nfe" element={<NfePage />} />
                <Route path="documentos/nfe" element={<NfeDocumentsPage />} />
                <Route path="documentos/nfce" element={<NfceDocumentsPage />} />
                <Route path="documentos/nfse" element={<NfseDocumentsPage />} />
                <Route path="nfe/emitidas" element={<NfeEmitidasPage />} />
                <Route path="nfse" element={<NfsePage />} />
                <Route path="sped" element={<SpedPage />} />
                <Route path="configuracoes" element={<SettingsPage />} />
                <Route
                  path="admin/licencas"
                  element={profile.role === 'admin' ? <LicensesPage /> : <Navigate to="/" replace />}
                />
                <Route path="*" element={<Navigate to="/" replace />} />
              </Route>
            </Routes>
          )}
        </CompanyProvider>
      </CertificateProvider>
    </DownloadGuardProvider>
  )
}
