import { Loader2 } from 'lucide-react'
import { useEffect } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { Logo } from '@/components/Logo'
import { useToast } from '@/design-system'
import { canAccess } from '@/lib/permissions'
import { LicensesPage } from '@/features/admin/LicensesPage'
import { useAuth } from '@/features/auth/AuthProvider'
import { DeviceBindingPage } from '@/features/auth/DeviceBindingPage'
import { LicensePendingPage } from '@/features/auth/LicensePendingPage'
import { LoginPage } from '@/features/auth/LoginPage'
import { PermissionGate, StaffGate } from '@/features/auth/PermissionGate'
import { CompaniesPage } from '@/features/cadastros/CompaniesPage'
import { ProfilesPage } from '@/features/cadastros/ProfilesPage'
import { DashboardPage } from '@/features/dashboard/DashboardPage'
import { DownloadGuardProvider } from '@/features/download/DownloadGuard'
import { DownloadPage } from '@/features/download/DownloadPage'
import { CompanyProvider } from '@/features/empresas/CompanyProvider'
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
import { FechamentoMesPage } from '@/features/acerto-de-contas/FechamentoMesPage'

function Splash() {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-5">
      <Logo className="h-20" />
      <Loader2 className="h-5 w-5 animate-spin text-primary-fg" aria-label="Carregando" />
    </div>
  )
}

const FIRST_ALLOWED_ROUTES: Array<[string, string]> = [
  ['notas', '/notas'],
  ['documentos_nfe', '/documentos/nfe'],
  ['documentos_nfce', '/documentos/nfce'],
  ['documentos_nfse', '/documentos/nfse'],
  ['baixar_nfce', '/baixar'],
  ['baixar_nfe_recebida', '/nfe'],
  ['baixar_nfe_emitida', '/nfe/emitidas'],
  ['baixar_nfse', '/nfse'],
  ['historico', '/historico'],
  ['fechamento', '/acerto-de-contas/fechamento-de-mes'],
  ['sped', '/sped'],
  ['empresas', '/empresas'],
  ['configuracoes', '/configuracoes'],
]

function DefaultHome() {
  const { profile } = useAuth()
  if (canAccess(profile, 'dashboard')) return <DashboardPage />
  const first = FIRST_ALLOWED_ROUTES.find(([module]) => canAccess(profile, module))
  return <Navigate to={first?.[1] ?? '/sem-acesso'} replace />
}

function NoAccessPage() {
  return (
    <div className="mx-auto max-w-xl py-16 text-center">
      <h1 className="text-xl font-semibold text-txt-primary">Nenhum módulo liberado</h1>
      <p className="mt-2 text-sm text-txt-secondary">
        Seu perfil ainda não tem permissões de acesso. Peça ao Gestor ou ao Administrador para
        liberar as telas necessárias em Cadastros &gt; Perfis.
      </p>
    </div>
  )
}

export default function App() {
  const { profile, loading, isAuthorized, deviceReady } = useAuth()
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

  if (loading) return <Splash />
  if (!profile) return <LoginPage />
  if (!isAuthorized) return <LicensePendingPage />
  if (!deviceReady) return <DeviceBindingPage />

  return (
    <DownloadGuardProvider>
      <CompanyProvider>
        <Routes>
          <Route element={<AppShell />}>
            <Route index element={<DefaultHome />} />
            <Route path="sem-acesso" element={<NoAccessPage />} />
            <Route
              path="notas"
              element={
                <PermissionGate module="notas">
                  <NotesPage />
                </PermissionGate>
              }
            />
            <Route
              path="notas/:id"
              element={
                <PermissionGate module="notas">
                  <NoteDetailPage />
                </PermissionGate>
              }
            />
            <Route
              path="baixar"
              element={
                <PermissionGate module="baixar_nfce">
                  <DownloadPage />
                </PermissionGate>
              }
            />
            <Route
              path="empresas"
              element={
                <PermissionGate module="empresas">
                  <CompaniesPage />
                </PermissionGate>
              }
            />
            <Route
              path="historico"
              element={
                <PermissionGate module="historico">
                  <HistoryPage />
                </PermissionGate>
              }
            />
            <Route
              path="nfe"
              element={
                <PermissionGate module="baixar_nfe_recebida">
                  <NfePage />
                </PermissionGate>
              }
            />
            <Route
              path="documentos/nfe"
              element={
                <PermissionGate module="documentos_nfe">
                  <NfeDocumentsPage />
                </PermissionGate>
              }
            />
            <Route
              path="documentos/nfce"
              element={
                <PermissionGate module="documentos_nfce">
                  <NfceDocumentsPage />
                </PermissionGate>
              }
            />
            <Route
              path="documentos/nfse"
              element={
                <PermissionGate module="documentos_nfse">
                  <NfseDocumentsPage />
                </PermissionGate>
              }
            />
            <Route
              path="nfe/emitidas"
              element={
                <PermissionGate module="baixar_nfe_emitida">
                  <NfeEmitidasPage />
                </PermissionGate>
              }
            />
            <Route
              path="nfse"
              element={
                <PermissionGate module="baixar_nfse">
                  <NfsePage />
                </PermissionGate>
              }
            />
            <Route
              path="acerto-de-contas/fechamento-de-mes"
              element={
                <PermissionGate module="fechamento">
                  <FechamentoMesPage />
                </PermissionGate>
              }
            />
            <Route
              path="sped"
              element={
                <PermissionGate module="sped">
                  <SpedPage />
                </PermissionGate>
              }
            />
            <Route
              path="configuracoes"
              element={
                <PermissionGate module="configuracoes">
                  <SettingsPage />
                </PermissionGate>
              }
            />
            <Route
              path="perfis"
              element={
                <StaffGate>
                  <ProfilesPage />
                </StaffGate>
              }
            />
            <Route
              path="admin/licencas"
              element={profile.role === 'admin' ? <LicensesPage /> : <Navigate to="/" replace />}
            />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </CompanyProvider>
    </DownloadGuardProvider>
  )
}
