import { CheckCircle2, Loader2, RefreshCw, Save, Settings2, ShieldCheck, Upload } from 'lucide-react'
import { useEffect, useState, type ChangeEvent } from 'react'
import { Button, Card, Input, useToast } from '@/design-system'
import { useAuth } from '@/features/auth/AuthProvider'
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

const AUTOMATION_ACCEPTED_KEY = 'myxml-automation-accepted'

export function SettingsPage() {
  const { success, info, error: showError } = useToast()
  const { profile } = useAuth()
  const { selectedCompany, selectedCompanyId } = useCompany()
  const canManageCertificate =
    profile?.role === 'admin' ||
    profile?.role === 'gestor' ||
    (profile?.role === 'contador' && profile.permissions == null)
  const [certFile, setCertFile] = useState<File | null>(null)
  const [certPassword, setCertPassword] = useState('')
  const [certStatus, setCertStatus] = useState<CertificateStatus | null>(null)
  const [certLoading, setCertLoading] = useState(false)
  const [automationLoading, setAutomationLoading] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [autoSyncEnabled, setAutoSyncEnabled] = useState(false)
  // Loading separados: Ativar não desabilita Desativar e vice-versa
  const [savingActivate, setSavingActivate] = useState(false)
  const [savingDeactivate, setSavingDeactivate] = useState(false)
  const [settingsCertificados, setSettingsCertificados] = useState<SyncCertificate[]>([])
  const [settingsCertificateCompanyIds, setSettingsCertificateCompanyIds] = useState<string[]>([])
  // Card de aceite dos termos (uma vez só)
  const [showTermsCard, setShowTermsCard] = useState(false)
  const [termsAccepted, setTermsAccepted] = useState(false)
  const [, setAutomationAccepted] = useState(() => {
    try { return localStorage.getItem(AUTOMATION_ACCEPTED_KEY) === 'true' } catch { return false }
  })
  // Card granular para desativar
  const [showDisableCard, setShowDisableCard] = useState(false)
  const [authorizedCertificates, setAuthorizedCertificates] = useState<SyncCertificate[]>([])
  const [disableCertificateIds, setDisableCertificateIds] = useState<string[]>([])

  const DOC_TYPE_OPTIONS = [
    { id: 'nfe_recebida', label: 'NF-e recebida' },
    { id: 'nfce', label: 'NFC-e' },
    { id: 'nfe_emitida', label: 'NF-e emitida' },
    { id: 'nfse', label: 'NFS-e' },
  ] as const
  const [priorityOrder, setPriorityOrder] = useState<string[]>(['nfe_recebida', 'nfce', 'nfe_emitida', 'nfse'])
  const [automationStatus, setAutomationStatus] = useState<any>(null)
  const [savingOrder, setSavingOrder] = useState(false)
  const persistPriorityOrder = async (nextOrder: string[]) => {
    if (!selectedCompanyId) return
    setSavingOrder(true)
    try {
      const r: any = await syncService.updateAutomation(selectedCompanyId, nextOrder)
      await carregarAutomationStatus(selectedCompanyId)
      if (r?.aplicacao === 'proximo_ciclo') {
        success('Ordem salva', 'A nova ordem será aplicada no próximo ciclo completo. O ciclo atual continua sem alterações.')
      }
    } catch (e) {
      showError('Erro ao salvar ordem', (e as { message?: string })?.message)
    } finally {
      setSavingOrder(false)
    }
  }

  const movePriority = (index: number, dir: -1 | 1) => {
    if (savingOrder) return
    setPriorityOrder((prev) => {
      const next = [...prev]
      const j = index + dir
      if (j < 0 || j >= next.length) return prev
      const tmp = next[index]; next[index] = next[j]; next[j] = tmp
      void persistPriorityOrder(next)
      return next
    })
  }

  const carregarCertStatus = async (companyId: string) => {
    setCertLoading(true)
    try {
      const status = await cadastrosService.getCertificateStatus(companyId)
      setCertStatus(status)
    } catch {
      setCertStatus(null)
    } finally {
      setCertLoading(false)
    }
  }

  useEffect(() => {
    if (!isApiConfigured || !selectedCompanyId) {
      setCertStatus(null)
      setCertLoading(false)
      return
    }
    void carregarCertStatus(selectedCompanyId)
  }, [selectedCompanyId])

  const carregarAutomationStatus = async (companyId: string) => {
    setAutomationLoading(true)
    try {
      const r: any = await syncService.getAutomation(companyId)
      setAutomationStatus(r)
      const order = r?.config?.priority_order
      if (Array.isArray(order) && order.length > 0) setPriorityOrder(order)
    } catch {
      setAutomationStatus(null)
    } finally {
      setAutomationLoading(false)
    }
  }

  const salvarOrdemPrioridade = async () => {
    if (!selectedCompanyId) {
      showError('Selecione uma empresa', 'Escolha uma empresa antes de salvar a ordem.')
      return
    }
    setSavingOrder(true)
    try {
      const r: any = await syncService.updateAutomation(selectedCompanyId, priorityOrder)
      if (r?.aplicacao === 'proximo_ciclo') {
        success('Ordem salva', 'A nova ordem será aplicada no próximo ciclo completo. O ciclo atual continua sem alterações.')
      } else {
        success('Ordem salva', 'A ordem de prioridade foi salva.')
      }
      await carregarAutomationStatus(selectedCompanyId)
    } catch (e) {
      showError('Erro ao salvar ordem', (e as { message?: string })?.message)
    } finally {
      setSavingOrder(false)
    }
  }

  useEffect(() => {
    if (!selectedCompanyId) { setAutomationStatus(null); return }
    void carregarAutomationStatus(selectedCompanyId)
  }, [selectedCompanyId, savingActivate, savingDeactivate, showTermsCard])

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
      showError('Selecione uma empresa', 'Escolha uma empresa antes de ativar a busca automática.')
      return
    }
    if (!autoSyncEnabled) return
    if (settingsCertificateCompanyIds.length === 0) {
      showError('Selecione certificados', 'Escolha pelo menos um certificado para a busca automática.')
      return
    }
    // Mostra o termo unico antes de autorizar (primeira ativacao / confirmacao).
    setTermsAccepted(false)
    setShowTermsCard(true)
  }

  async function autorizarCertificadosSelecionados() {
    const companyId = selectedCompanyId
    if (!companyId) return
    const fps = [...new Set(settingsCertificados
      .filter((c) => settingsCertificateCompanyIds.includes(c.companyId))
      .map((c) => c.fingerprintSha256 ?? c.companyId))]

    // Autoriza a busca automática para os certificados selecionados, vinculada ao perfil.
    if (!autoSyncEnabled) return
    setSavingActivate(true)
    try {
      await syncService.authorize(companyId, fps, { priorityOrder, consentAccepted: true })
      setShowTermsCard(false)
      success('Busca automática ativada', 'A fila sequencial foi configurada para os certificados selecionados.')
    } catch (e) {
      showError('Erro ao ativar busca automática', (e as { message?: string })?.message)
    } finally {
      setSavingActivate(false)
    }
  }

  async function confirmarAceite() {
    if (!termsAccepted) return
    try { localStorage.setItem(AUTOMATION_ACCEPTED_KEY, 'true') } catch { /* noop */ }
    setAutomationAccepted(true)
    setShowTermsCard(false)
    try {
      const mod = await import('@/services/history.service')
      await mod.historyService.recordTermsAccepted('busca-automatica-v1', 'busca_automatica')
    } catch { /* não bloqueia ativação */ }
    await autorizarCertificadosSelecionados()
  }

  async function abrirDesativar() {
    if (!selectedCompanyId) {
      showError('Selecione uma empresa', 'Escolha uma empresa antes de desativar a busca automática.')
      return
    }
    try {
      const certs = await syncService.listAuthorizedCertificates()
      setAuthorizedCertificates(certs)
      setDisableCertificateIds(certs.map((c) => c.companyId).filter(Boolean))
    } catch {
      setAuthorizedCertificates([])
      setDisableCertificateIds([])
    }
    setShowDisableCard(true)
  }

  async function confirmarDesativar() {
    setSavingDeactivate(true)
    try {
      for (const companyId of disableCertificateIds) {
        await syncService.revokeAuthorize(companyId)
      }
      success(
        'Busca automática desativada',
        'Desativada somente para os certificados selecionados. Você pode reativar a qualquer momento em Configurações.',
      )
      setShowDisableCard(false)
      setAutoSyncEnabled(false)
    } catch (err) {
      showError(
        'Não foi possível salvar',
        err instanceof Error ? err.message : undefined,
      )
    } finally {
      setSavingDeactivate(false)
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
      info('O envio de certificados estará disponível em instantes.')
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
        'Não foi possível enviar o certificado',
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
          <h1 className="text-2xl font-semibold tracking-tight text-txt-primary">Configurações</h1>
          <p className="mt-1 text-sm text-txt-secondary">Certificado e preferencias da sua conta.</p>
        </div>
      </header>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card className="p-5">
          <div className="flex items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-txt-primary">
              <ShieldCheck className="h-4 w-4" /> Certificado digital A1
            </h2>
            <button
              type="button"
              onClick={() => selectedCompanyId && void carregarCertStatus(selectedCompanyId)}
              disabled={!selectedCompanyId || certLoading}
              className="inline-flex items-center gap-1 rounded-sm border border-line bg-surface px-2 py-1 text-[11px] text-txt-secondary hover:bg-subtle disabled:opacity-50"
              title="Recarregar informações do certificado"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${certLoading ? 'animate-spin' : ''}`} />
              Atualizar
            </button>
          </div>
          <p className="mt-1 text-xs text-txt-secondary">
            O certificado e enviado e guardado em cofre criptografado no servidor.
          </p>

          <div className="mt-4 rounded-sm border border-line bg-subtle p-4">
            <p className="text-xs font-medium text-txt-secondary">Empresa</p>
            <p className="mt-0.5 truncate text-sm font-semibold text-txt-primary">
              {selectedCompany?.nomeExibicao || selectedCompany?.razaoSocial || 'Nenhuma empresa selecionada'}
            </p>
            {certLoading ? (
              <div className="mt-3 flex items-center gap-2 rounded-sm border border-line bg-subtle p-3 text-xs text-txt-secondary">
                <Loader2 className="h-4 w-4 animate-spin" />
                <span>Carregando informações do certificado...</span>
              </div>
            ) : certStatus?.cadastrado ? (
              <div className="mt-3 flex items-start gap-2 rounded-sm border border-success-border bg-success-soft p-3 text-xs text-success-fg">
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
                <div>
                  <p className="font-semibold">Certificado cadastrado no cofre</p>
                  <p className="mt-1">Titular: {certStatus.titular || '-'}</p>
                  <p>CNPJ: {certStatus.cnpj || '-'}</p>
                  <p>Validade: {certStatus.validade ? formatDate(certStatus.validade) : '-'}</p>
                </div>
              </div>
            ) : (
              <p className="mt-3 text-xs text-txt-muted">
                {selectedCompanyId ? 'Certificado não cadastrado para a empresa selecionada.' : 'Selecione uma empresa para ver o certificado.'}
              </p>
            )}
          </div>

          {canManageCertificate ? (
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
          ) : (
            <p className="mt-4 rounded-sm border border-line bg-subtle p-3 text-xs text-txt-muted">
              O envio ou a troca de certificado é feita pelo administrador ou gestor.
            </p>
          )}
        </Card>

        <Card className="p-5">
          <h2 className="text-sm font-semibold text-txt-primary">Busca automática</h2>
          <p className="mt-1 text-xs text-txt-secondary">
            Ative para buscar documentos automaticamente por certificado/empresa. Escolha os certificados, defina a ordem de prioridade e autorize uma única vez. O sistema consulta um tipo por vez (intervalo de 30 minutos), respeita bloqueios da SEFAZ e, ao final do ciclo, pausa 12 horas antes de recomeçar pelo primeiro.
          </p>
          <div className="mt-4 space-y-3">
            <label className="flex items-center justify-between gap-3 text-sm">
              <span>Ativar busca automática</span>
              <input
                type="checkbox"
                checked={autoSyncEnabled}
                onChange={(e) => setAutoSyncEnabled(e.target.checked)}
                disabled={savingActivate || savingDeactivate}
              />
            </label>

            {autoSyncEnabled && (
              <div>
                <label className="mb-1 block text-xs font-medium text-txt-secondary">
                  Certificados para busca automática *
                </label>
                {settingsCertificados.length === 0 ? (
                  <p className="mt-1 text-xs text-[var(--ink-muted)]">
                    Nenhum certificado disponível para seu perfil. A busca automática só pode ser ativada pelo perfil que cadastrou o certificado ou pelos perfis com quem ele foi compartilhado.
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
                            disabled={savingActivate}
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

                <div className="mt-4">
                  <label className="mb-1 block text-xs font-medium text-txt-secondary">
                    Ordem de prioridade da consulta automática
                  </label>
                  <p className="mb-2 text-xs text-txt-muted">
                    O sistema consulta um tipo por vez, aguarda 30 minutos e passa para o próximo. Ao final do ciclo, pausa 12 horas e recomeça pelo primeiro.
                  </p>
                  <div className="space-y-1 rounded-sm border border-line p-2">
                    {priorityOrder.map((id, idx) => {
                      const opt = DOC_TYPE_OPTIONS.find((o) => o.id === id)
                      return (
                        <div key={id} className="flex items-center gap-2 rounded-sm bg-subtle px-2 py-1.5 text-sm">
                          <span className="w-5 text-xs font-semibold text-txt-muted">{idx + 1}.</span>
                          <span className="flex-1">{opt?.label ?? id}</span>
                          <button type="button" className="rounded border border-line px-2 py-0.5 text-xs" onClick={() => movePriority(idx, -1)} disabled={idx === 0 || savingActivate || savingOrder}>Subir</button>
                          <button type="button" className="rounded border border-line px-2 py-0.5 text-xs" onClick={() => movePriority(idx, 1)} disabled={idx === priorityOrder.length - 1 || savingActivate || savingOrder}>Descer</button>
                        </div>
                      )
                    })}
                  </div>
                  <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
                    <p className="text-xs text-txt-muted">{savingOrder ? 'Salvando ordem...' : 'Ao subir/descer, a ordem é salva automaticamente. A alteração entra no próximo ciclo completo (o ciclo atual continua).'}</p>
                    <Button size="sm" variant="secondary" onClick={salvarOrdemPrioridade} loading={savingOrder} disabled={savingOrder || !selectedCompanyId}>
                      <Save className="h-4 w-4" /> Salvar ordem
                    </Button>
                  </div>
                </div>
              </div>
            )}

            <div className="flex flex-wrap items-center gap-2">
              <Button
                size="sm"
                onClick={salvarAutomacao}
                loading={savingActivate}
                disabled={
                  !selectedCompanyId ||
                  savingActivate ||
                  savingDeactivate ||
                  !autoSyncEnabled ||
                  settingsCertificateCompanyIds.length === 0
                }
              >
                <Save className="h-4 w-4" />
                Ativar busca automática
              </Button>
              <Button
                size="sm"
                variant="secondary"
                onClick={abrirDesativar}
                loading={savingDeactivate}
                disabled={!selectedCompanyId || savingActivate || savingDeactivate}
              >
                Desativar busca automática
              </Button>
            </div>

                        {(automationLoading || automationStatus?.config || selectedCompanyId) && (
              <div className="mt-4 rounded-sm border border-line bg-subtle p-3 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <p className="font-medium text-txt-primary">Status da busca automática (empresa selecionada)</p>
                  <button
                    type="button"
                    onClick={() => selectedCompanyId && void carregarAutomationStatus(selectedCompanyId)}
                    disabled={!selectedCompanyId || automationLoading}
                    className="inline-flex items-center gap-1 rounded-sm border border-line bg-surface px-2 py-1 text-[11px] text-txt-secondary hover:bg-subtle disabled:opacity-50"
                    title="Recarregar status da busca automática"
                  >
                    <RefreshCw className={`h-3.5 w-3.5 ${automationLoading ? 'animate-spin' : ''}`} />
                    Atualizar
                  </button>
                </div>
                {automationLoading ? (
                  <div className="mt-2 flex items-center gap-2 text-txt-secondary">
                    <Loader2 className="h-4 w-4 animate-spin" />
                    <span>Carregando status da busca automática...</span>
                  </div>
                ) : automationStatus?.config ? (
                  <>
                    <div className="mt-2 grid gap-1 text-txt-secondary sm:grid-cols-2">
                      <p><span className="text-txt-muted">Situação:</span> {automationStatus.config.enabled ? 'Ativa' : 'Desativada'}</p>
                      <p><span className="text-txt-muted">Ciência automática (NF-e recebida):</span> {automationStatus.config.manifestacao_ciencia_auto ? 'Autorizada' : 'Não autorizada'}</p>
                      <p><span className="text-txt-muted">Etapa atual:</span> {(() => {
                        const order = Array.isArray(automationStatus.config.priority_order) ? automationStatus.config.priority_order : []
                        const idx2 = Number(automationStatus.config.next_type_index || 0)
                        const id = order[idx2] || order[0]
                        const label = DOC_TYPE_OPTIONS.find((o) => o.id === id)?.label || id || '-'
                        return `${Math.min(idx2 + 1, Math.max(order.length, 1))} de ${order.length || 4} (${label})`
                      })()}</p>
                      <p><span className="text-txt-muted">Próxima execução:</span> {automationStatus.config.next_run_at ? new Date(automationStatus.config.next_run_at).toLocaleString('pt-BR') : '-'}</p>
                      <p><span className="text-txt-muted">Último ciclo concluído:</span> {automationStatus.config.last_cycle_completed_at ? new Date(automationStatus.config.last_cycle_completed_at).toLocaleString('pt-BR') : '-'}</p>
                      <p><span className="text-txt-muted">Próximo tipo (fila):</span> {(() => {
                        const order = Array.isArray(automationStatus.config.priority_order) ? automationStatus.config.priority_order : []
                        const idx2 = Number(automationStatus.config.next_type_index || 0)
                        const id = order[idx2] || order[0]
                        return DOC_TYPE_OPTIONS.find((o) => o.id === id)?.label || id || '-'
                      })()}</p>
                    </div>
                    {automationStatus.config.last_error && (
                      <p className="mt-2 text-amber-700">
                        Último bloqueio/erro: {String(automationStatus.config.last_blocked_reason || automationStatus.config.last_error)}
                      </p>
                    )}
                    <p className="mt-2 text-txt-muted">Regra: 1 tipo por vez, 30 min entre tipos, pausa de 12h ao fim do ciclo. Em bloqueio SEFAZ (ex.: 656), retoma pelo 1º após 12h.</p>
                  </>
                ) : (
                  <p className="mt-2 text-txt-secondary">Nenhum status carregado ainda. Clique em "Atualizar".</p>
                )}
              </div>
            )}
          </div>
        </Card>

        <Card className="p-5">
          <h2 className="text-sm font-semibold text-txt-primary">Retenção e responsabilidade</h2>
          <p className="mt-2 text-xs text-txt-secondary">Os arquivos XML ficam disponíveis no sistema por <strong>100 dias</strong>. Baixe e guarde suas notas antes desse prazo. Após 100 dias, o XML pode ser removido automaticamente; o registro mínimo pode ser mantido para histórico.</p>
        </Card>

        <Card className="p-5">
          <h2 className="text-sm font-semibold text-txt-primary">Sobre</h2>
          <dl className="mt-4 space-y-3 text-sm">
            <div className="flex justify-between"><dt className="text-txt-muted">Sistema</dt><dd className="font-medium text-txt-primary">MyXml Web 0.1.0</dd></div>
            <div className="flex justify-between"><dt className="text-txt-muted">Modelo</dt><dd className="font-medium text-txt-primary">NFC-e (65)</dd></div>
          </dl>
        </Card>
      </div>

      {showTermsCard && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" role="dialog" aria-modal="true" aria-label="Autorizar busca automática">
          <Card className="w-full max-w-lg p-5">
            <h2 className="text-sm font-semibold text-txt-primary">Autorizar busca automática</h2>
            <div className="mt-3 space-y-2 text-xs text-txt-secondary">
              <p>Ao autorizar, você permite que o sistema consulte e baixe automaticamente documentos fiscais dos certificados/empresas selecionados, na ordem de prioridade que você escolheu.</p>
              <p><strong>Como funciona:</strong> o sistema consulta 1 tipo por vez, aguarda 30 minutos para consultar o próximo e, ao terminar o ciclo, pausa por 12 horas. Depois, recomeça pelo primeiro da prioridade. Se a SEFAZ bloquear/limitar (ex.: erro 656) ou ocorrer falha, o sistema respeita a SEFAZ e retoma pelo primeiro da prioridade após 12 horas.</p>
              <p><strong>O que está autorizado nesta única permissão:</strong> consulta automática DF-e (distDFe/NSU) para NF-e recebida; Ciência da Operação/Manifestação do Destinatário (210210), quando aplicável, para NF-e recebida e para ajudar a liberar o XML completo; consulta de NF-e emitida usando chaves já conhecidas/importadas no sistema (sem descoberta automática por período); consulta automática de NFC-e; e consulta automática de NFS-e pelos serviços configurados.</p>
              <p><strong>Importante:</strong> a Manifestação do Destinatário se aplica apenas à NF-e recebida e pode ter efeitos fiscais/operacionais. O sistema não emite, não cancela e não transmite notas fiscais; ele apenas consulta/baixa documentos. Você pode desativar a qualquer momento em Configurações.</p>
            </div>
            <label className="mt-4 flex items-start gap-2 text-sm">
              <input type="checkbox" checked={termsAccepted} onChange={(e) => setTermsAccepted(e.target.checked)} className="mt-0.5" />
              <span>Li e concordo com a autorização única da busca automática (incluindo Ciência automática/Manifestação do Destinatário para NF-e recebida, quando aplicável).</span>
            </label>
            <div className="mt-5 flex items-center justify-end gap-2">
              <Button size="sm" variant="secondary" onClick={() => setShowTermsCard(false)} disabled={savingActivate}>Cancelar</Button>
              <Button size="sm" onClick={confirmarAceite} disabled={!termsAccepted || savingActivate} loading={savingActivate}>Confirmar ativacao</Button>
            </div>
          </Card>
        </div>
      )}

      {showDisableCard && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" role="dialog" aria-modal="true" aria-label="Desativar busca automática">
          <Card className="w-full max-w-md p-5">
            <h2 className="text-sm font-semibold text-txt-primary">Desativar busca automática</h2>
            <p className="mt-1 text-xs text-txt-secondary">Selecione somente os certificados que deseja desativar. Os não marcados permanecem autorizados.</p>
            <div className="mt-3 space-y-1 max-h-48 overflow-y-auto rounded-sm border border-line p-2">
              {authorizedCertificates.length === 0 ? (
                <p className="text-xs text-[var(--ink-muted)]">Nenhum certificado autorizado para busca automática.</p>
              ) : (
                authorizedCertificates.map((cert) => {
                  const id = cert.companyId
                  const checked = disableCertificateIds.includes(id)
                  return (
                    <label key={id} className="flex items-center gap-2 text-sm py-1">
                      <input
                        type="checkbox"
                        checked={checked}
                        disabled={savingDeactivate}
                        onChange={(e) => {
                          if (e.target.checked) {
                            setDisableCertificateIds((prev) => [...prev, id])
                          } else {
                            setDisableCertificateIds((prev) => prev.filter((x) => x !== id))
                          }
                        }}
                      />
                      <span className="flex-1 truncate">{cert.nomeExibicao || cert.razaoSocial} — CNPJ {cert.cnpj}</span>
                    </label>
                  )
                })
              )}
            </div>
            <div className="mt-5 flex items-center justify-end gap-2">
              <Button size="sm" variant="secondary" onClick={() => setShowDisableCard(false)} disabled={savingDeactivate}>Cancelar</Button>
              <Button size="sm" variant="danger" onClick={confirmarDesativar} disabled={savingDeactivate || disableCertificateIds.length === 0} loading={savingDeactivate}>Confirmar desativação</Button>
            </div>
          </Card>
        </div>
      )}
    </div>
  )
}
