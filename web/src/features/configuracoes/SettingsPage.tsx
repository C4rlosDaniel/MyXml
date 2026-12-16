import {
  AlertTriangle,
  Building2,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Eye,
  EyeOff,
  GripVertical,
  Info,
  Loader2,
  RefreshCw,
  Settings2,
  ShieldCheck,
  Upload,
  XCircle,
} from 'lucide-react'
import { useEffect, useRef, useState, type ChangeEvent } from 'react'
import { NavLink } from 'react-router-dom'
import { Button, Card, Input, useToast } from '@/design-system'
import { useAuth } from '@/features/auth/AuthProvider'
import { useCompany } from '@/features/empresas/CompanyProvider'
import { formatDate, maskCnpj } from '@/lib/masks'
import { cadastrosService } from '@/services/cadastros.service'
import { syncService, type SyncCertificate } from '@/services/sync.service'

interface CertificateStatus {
  cadastrado: boolean
  cnpj?: string
  razaoSocial?: string
  validade?: string
  titular?: string
}

type DocType = 'nfe_recebida' | 'nfe_emitida' | 'nfce' | 'nfse'
type TypePreference = { type: DocType; enabled: boolean; position: number }

const DOC_TYPES: Array<{ id: DocType; label: string; description: string; icon: string }> = [
  { id: 'nfe_recebida', label: 'NF-e recebida', description: 'Notas emitidas contra o CNPJ da empresa (Distribuição DF-e).', icon: '↓' },
  { id: 'nfe_emitida', label: 'NF-e emitida', description: 'Notas que a própria empresa emitiu.', icon: '↑' },
  { id: 'nfce', label: 'NFC-e', description: 'Cupons fiscais eletrônicos (modelo 65).', icon: '▣' },
  { id: 'nfse', label: 'NFS-e', description: 'Notas de serviço (Padrão Nacional/município).', icon: '▤' },
]
const DEFAULT_ORDER: DocType[] = ['nfe_recebida', 'nfce', 'nfe_emitida', 'nfse']

function normalizePreferences(value: unknown): TypePreference[] {
  if (!Array.isArray(value)) {
    return DEFAULT_ORDER.map((type, position) => ({ type, enabled: true, position }))
  }
  const seen = new Set<string>()
  const result: TypePreference[] = []
  value.forEach((item, index) => {
    const raw: Record<string, unknown> = typeof item === 'object' && item !== null ? item as Record<string, unknown> : { type: item }
    const type = String(raw.type ?? '')
    if (!DOC_TYPES.some((option) => option.id === type) || seen.has(type)) return
    seen.add(type)
    result.push({ type: type as DocType, enabled: raw.enabled !== false, position: Number(raw.position ?? index) })
  })
  return result.sort((a, b) => a.position - b.position)
}

function localDate(value: unknown): string {
  if (!value) return '—'
  return new Intl.DateTimeFormat('pt-BR', {
    dateStyle: 'short',
    timeStyle: 'medium',
    timeZone: 'America/Sao_Paulo',
  }).format(new Date(String(value)))
}

function certificateState(status: CertificateStatus | null): { label: string; className: string; icon: typeof CheckCircle2 } {
  if (!status?.cadastrado) return { label: 'Não enviado', className: 'border-line bg-subtle text-txt-muted', icon: Info }
  if (!status.validade) return { label: 'Cadastrado no cofre', className: 'border-success-border bg-success-soft text-success-fg', icon: CheckCircle2 }
  const days = (new Date(status.validade).getTime() - Date.now()) / 86400000
  if (days < 0) return { label: 'Vencido', className: 'border-danger-border bg-danger-soft text-danger-fg', icon: XCircle }
  if (days <= 30) return { label: 'Vence em até 30 dias', className: 'border-warning-border bg-warning-soft text-warning-fg', icon: AlertTriangle }
  return { label: 'Cadastrado no cofre', className: 'border-success-border bg-success-soft text-success-fg', icon: CheckCircle2 }
}

export function SettingsPage({ tab = 'geral' }: { tab?: 'geral' | 'busca-automatica' }) {
  const { success, info, error: showError } = useToast()
  const { profile } = useAuth()
  const { selectedCompany, selectedCompanyId } = useCompany()
  const canManageCertificate = profile?.role === 'admin' || profile?.role === 'gestor' || (profile?.role === 'contador' && profile.permissions == null)
  const [certFile, setCertFile] = useState<File | null>(null)
  const [certPassword, setCertPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [certStatus, setCertStatus] = useState<CertificateStatus | null>(null)
  const [certLoading, setCertLoading] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [showUpload, setShowUpload] = useState(false)
  const [certificates, setCertificates] = useState<SyncCertificate[]>([])
  const [companySearch, setCompanySearch] = useState('')
  const [selectedCompanyIds, setSelectedCompanyIds] = useState<string[]>([])
  const [statusCompanyId, setStatusCompanyId] = useState('')
  const [preferences, setPreferences] = useState<TypePreference[]>(normalizePreferences(null))
  const [automationStatus, setAutomationStatus] = useState<Record<string, unknown> | null>(null)
  const [automationLoading, setAutomationLoading] = useState(false)
  const [toggleLoading, setToggleLoading] = useState(false)
  const [savingTypes, setSavingTypes] = useState(false)
  const [saveIndicator, setSaveIndicator] = useState<'saved' | 'saving' | 'error'>('saved')
  const [showTerms, setShowTerms] = useState(false)
  const [termsAccepted, setTermsAccepted] = useState(false)
  const [draggedType, setDraggedType] = useState<DocType | null>(null)
  const saveTimer = useRef<number | null>(null)

  const selectedTypes = preferences.filter((item) => item.enabled).map((item) => item.type)
  const activeOrder = preferences.filter((item) => item.enabled).sort((a, b) => a.position - b.position)
  const config = (automationStatus?.config as Record<string, unknown> | undefined) ?? null
  const isEnabled = Boolean(config?.enabled)
  const filteredCertificates = certificates.filter((cert) => {
    const query = companySearch.trim().toLowerCase()
    return !query || `${cert.nomeExibicao} ${cert.razaoSocial} ${cert.cnpj}`.toLowerCase().includes(query)
  })
  const certificateIsValid = (cert: SyncCertificate) => Boolean(cert.validoAte && new Date(cert.validoAte).getTime() > Date.now())
  const selectedCompanies = certificates.filter((cert) => selectedCompanyIds.includes(cert.companyId) && certificateIsValid(cert))
  const statusCompany = certificates.find((cert) => cert.companyId === statusCompanyId) ?? selectedCompanies[0]
  const statusJobs = Array.isArray(config?.jobs) ? config?.jobs as Array<Record<string, unknown>> : []
  const nextRun = config?.next_run_at ? new Date(String(config.next_run_at)) : null
  const overdue = Boolean(isEnabled && nextRun && nextRun.getTime() < Date.now())
  const statusLabel = overdue ? 'Atrasada' : isEnabled ? 'Ativa' : 'Desativada'
  const statusClass = overdue ? 'text-warning-fg bg-warning-soft border-warning-border' : isEnabled ? 'text-success-fg bg-success-soft border-success-border' : 'text-txt-muted bg-subtle border-line'
  const StatusIcon = overdue ? AlertTriangle : isEnabled ? CheckCircle2 : Info

  const loadCertificate = async (companyId: string) => {
    setCertLoading(true)
    try {
      setCertStatus(await cadastrosService.getCertificateStatus(companyId))
    } catch {
      setCertStatus(null)
    } finally {
      setCertLoading(false)
    }
  }

  const loadAutomation = async (companyId: string) => {
    setAutomationLoading(true)
    try {
      const result = await syncService.getAutomation(companyId)
      setAutomationStatus(result)
      const loadedConfig = (result.config as Record<string, unknown> | undefined) ?? {}
      const loaded = normalizePreferences(loadedConfig.types)
      setPreferences(loaded)
      setSelectedCompanyIds((prev) => prev.length ? prev : loadedConfig.enabled ? [companyId] : [])
    } catch {
      setAutomationStatus(null)
      setPreferences(normalizePreferences(null))
    } finally {
      setAutomationLoading(false)
    }
  }

  useEffect(() => {
    if (!selectedCompanyId) {
      setCertStatus(null)
      setCertLoading(false)
      setAutomationStatus(null)
      setSelectedCompanyIds([])
      return
    }
    void loadCertificate(selectedCompanyId)
    void loadAutomation(selectedCompanyId)
    setStatusCompanyId(selectedCompanyId)
  }, [selectedCompanyId])

  useEffect(() => {
    syncService.listCertificates().then(setCertificates).catch(() => setCertificates([]))
  }, [])

  useEffect(() => {
    if (!selectedCompanyId || document.hidden) return
    const timer = window.setInterval(() => void loadAutomation(selectedCompanyId), 45_000)
    return () => window.clearInterval(timer)
  }, [selectedCompanyId])

  const updateTypes = (next: TypePreference[], changedOrder = false) => {
    const enabled = next.filter((item) => item.enabled)
    if (isEnabled && enabled.length === 0) {
      showError('Tipos de nota', 'Mantenha ao menos um tipo ou desative a busca automática.')
      return
    }
    const normalized = next.map((item, index) => ({ ...item, position: index }))
    setPreferences(normalized)
    setSaveIndicator('saving')
    if (saveTimer.current) window.clearTimeout(saveTimer.current)
    saveTimer.current = window.setTimeout(() => {
      if (!selectedCompanyId) return
      setSavingTypes(true)
      syncService.updateAutomation(selectedCompanyId, normalized.filter((item) => item.enabled).map((item) => item.type), normalized)
        .then(() => {
          setSaveIndicator('saved')
          success(changedOrder ? 'Ordem salva.' : 'Tipos de nota atualizados.')
          void loadAutomation(selectedCompanyId)
        })
        .catch((error) => {
          setSaveIndicator('error')
          showError('Não foi possível salvar. Tente novamente.', error instanceof Error ? error.message : undefined)
        })
        .finally(() => setSavingTypes(false))
    }, 600)
  }

  const toggleType = (type: DocType) => updateTypes(preferences.map((item) => item.type === type ? { ...item, enabled: !item.enabled } : item))

  const moveType = (type: DocType, direction: -1 | 1) => {
    const active = preferences.filter((item) => item.enabled).sort((a, b) => a.position - b.position)
    const index = active.findIndex((item) => item.type === type)
    const target = index + direction
    if (index < 0 || target < 0 || target >= active.length) return
    const swapped = [...active]
    const temp = swapped[index]; swapped[index] = swapped[target]; swapped[target] = temp
    const order = [...swapped, ...preferences.filter((item) => !item.enabled)]
    updateTypes(order.map((item, position) => ({ ...item, position })), true)
  }

  const enableAutomation = async () => {
    if (!selectedCompanies.length) {
      showError('Busca automática', 'Marque pelo menos uma empresa.')
      return
    }
    if (!selectedTypes.length) {
      showError('Busca automática', 'Marque pelo menos um tipo de nota.')
      return
    }
    setShowTerms(true)
  }

  const confirmEnable = async () => {
    if (!termsAccepted || !selectedCompanyId) return
    setToggleLoading(true)
    try {
      const fingerprints = selectedCompanies.map((cert) => cert.fingerprintSha256 ?? cert.companyId)
      await syncService.authorize(selectedCompanyId, fingerprints, {
        priorityOrder: activeOrder.map((item) => item.type),
        types: preferences,
        consentAccepted: true,
      })
      setShowTerms(false)
      success('Busca automática ativada.')
      await loadAutomation(selectedCompanyId)
    } catch (error) {
      showError('Não foi possível salvar. Tente novamente.', error instanceof Error ? error.message : undefined)
    } finally {
      setToggleLoading(false)
    }
  }

  const disableAutomation = async () => {
    if (!selectedCompanyIds.length) return
    setToggleLoading(true)
    try {
      for (const companyId of selectedCompanyIds) await syncService.revokeAuthorize(companyId)
      success('Busca automática desativada.')
      await loadAutomation(selectedCompanyId ?? selectedCompanyIds[0])
    } catch (error) {
      showError('Não foi possível salvar. Tente novamente.', error instanceof Error ? error.message : undefined)
    } finally {
      setToggleLoading(false)
    }
  }

  const sendCertificate = async () => {
    if (!selectedCompanyId) return info('Selecione uma empresa no topo da página para enviar o certificado.')
    if (!certFile || !certPassword) return showError('Informe o arquivo e a senha do certificado.')
    setUploading(true)
    try {
      await cadastrosService.uploadCertificate(selectedCompanyId, certFile, certPassword)
      success('Certificado enviado!', 'Guardado em cofre criptografado no servidor.')
      setCertFile(null); setCertPassword('')
      setCertStatus(await cadastrosService.getCertificateStatus(selectedCompanyId))
      syncService.listCertificates().then(setCertificates).catch(() => {})
      setShowUpload(false)
    } catch (error) {
      showError('Não foi possível enviar o certificado', error instanceof Error ? error.message : undefined)
    } finally {
      setUploading(false)
    }
  }

  const orderTypes = (type: DocType, event: React.DragEvent) => {
    event.preventDefault()
    if (!draggedType || draggedType === type) return
    const active = preferences.filter((item) => item.enabled).sort((a, b) => a.position - b.position)
    const from = active.findIndex((item) => item.type === draggedType)
    const to = active.findIndex((item) => item.type === type)
    if (from < 0 || to < 0) return
    const [moved] = active.splice(from, 1)
    active.splice(to, 0, moved)
    updateTypes([...active, ...preferences.filter((item) => !item.enabled)].map((item, position) => ({ ...item, position })), true)
    setDraggedType(null)
  }

  const state = certificateState(certStatus)
  const StateIcon = state.icon

  return (
    <div>
      <header className="mb-6 flex items-center gap-3">
        <span className="flex h-9 w-9 items-center justify-center rounded-sm bg-accent-soft text-primary-fg"><Settings2 className="h-4 w-4" /></span>
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-txt-primary">Configurações</h1>
          <p className="mt-1 text-sm text-txt-secondary">Certificado, busca automática e preferências da sua conta.</p>
        </div>
      </header>

      <div className="mb-5 flex gap-2 border-b border-line">
        <NavLink
          to="/configuracoes"
          end
          className={({ isActive }) => `inline-flex min-h-10 items-center border-b-2 px-3 text-sm font-medium ${isActive ? 'border-accent text-txt-primary' : 'border-transparent text-txt-muted hover:text-txt-primary'}`}
        >
          Geral
        </NavLink>
        <NavLink
          to="/configuracoes/busca-automatica"
          className={({ isActive }) => `inline-flex min-h-10 items-center border-b-2 px-3 text-sm font-medium ${isActive ? 'border-accent text-txt-primary' : 'border-transparent text-txt-muted hover:text-txt-primary'}`}
        >
          Busca automática
        </NavLink>
      </div>

      {tab === 'busca-automatica' ? (
        <Card className="min-w-0 p-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-sm font-semibold text-txt-primary">Busca automática</h2>
              <p className="mt-1 text-xs text-txt-secondary">O sistema busca suas notas sozinho, um tipo por vez, respeitando os limites da SEFAZ.</p>
            </div>
            <label className="flex min-h-10 items-center gap-2 text-xs font-medium text-txt-primary">
              <span>{isEnabled ? 'Ativada' : 'Desativada'}</span>
              <input type="checkbox" role="switch" aria-label="Ativar ou desativar busca automática" checked={isEnabled} disabled={toggleLoading || (!isEnabled && (!selectedCompanies.length || !selectedTypes.length))} onChange={(event) => event.target.checked ? void enableAutomation() : void disableAutomation()} className="h-5 w-5 accent-accent" />
            </label>
          </div>
          <p className="mt-3 text-xs text-txt-muted">{selectedCompanies.length} empresa(s) • {selectedTypes.length} tipo(s) de nota • {nextRun && !overdue ? `próxima busca em ${Math.max(0, Math.round((nextRun.getTime() - Date.now()) / 60000))} min` : overdue ? 'busca atrasada' : 'nenhuma busca agendada'}</p>
          {(!selectedCompanies.length || !selectedTypes.length) && <p className="mt-2 text-xs text-warning-fg">{!selectedCompanies.length ? 'Marque pelo menos uma empresa' : 'Marque pelo menos um tipo de nota'}</p>}

          <section className="mt-5">
            <h3 className="text-xs font-semibold text-txt-primary">1. Empresas que serão buscadas</h3>
            {certificates.length > 5 && <Input label="Buscar empresa" value={companySearch} onChange={(event) => setCompanySearch(event.target.value)} className="mt-2" />}
            <div className="mt-2 flex gap-3 text-xs">
              <button type="button" className="text-accent underline" onClick={() => setSelectedCompanyIds(filteredCertificates.filter(certificateIsValid).map((cert) => cert.companyId))}>Selecionar todas</button>
              <button type="button" className="text-accent underline" onClick={() => setSelectedCompanyIds([])}>Limpar</button>
            </div>
            {certificates.length === 0 ? (
              <div className="mt-3 rounded-sm border border-line bg-subtle p-4 text-xs text-txt-muted">Nenhum certificado disponível para o seu perfil. A busca automática só pode ser ativada por quem cadastrou o certificado ou por perfis com quem ele foi compartilhado. <a className="text-accent underline" href="/cadastros/empresas">Ir para Empresas</a></div>
            ) : (
              <div className="mt-2 max-h-48 space-y-1 overflow-y-auto rounded-sm border border-line p-2">
                {filteredCertificates.map((cert) => (
                  <label key={cert.companyId} className="flex min-h-10 items-center gap-2 rounded-sm px-2 text-xs hover:bg-subtle">
                    <input type="checkbox" checked={selectedCompanyIds.includes(cert.companyId)} disabled={!certificateIsValid(cert)} onChange={(event) => setSelectedCompanyIds((prev) => event.target.checked ? [...prev, cert.companyId] : prev.filter((id) => id !== cert.companyId))} />
                    <span className="min-w-0 flex-1 truncate">{cert.nomeExibicao || cert.razaoSocial} — CNPJ {maskCnpj(cert.cnpj)}</span>
                    <span className={`shrink-0 ${certificateIsValid(cert) ? 'text-success-fg' : 'text-danger-fg'}`}>{certificateIsValid(cert) ? 'válido' : 'vencido'}</span>
                  </label>
                ))}
              </div>
            )}
          </section>

          <section className="mt-5">
            <h3 className="text-xs font-semibold text-txt-primary">2. Tipos de nota para buscar automaticamente</h3>
            <div className="mt-2 grid gap-2 sm:grid-cols-2">
              {DOC_TYPES.map((option) => {
                const pref = preferences.find((item) => item.type === option.id)
                const active = Boolean(pref?.enabled)
                return (
                  <label key={option.id} className={`flex min-h-24 cursor-pointer gap-2 rounded-sm border p-3 ${active ? 'border-accent bg-accent-soft' : 'border-line bg-surface'}`}>
                    <input type="checkbox" checked={active} onChange={() => toggleType(option.id)} className="mt-1 h-4 w-4 accent-accent" />
                    <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-sm bg-subtle font-semibold text-accent">{option.icon}</span>
                    <span>
                      <span className="block text-xs font-semibold text-txt-primary">{option.label}</span>
                      <span className="mt-1 block text-[11px] text-txt-secondary">{option.description}</span>
                      {option.id === 'nfe_recebida' && <span className="mt-1 block text-[10px] text-txt-muted" title="Registra o evento fiscal em nome da empresa para ajudar a liberar o XML completo.">Ciência da Operação automática: {config?.manifestacao_ciencia_auto ? 'ativa' : 'inativa'}</span>}
                    </span>
                  </label>
                )
              })}
            </div>
          </section>

          <section className="mt-5">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-xs font-semibold text-txt-primary">3. Ordem das buscas</h3>
              <span className="text-[11px] text-txt-muted">{savingTypes || saveIndicator === 'saving' ? 'Salvando...' : saveIndicator === 'error' ? 'Não salvo' : 'Salvo'}</span>
            </div>
            <p className="mt-1 text-[11px] text-txt-muted">Um tipo por vez, com 30 min entre eles. No fim do ciclo, pausa de 12 h e recomeça pelo primeiro. <span title="Os limites da SEFAZ e o intervalo entre tipos são aplicados pelo worker." className="inline-flex"><Info className="h-3 w-3" /></span></p>
            <div className="mt-2 space-y-1">
              {activeOrder.map((item, index) => {
                const option = DOC_TYPES.find((entry) => entry.id === item.type)!
                return (
                  <div key={item.type} draggable onDragStart={() => setDraggedType(item.type)} onDragOver={(event) => event.preventDefault()} onDrop={(event) => orderTypes(item.type, event)} className="flex min-h-10 items-center gap-2 rounded-sm border border-line bg-subtle px-2 text-xs">
                    <GripVertical className="h-4 w-4 shrink-0 text-txt-muted" />
                    <span className="w-5 font-semibold text-txt-muted">{index + 1}.</span>
                    <span className="flex-1 text-txt-primary">{option.label}</span>
                    {activeOrder.length > 1 && (
                      <>
                        <button type="button" aria-label={`Subir ${option.label}`} className="rounded border border-line px-2 py-1 hover:bg-surface" onClick={() => moveType(item.type, -1)} disabled={index === 0}>↑</button>
                        <button type="button" aria-label={`Descer ${option.label}`} className="rounded border border-line px-2 py-1 hover:bg-surface" onClick={() => moveType(item.type, 1)} disabled={index === activeOrder.length - 1}>↓</button>
                      </>
                    )}
                  </div>
                )
              })}
            </div>
            {activeOrder.length === 1 && <p className="mt-2 text-[11px] text-txt-muted">Apenas um tipo selecionado.</p>}
            <p className="mt-2 text-[11px] text-txt-muted">A alteração vale a partir do próximo ciclo completo.</p>
          </section>

          <section className="mt-5 border-t border-line pt-4" aria-live="polite">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-xs font-semibold text-txt-primary">Situação{statusCompany ? ` - ${statusCompany.nomeExibicao || statusCompany.razaoSocial}` : ''}</h3>
                {selectedCompanies.length > 1 && (
                  <select aria-label="Empresa do status" value={statusCompany?.companyId ?? ''} onChange={(event) => { setStatusCompanyId(event.target.value); void loadAutomation(event.target.value) }} className="mt-1 h-8 max-w-full rounded border border-line bg-surface px-2 text-xs">
                    {selectedCompanies.map((company) => <option key={company.companyId} value={company.companyId}>{company.nomeExibicao || company.razaoSocial}</option>)}
                  </select>
                )}
                <span className={`mt-1 inline-flex items-center gap-1 rounded-full border px-2 py-1 text-[11px] ${statusClass}`}><StatusIcon className="h-3.5 w-3.5" />{statusLabel}</span>
              </div>
              <button type="button" onClick={() => statusCompanyId && void loadAutomation(statusCompanyId)} disabled={!statusCompanyId || automationLoading} className="inline-flex min-h-10 items-center gap-1 rounded-sm border border-line bg-surface px-2 text-[11px] text-txt-secondary hover:bg-subtle disabled:opacity-50"><RefreshCw className={`h-3.5 w-3.5 ${automationLoading ? 'animate-spin' : ''}`} /> Atualizar</button>
            </div>
            {automationLoading ? (
              <div className="mt-3 flex items-center gap-2 text-xs text-txt-secondary"><Loader2 className="h-4 w-4 animate-spin" /> Carregando status...</div>
            ) : (
              <>
                <div className="mt-3 grid gap-2 text-xs text-txt-secondary sm:grid-cols-2">
                  <p><span className="text-txt-muted">Etapa atual:</span> {activeOrder.length ? `${Math.min(Number(config?.next_type_index ?? 0) + 1, activeOrder.length)} de ${activeOrder.length} - ${DOC_TYPES.find((item) => item.id === activeOrder[Number(config?.next_type_index ?? 0)]?.type)?.label ?? '—'}` : '—'}</p>
                  <p><span className="text-txt-muted">Próxima execução:</span> {overdue ? <strong className="text-warning-fg">Atrasada ({localDate(config?.next_run_at)})</strong> : `${localDate(config?.next_run_at)}${nextRun ? ` (${Math.max(0, Math.round((nextRun.getTime() - Date.now()) / 60000))} min)` : ''}`}</p>
                  <p><span className="text-txt-muted">Próximo tipo:</span> {activeOrder[Number(config?.next_type_index ?? 0)] ? DOC_TYPES.find((item) => item.id === activeOrder[Number(config?.next_type_index ?? 0)].type)?.label : '—'}</p>
                  <p><span className="text-txt-muted">Último ciclo concluído:</span> {localDate(config?.last_cycle_completed_at)}</p>
                  {preferences.some((item) => item.type === 'nfe_recebida' && item.enabled) && <p><span className="text-txt-muted">Ciência automática:</span> {config?.manifestacao_ciencia_auto ? 'Ativa' : 'Inativa'}</p>}
                </div>
                <div className="mt-3 space-y-1">
                  <p className="text-[11px] font-medium text-txt-secondary">Por tipo</p>
                  {activeOrder.map((item) => {
                    const job = statusJobs.find((entry) => entry.document_type === item.type)
                    return <div key={item.type} className="flex items-center justify-between gap-2 rounded-sm bg-subtle px-2 py-1.5 text-[11px]"><span>{DOC_TYPES.find((entry) => entry.id === item.type)?.label}</span><span className="text-right text-txt-muted">{job ? `${localDate(job.finished_at || job.created_at)} · ${job.status === 'completed' ? 'concluído' : job.error_message || job.status}` : 'sem execução registrada'}</span></div>
                  })}
                </div>
              </>
            )}
          </section>
        </Card>
      ) : (
        <div className="max-w-3xl space-y-5">
          <Card className="p-5">
            <div className="flex items-center justify-between gap-2">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-txt-primary"><ShieldCheck className="h-4 w-4" /> Certificado digital A1</h2>
              <button type="button" onClick={() => selectedCompanyId && void loadCertificate(selectedCompanyId)} disabled={!selectedCompanyId || certLoading} className="inline-flex min-h-10 items-center gap-1 rounded-sm border border-line bg-surface px-2 text-[11px] text-txt-secondary hover:bg-subtle disabled:opacity-50" title="Atualizar certificado"><RefreshCw className={`h-3.5 w-3.5 ${certLoading ? 'animate-spin' : ''}`} /> Atualizar</button>
            </div>
            {!selectedCompanyId ? (
              <div className="mt-4 flex flex-col items-center rounded-sm border border-line bg-subtle p-6 text-center text-sm text-txt-secondary"><Building2 className="mb-2 h-7 w-7 text-txt-muted" /><p>Selecione uma empresa no topo da página para ver ou enviar o certificado</p></div>
            ) : (
              <>
                <div className="mt-4 rounded-sm border border-line bg-subtle p-4">
                  <p className="text-xs font-medium text-txt-secondary">Empresa</p>
                  <p className="mt-0.5 truncate text-sm font-semibold text-txt-primary">{selectedCompany?.nomeExibicao || selectedCompany?.razaoSocial || '—'}</p>
                  {certLoading ? <div className="mt-3 flex items-center gap-2 text-xs text-txt-secondary"><Loader2 className="h-4 w-4 animate-spin" /> Carregando informações...</div> : (
                    <div className={`mt-3 flex items-start gap-2 rounded-sm border p-3 text-xs ${state.className}`}><StateIcon className="mt-0.5 h-4 w-4 shrink-0" /><div><p className="font-semibold">{state.label}</p><p className="mt-1">CNPJ: {maskCnpj(String(certStatus?.cnpj || selectedCompany?.cnpj || '')) || '—'}</p>{certStatus?.validade && <p>Validade: {formatDate(certStatus.validade)}</p>}{certStatus?.titular && <p>Titular: {certStatus.titular}</p>}</div></div>
                  )}
                </div>
                {canManageCertificate && <div className="mt-4 rounded-sm border border-line">
                  <button type="button" className="flex min-h-11 w-full items-center justify-between px-3 text-left text-sm font-medium text-txt-primary" onClick={() => setShowUpload((value) => !value)}><span>Enviar ou trocar certificado</span>{showUpload ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}</button>
                  {showUpload && <div className="space-y-3 border-t border-line p-3"><input type="file" accept=".pfx,.p12" onChange={(event: ChangeEvent<HTMLInputElement>) => setCertFile(event.target.files?.[0] ?? null)} className="field h-10 w-full px-3 py-2 text-xs text-txt-secondary" /><div className="relative"><Input label="Senha do certificado" type={showPassword ? 'text' : 'password'} value={certPassword} onChange={(event) => setCertPassword(event.target.value)} /><button type="button" onClick={() => setShowPassword((value) => !value)} className="absolute right-2 top-7 flex h-8 w-8 items-center justify-center text-txt-muted" aria-label={showPassword ? 'Ocultar senha' : 'Mostrar senha'}>{showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}</button></div><Button size="sm" loading={uploading} disabled={!certFile || !certPassword} onClick={() => void sendCertificate()}><Upload className="h-4 w-4" /> Enviar certificado ao cofre</Button></div>}
                </div>}
              </>
            )}
          </Card>
          <Card className="p-5"><h2 className="text-sm font-semibold text-txt-primary">Retenção e responsabilidade</h2><p className="mt-2 text-xs text-txt-secondary">Os arquivos XML ficam disponíveis no sistema por <strong>100 dias úteis</strong>. Baixe e guarde suas notas antes desse prazo. Após esse período, o XML pode ser removido automaticamente; o registro mínimo pode ser mantido para histórico.</p></Card>
          <Card className="p-5"><h2 className="text-sm font-semibold text-txt-primary">Sobre</h2><p className="mt-3 text-sm font-medium text-txt-primary">MyXml Web 0.1.0</p></Card>
        </div>
      )}

      {showTerms && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" role="dialog" aria-modal="true" aria-label="Autorizar busca automática">
          <Card className="w-full max-w-lg p-5">
            <h2 className="text-sm font-semibold text-txt-primary">Autorizar busca automática</h2>
            <p className="mt-3 text-xs text-txt-secondary">O sistema consulta apenas os tipos e empresas selecionados, um tipo por vez, respeitando os limites da SEFAZ. A Ciência da Operação pode ser registrada para NF-e recebida e tem efeitos fiscais/operacionais.</p>
            <label className="mt-4 flex items-start gap-2 text-sm">
              <input type="checkbox" checked={termsAccepted} onChange={(event) => setTermsAccepted(event.target.checked)} className="mt-0.5" />
              <span>Li e concordo com a autorização da busca automática.</span>
            </label>
            <div className="mt-5 flex justify-end gap-2">
              <Button variant="secondary" onClick={() => setShowTerms(false)} disabled={toggleLoading}>Cancelar</Button>
              <Button onClick={() => void confirmEnable()} disabled={!termsAccepted || toggleLoading} loading={toggleLoading}>Confirmar ativação</Button>
            </div>
          </Card>
        </div>
      )}
    </div>
  )
}
