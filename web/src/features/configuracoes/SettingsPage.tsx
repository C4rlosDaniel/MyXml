import { CheckCircle2, Save, Settings2, ShieldCheck, Upload } from 'lucide-react'
import { useEffect, useState, type ChangeEvent } from 'react'
import { Button, Card, Input, useToast } from '@/design-system'
import { useCompany } from '@/features/empresas/CompanyProvider'
import { formatDate } from '@/lib/masks'
import { cadastrosService } from '@/services/cadastros.service'
import { isApiConfigured } from '@/services/config'
import { syncService, type SyncCertificate } from '@/services/sync.service'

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
  const [certFile, setCertFile] = useState<File | null>(null)
  const [certPassword, setCertPassword] = useState('')
  const [certStatus, setCertStatus] = useState<CertificateStatus | null>(null)
  const [uploading, setUploading] = useState(false)
  const [autoSyncEnabled, setAutoSyncEnabled] = useState(false)
  const [savingAutomation, setSavingAutomation] = useState(false)
  const [settingsCertificados, setSettingsCertificados] = useState<SyncCertificate[]>([])
  const [settingsCertificateCompanyIds, setSettingsCertificateCompanyIds] = useState<string[]>([])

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
    // Carrega certificados das empresas acessíveis ao perfil (cadastrados em Cadastros > Empresas)
    syncService
      .listCertificates()
      .then((certs) => {
        setSettingsCertificados(certs)
        // Mantém apenas seleções ainda existentes
        setSettingsCertificateCompanyIds((prev) =>
          prev.filter((id) => certs.some((c) => c.companyId === id)),
        )
      })
      .catch(() => setSettingsCertificados([]))
  }, [])

  async function salvarAutomacao() {
    if (!selectedCompanyId) {
      showError('Selecione uma empresa', 'Escolha uma empresa antes de ativar a busca automatica.')
      return
    }
    if (autoSyncEnabled && settingsCertificateCompanyIds.length === 0) {
      showError('Selecione certificados', 'Escolha pelo menos um certificado para a busca automatica.')
      return
    }
    setSavingAutomation(true)
    try {
      if (autoSyncEnabled) {
        // Autoriza a busca automática para os certificados selecionados, vinculada ao perfil
        for (const companyId of settingsCertificateCompanyIds) {
          const cert = settingsCertificados.find((c) => c.companyId === companyId)
          const fps = cert?.fingerprintSha256 ? [cert.fingerprintSha256] : [companyId]
          await syncService.authorize(companyId, fps)
        }
        success(
          'Busca automatica ativada',
          'A partir de agora o sistema vai consultar e baixar automaticamente as notas novas dos certificados selecionados, sem acao manual. Consulta Completa atualiza a lista e armazena os XMLs completos; o sistema respeita os limites da SEFAZ. Voce pode desativar a busca automatica a qualquer momento.',
        )
      } else {
        await desativarAutomacao()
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

  async function desativarAutomacao() {
    // Revoga para as empresas dos certificados que estavam selecionados
    const companyIds = new Set<string>(settingsCertificateCompanyIds)
    for (const cert of settingsCertificados) {
      if (cert.companyId) companyIds.add(cert.companyId)
    }
    if (selectedCompanyId) companyIds.add(selectedCompanyId)
    for (const companyId of companyIds) {
      await syncService.revokeAuthorize(companyId)
    }
    success('Busca automatica desativada', 'O sistema nao vai mais consultar e baixar automaticamente. Voce pode reativar a qualquer momento.')
  }

  async function desativarBuscaAutomatica() {
    if (!selectedCompanyId) {
      showError('Selecione uma empresa', 'Escolha uma empresa antes de desativar a busca automatica.')
      return
    }
    setSavingAutomation(true)
    try {
      await desativarAutomacao()
      setAutoSyncEnabled(false)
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
      // Recarrega lista de certificados
      syncService.listCertificates().then(setSettingsCertificados).catch(() => {})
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
            Ative para buscar documentos automaticamente de 12 em 12 horas. Escolha quais certificados do seu perfil terao a busca automatica geral. Os certificados sao os cadastrados em Cadastros &gt; Empresas. A busca automatica fica vinculada ao seu perfil, independente da empresa que voce esta visualizando.
          </p>
          <div className="mt-4 space-y-3">
            <label className="flex items-center justify-between gap-3 text-sm">
              <span>Ativar busca automatica</span>
              <input
                type="checkbox"
                checked={autoSyncEnabled}
                onChange={(e) => setAutoSyncEnabled(e.target.checked)}
                disabled={savingAutomation}
              />
            </label>

            {autoSyncEnabled && (
              <div>
                <label className="mb-1 block text-xs font-medium text-txt-secondary">
                  Certificados para busca automatica *
                </label>
                {settingsCertificados.length === 0 ? (
                  <p className="mt-1 text-xs text-[var(--ink-muted)]">
                    Nenhum certificado cadastrado. Adicione certificados em Cadastros &gt; Empresas.
                  </p>
                ) : (
                  <div className="space-y-1 max-h-48 overflow-y-auto rounded-sm border border-line p-2">
                    {settingsCertificados.map((cert) => {
                      const id = cert.companyId
                      const checked = settingsCertificateCompanyIds.includes(id)
                      return (
                        <label key={id} className="flex items-center gap-2 text-sm py-1">
                          <input
                            type="checkbox"
                            checked={checked}
                            disabled={savingAutomation}
                            onChange={(e) => {
                              if (e.target.checked) {
                                setSettingsCertificateCompanyIds((prev) => [...prev, id])
                              } else {
                                setSettingsCertificateCompanyIds((prev) => prev.filter((x) => x !== id))
                              }
                            }}
                          />
                          <span className="flex-1 truncate">
                            {cert.nomeExibicao || cert.razaoSocial} — CNPJ {cert.cnpj}
                          </span>
                        </label>
                      )
                    })}
                  </div>
                )}
              </div>
            )}

            <div className="flex flex-wrap items-center gap-2">
              <Button
                size="sm"
                onClick={salvarAutomacao}
                loading={savingAutomation}
                disabled={
                  !selectedCompanyId ||
                  savingAutomation ||
                  !autoSyncEnabled ||
                  settingsCertificateCompanyIds.length === 0
                }
              >
                <Save className="h-4 w-4" />
                Ativar busca automatica
              </Button>
              <Button
                size="sm"
                variant="secondary"
                onClick={desativarBuscaAutomatica}
                loading={savingAutomation}
                disabled={!selectedCompanyId || savingAutomation}
              >
                Desativar busca automatica
              </Button>
            </div>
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
