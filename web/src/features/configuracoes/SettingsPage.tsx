import { CheckCircle2, Save, Settings2, ShieldCheck, Upload } from 'lucide-react'
import { useEffect, useState, type ChangeEvent } from 'react'
import { Button, Card, Input, useToast } from '@/design-system'
import { useCertificate } from '@/features/certificados/CertificateProvider'
import { useCompany } from '@/features/empresas/CompanyProvider'
import { formatDate } from '@/lib/masks'
import { cadastrosService } from '@/services/cadastros.service'
import { isApiConfigured } from '@/services/config'
import { syncService } from '@/services/sync.service'

interface CertificateStatus {
  cadastrado: boolean
  cnpj?: string
  razaoSocial?: string
  validade?: string
  titular?: string
}

export function SettingsPage() {
  const { success, info, error: showError } = useToast()
  const { selectedCompany, selectedCompanyId } = useCompany()
  const {
    selectedCertificate,
    selectCertificate,
    certificates,
    refreshCertificates,
    loading: certLoading,
  } = useCertificate()
  const [certFile, setCertFile] = useState<File | null>(null)
  const [certPassword, setCertPassword] = useState('')
  const [certStatus, setCertStatus] = useState<CertificateStatus | null>(null)
  const [uploading, setUploading] = useState(false)
  const [autoSyncEnabled, setAutoSyncEnabled] = useState(false)
  const [savingAutomation, setSavingAutomation] = useState(false)

  const save = () => {
    success('Configuracoes salvas.')
  }

  useEffect(() => {
    if (!isApiConfigured || !selectedCompanyId) {
      setCertStatus(null)
      return
    }
    cadastrosService
      .getCertificateStatus(selectedCompanyId)
      .then(setCertStatus)
      .catch(() => setCertStatus(null))
  }, [selectedCompanyId])

  useEffect(() => {
    if (!selectedCertificate) {
      setAutoSyncEnabled(false)
      return
    }
    syncService
      .getGroup(selectedCertificate.companyId, 'nfce')
      .then((g) => {
        setAutoSyncEnabled(Boolean(g.schedule?.enabled))
      })
      .catch(() => setAutoSyncEnabled(false))
  }, [selectedCertificate])

  async function salvarAutomacao() {
    if (!selectedCertificate) {
      showError('Selecione um certificado', 'Escolha um certificado antes de ativar a busca automatica.')
      return
    }
    setSavingAutomation(true)
    try {
      if (autoSyncEnabled) {
        await syncService.authorize(selectedCertificate.companyId, [
          selectedCertificate.fingerprintSha256,
        ])
        success('Busca automatica ativada', 'Vinculada ao certificado da sessao atual.')
      } else {
        await syncService.revokeAuthorize(selectedCertificate.companyId)
        success('Busca automatica desativada', 'Para o certificado da sessao atual.')
      }
    } catch (err) {
      showError(
        'Nao foi possivel salvar',
        err instanceof Error ? err.message : undefined,
      )
    } finally {
      setSavingAutomation(false)
    }
  }

  const onCertFile = (event: ChangeEvent<HTMLInputElement>) => {
    setCertFile(event.target.files?.[0] ?? null)
  }

  const sendCertificate = async () => {
    if (!selectedCompanyId) {
      info('Selecione uma empresa no topo da tela antes de enviar o certificado.')
      return
    }
    if (!certFile) {
      showError('Selecione o arquivo .pfx do certificado.')
      return
    }
    if (!certPassword) {
      showError('Informe a senha do certificado.')
      return
    }
    if (!isApiConfigured) {
      info('O envio de certificados estara disponivel em instantes.')
      return
    }

    setUploading(true)
    try {
      await cadastrosService.uploadCertificate(selectedCompanyId, certFile, certPassword)
      success('Certificado enviado!', 'Guardado em cofre criptografado no servidor.')
      setCertPassword('')
      setCertFile(null)
      setCertStatus(await cadastrosService.getCertificateStatus(selectedCompanyId))
      void refreshCertificates()
    } catch (err) {
      showError(
        'Nao foi possivel enviar o certificado',
        err instanceof Error ? err.message : undefined,
      )
    } finally {
      setUploading(false)
    }
  }

  return (
    <div>
      <header className="mb-6 flex items-center gap-3">
        <span className="flex h-9 w-9 items-center justify-center rounded-sm bg-accent-soft text-primary-fg">
          <Settings2 className="h-4 w-4" />
        </span>
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-txt-primary">Configuracoes</h1>
          <p className="mt-1 text-sm text-txt-secondary">Certificado e preferencias da sua conta.</p>
        </div>
      </header>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card className="p-5">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-txt-primary">
            <ShieldCheck className="h-4 w-4" /> Certificado digital A1
          </h2>
          <p className="mt-1 text-xs text-txt-secondary">
            O certificado e enviado e guardado em cofre criptografado no servidor.
          </p>

          <div className="mt-4 rounded-sm border border-line bg-subtle p-4">
            <p className="text-xs font-medium text-txt-secondary">Empresa</p>
            <p className="mt-0.5 truncate text-sm font-semibold text-txt-primary">
              {selectedCompany?.nomeExibicao || selectedCompany?.razaoSocial || 'Nenhuma empresa selecionada'}
            </p>
            {certStatus?.cadastrado ? (
              <div className="mt-3 flex items-start gap-2 rounded-sm border border-success-border bg-success-soft p-3 text-xs text-success-fg">
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
                <div>
                  <p className="font-semibold">Certificado cadastrado no cofre</p>
                  <p className="mt-1">Titular: {certStatus.titular || '—'}</p>
                  <p>CNPJ: {certStatus.cnpj || '—'}</p>
                  <p>Validade: {certStatus.validade ? formatDate(certStatus.validade) : '—'}</p>
                </div>
              </div>
            ) : (
              <p className="mt-3 text-xs text-txt-muted">
                Certificado nao cadastrado para a empresa selecionada.
              </p>
            )}
          </div>

          <div className="mt-4 space-y-3">
            <div>
              <label htmlFor="cert-file" className="mb-1.5 block text-xs font-medium text-txt-secondary">
                Arquivo do certificado (.pfx / .p12)
              </label>
              <input
                id="cert-file"
                type="file"
                accept=".pfx,.p12"
                onChange={onCertFile}
                className="field h-10 w-full px-3 py-2 text-xs text-txt-secondary focus:border-accent focus:ring-2 focus:ring-accent focus:outline-none"
              />
            </div>
            <Input
              label="Senha do certificado"
              type="password"
              value={certPassword}
              onChange={(event) => setCertPassword(event.target.value)}
            />
            <Button size="sm" loading={uploading} loadingText="Enviando..." onClick={sendCertificate}>
              <Upload className="h-4 w-4" /> Enviar certificado ao cofre
            </Button>
          </div>
        </Card>

        <Card className="p-5">
          <h2 className="text-sm font-semibold text-txt-primary">Busca automatica</h2>
          <p className="mt-1 text-xs text-txt-secondary">
            Ative para buscar documentos automaticamente para o certificado da sessao atual. A autorizacao fica vinculada ao certificado que voce esta usando no momento. Para usar outro certificado, saia do sistema e entre novamente com o outro certificado.
          </p>
          <div className="mt-4 space-y-3">
            <label className="flex items-center justify-between gap-3 text-sm">
              <span>Ativar busca automatica</span>
              <input
                type="checkbox"
                checked={autoSyncEnabled}
                onChange={(e) => setAutoSyncEnabled(e.target.checked)}
                disabled={savingAutomation || !selectedCertificate}
              />
            </label>
            {selectedCertificate && (
              <div className="rounded-sm border border-line bg-subtle p-3">
                <p className="text-xs font-medium text-txt-secondary mb-2">Certificado da sessao</p>
                <p className="text-sm text-txt-primary">
                  {selectedCertificate.razaoSocial}
                </p>
                <p className="text-xs text-txt-muted">
                  CNPJ {selectedCertificate.cnpj} · Válido até{' '}
                  {selectedCertificate.validoAte ?? '—'}
                </p>
              </div>
            )}
            {!selectedCertificate && (
              <p className="mt-1 text-xs text-[var(--ink-muted)]">
                Nenhum certificado selecionado na sessao.
              </p>
            )}
            <Button
              size="sm"
              onClick={salvarAutomacao}
              loading={savingAutomation}
              disabled={!selectedCertificate || (autoSyncEnabled && savingAutomation)}
            >
              {autoSyncEnabled ? 'Desativar busca automatica' : 'Ativar busca automatica'}
            </Button>
          </div>
        </Card>

        <Card className="p-5">
          <h2 className="text-sm font-semibold text-txt-primary">Sobre</h2>
          <dl className="mt-4 space-y-3 text-sm">
            <div className="flex justify-between"><dt className="text-txt-muted">Sistema</dt><dd className="font-medium text-txt-primary">MyXml Web 0.1.0</dd></div>
            <div className="flex justify-between"><dt className="text-txt-muted">Modelo</dt><dd className="font-medium text-txt-primary">NFC-e (65)</dd></div>
          </dl>
        </Card>
      </div>
    </div>
  )
}
