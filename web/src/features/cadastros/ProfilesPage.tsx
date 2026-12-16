import {
  CheckCircle2,
  CircleAlert,
  Copy,
  Edit3,
  Eye,
  EyeOff,
  KeyRound,
  Plus,
  RefreshCw,
  Settings,
  ShieldOff,
  Trash2,
  Users,
} from 'lucide-react'
import * as DropdownMenu from '@radix-ui/react-dropdown-menu'
import { useCallback, useEffect, useState } from 'react'
import {
  Button,
  Card,
  Input,
  Modal,
  Skeleton,
  StatusBadge,
  Table,
  useToast,
  type Column,
} from '@/design-system'
import { useAuth } from '@/features/auth/AuthProvider'
import { CnpjInput } from '@/components/CnpjInput'
import { formatDate, isValidCnpj, onlyDigits } from '@/lib/masks'
import { ALL_PERMISSION_KEYS, PERMISSION_GROUPS } from '@/lib/permissions'
import { licenseService } from '@/services/license.service'
import {
  profilesService,
  type AvailableCertificate,
  type ManagedProfile,
} from '@/services/profiles.service'
import type { LicenseStatus } from '@/types'

const DURATIONS = [
  { value: 30, label: '30 dias' },
  { value: 90, label: '90 dias' },
  { value: 180, label: '6 meses' },
  { value: 365, label: '1 ano' },
  { value: 0, label: 'Sem prazo definido' },
]

const emptyCreate = {
  fullName: '',
  email: '',
  password: '',
  cnpjResponsavel: '',
  role: 'contador' as 'gestor' | 'contador',
  days: 30,
  maxContadores: 5,
  maxCertificados: '',
}

export function ProfilesPage() {
  const { profile } = useAuth()
  const { success, error: showError, info } = useToast()
  const [items, setItems] = useState<ManagedProfile[]>([])
  const [loading, setLoading] = useState(true)
  const [actorRole, setActorRole] = useState<'admin' | 'gestor' | 'contador'>('contador')
  const [limit, setLimit] = useState<{ used: number | null; max: number | null }>({
    used: null,
    max: null,
  })

  const [availableCerts, setAvailableCerts] = useState<AvailableCertificate[]>([])
  const [certsLoaded, setCertsLoaded] = useState(false)

  const [createOpen, setCreateOpen] = useState(false)
  const [createForm, setCreateForm] = useState(emptyCreate)
  const [createCerts, setCreateCerts] = useState<string[]>([])
  const [createPerms, setCreatePerms] = useState<string[]>(['dashboard'])
  const [creating, setCreating] = useState(false)

  const [codeModal, setCodeModal] = useState<{ code: string; name: string } | null>(null)

  const [editing, setEditing] = useState<ManagedProfile | null>(null)
  const [editForm, setEditForm] = useState({
    fullName: '',
    status: 'ativo' as LicenseStatus,
    maxContadores: 0,
    maxCertificados: '',
    days: '30',
  })
  const [editCerts, setEditCerts] = useState<string[]>([])
  const [editPerms, setEditPerms] = useState<string[]>([])
  const [savingEdit, setSavingEdit] = useState(false)


  const [resetTarget, setResetTarget] = useState<ManagedProfile | null>(null)
  const [newPassword, setNewPassword] = useState('')
  const [resetBusy, setResetBusy] = useState(false)

  const [deleteTarget, setDeleteTarget] = useState<ManagedProfile | null>(null)
  const [deleteBusy, setDeleteBusy] = useState(false)
  const [deleteAdminPassword, setDeleteAdminPassword] = useState('')
  const [deleteData, setDeleteData] = useState(false)
  const [showDeleteAdminPassword, setShowDeleteAdminPassword] = useState(false)
  const [codeBusy, setCodeBusy] = useState<string | null>(null)

  const [passwordTarget, setPasswordTarget] = useState<ManagedProfile | null>(null)
  const [adminPassword, setAdminPassword] = useState('')
  const [showAdminPassword, setShowAdminPassword] = useState(false)
  const [revealedPassword, setRevealedPassword] = useState<string | null>(null)
  const [showRevealed, setShowRevealed] = useState(false)
  const [passwordBusy, setPasswordBusy] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const data = await profilesService.list()
      setItems(data.items)
      setActorRole(data.role)
      setLimit(data.limit)
    } catch (err) {
      showError('Não foi possível carregar os perfis', err instanceof Error ? err.message : undefined)
    } finally {
      setLoading(false)
    }
  }, [showError])

  const loadCertificates = useCallback(async () => {
    if (certsLoaded) return
    try {
      setAvailableCerts(await profilesService.availableCertificates())
      setCertsLoaded(true)
    } catch (err) {
      showError('Não foi possível carregar os certificados', err instanceof Error ? err.message : undefined)
    }
  }, [certsLoaded, showError])

  useEffect(() => {
    void load()
  }, [load])

  const limitReached =
    actorRole === 'gestor' && limit.max !== null && limit.used !== null && limit.used >= limit.max

  const openCreate = () => {
    if (limitReached) {
      info(
        'Limite atingido',
        `Você já usa ${limit.used} de ${limit.max} perfis. Peça ao administrador para aumentar o limite.`,
      )
      return
    }
    setCreateForm({ ...emptyCreate, role: actorRole === 'gestor' ? 'contador' : 'contador' })
    setCreateCerts([])
    setCreatePerms(['dashboard'])
    setCreateOpen(true)
    void loadCertificates()
  }

  const openEdit = (row: ManagedProfile) => {
    setEditing(row)
    setEditForm({
      fullName: row.fullName,
      status: (row.licenseStatus as LicenseStatus) ?? 'ativo',
      maxContadores: row.maxContadores ?? 0,
      maxCertificados: row.maxCertificadosEmpresas == null ? '' : String(row.maxCertificadosEmpresas),
      days: '',
    })
    setEditCerts(row.certificateCompanyIds)
    setEditPerms(
      row.permissions === null
        ? [...ALL_PERMISSION_KEYS]
        : ALL_PERMISSION_KEYS.filter((key) => Boolean(row.permissions?.[key])),
    )
    if (row.role === 'contador' || row.role === 'gestor') void loadCertificates()
  }

  const toggle = (list: string[], setList: (next: string[]) => void, key: string) => {
    setList(list.includes(key) ? list.filter((item) => item !== key) : [...list, key])
  }

  const permissionsObject = (selected: string[]): Record<string, boolean> =>
    Object.fromEntries(ALL_PERMISSION_KEYS.map((key) => [key, selected.includes(key)]))

  const submitCreate = async () => {
    if (createForm.fullName.trim().length < 2) {
      showError('Nome obrigatório', 'Informe o nome do usuário.')
      return
    }
    if (!createForm.email.includes('@') || !createForm.email.split('@')[1]?.includes('.')) {
      showError('E-mail inválido', 'Confira o e-mail informado.')
      return
    }
    if (createForm.password.length < 6) {
      showError('Senha fraca', 'A senha deve ter pelo menos 6 caracteres.')
      return
    }
    if (!isValidCnpj(createForm.cnpjResponsavel)) {
      showError('CNPJ inválido', 'Informe o CNPJ válido da empresa que o usuário responde.')
      return
    }
    setCreating(true)
    try {
      const result = await profilesService.create({
        full_name: createForm.fullName.trim(),
        email: createForm.email.trim().toLowerCase(),
        password: createForm.password,
        cnpj_responsavel: onlyDigits(createForm.cnpjResponsavel),
        role: createForm.role,
        days: createForm.days,
        max_contadores: createForm.role === 'gestor' ? createForm.maxContadores : null,
        max_certificados_empresas: createForm.maxCertificados.trim() === '' ? null : Math.max(0, Number(createForm.maxCertificados)),
        certificate_company_ids: createCerts,
        permissions: createForm.role === 'contador' ? permissionsObject(createPerms) : null,
      })
      setCreateOpen(false)
      setCodeModal({ code: result.code, name: result.profile.fullName })
      success('Perfil criado!', 'Guarde o código de licença e repasse ao usuário.')
      await load()
    } catch (err) {
      showError('Não foi possível criar o perfil', err instanceof Error ? err.message : undefined)
    } finally {
      setCreating(false)
    }
  }

  const submitEdit = async () => {
    if (!editing) return
    setSavingEdit(true)
    try {
      await profilesService.update(editing.id, {
        full_name: editForm.fullName.trim(),
        status: editForm.status,
        ...(editForm.days !== '' ? { days: Number(editForm.days) } : {}),
        ...(actorRole === 'admin'
          ? { max_certificados_empresas: editForm.maxCertificados.trim() === '' ? null : Math.max(0, Number(editForm.maxCertificados)) }
          : {}),
        ...(editing.role === 'gestor' ? { max_contadores: editForm.maxContadores } : {}),
        ...(editing.role === 'contador'
          ? {
              certificate_company_ids: editCerts,
              permissions: permissionsObject(editPerms),
            }
          : editing.role === 'gestor'
            ? { certificate_company_ids: editCerts }
            : {}),
      })
      success('Perfil atualizado!')
      setEditing(null)
      await load()
    } catch (err) {
      showError('Não foi possível salvar', err instanceof Error ? err.message : undefined)
    } finally {
      setSavingEdit(false)
    }
  }

  const toggleStatus = async (row: ManagedProfile) => {
    const next = row.licenseStatus === 'ativo' ? 'bloqueado' : 'ativo'
    try {
      await profilesService.update(row.id, { status: next })
      success(next === 'ativo' ? 'Perfil ativado.' : 'Perfil bloqueado.')
      await load()
    } catch (err) {
      showError('Não foi possível alterar a situação', err instanceof Error ? err.message : undefined)
    }
  }

  const generateCode = async (row: ManagedProfile) => {
    setCodeBusy(row.id)
    try {
      const code = await profilesService.generateCode(row.id)
      setCodeModal({ code, name: row.fullName })
      success('Novo código gerado.', 'O código anterior ainda não usado foi invalidado.')
      await load()
    } catch (err) {
      showError('Não foi possível gerar o código', err instanceof Error ? err.message : undefined)
    } finally {
      setCodeBusy(null)
    }
  }

  const submitReset = async () => {
    if (!resetTarget) return
    if (newPassword.length < 6) {
      showError('Senha fraca', 'A senha deve ter pelo menos 6 caracteres.')
      return
    }
    setResetBusy(true)
    try {
      await profilesService.resetPassword(resetTarget.id, newPassword)
      success('Senha redefinida.')
      setResetTarget(null)
      setNewPassword('')
    } catch (err) {
      showError('Não foi possível redefinir', err instanceof Error ? err.message : undefined)
    } finally {
      setResetBusy(false)
    }
  }

  const closeDelete = () => {
    setDeleteTarget(null)
    setDeleteAdminPassword('')
    setDeleteData(false)
    setShowDeleteAdminPassword(false)
  }

  const submitDelete = async () => {
    if (!deleteTarget) return
    if (actorRole === 'admin') {
      if (!deleteAdminPassword) {
        showError('Informe a senha do administrador.')
        return
      }
      if (!deleteTarget.licenseId) {
        showError('Licença do perfil não encontrada.')
        return
      }
      setDeleteBusy(true)
      try {
        await licenseService.deleteUser(deleteTarget.licenseId, deleteAdminPassword, profile?.id, deleteData)
        success('Perfil removido.', deleteData ? 'Usuário e dados relacionados removidos.' : 'Usuário removido do sistema.')
        closeDelete()
        await load()
      } catch (err) {
        showError('Não foi possível remover', err instanceof Error ? err.message : undefined)
      } finally {
        setDeleteBusy(false)
      }
      return
    }
    setDeleteBusy(true)
    try {
      await profilesService.remove(deleteTarget.id)
      success('Perfil removido.')
      closeDelete()
      await load()
    } catch (err) {
      showError('Não foi possível remover', err instanceof Error ? err.message : undefined)
    } finally {
      setDeleteBusy(false)
    }
  }

  const openPassword = (row: ManagedProfile) => {
    setPasswordTarget(row)
    setAdminPassword('')
    setShowAdminPassword(false)
    setRevealedPassword(null)
    setShowRevealed(false)
  }

  const closePassword = () => {
    setPasswordTarget(null)
    setAdminPassword('')
    setShowAdminPassword(false)
    setRevealedPassword(null)
    setShowRevealed(false)
  }

  const submitPasswordView = async () => {
    if (!passwordTarget) return
    if (!adminPassword) {
      showError('Informe a senha do administrador.')
      return
    }
    if (!passwordTarget.licenseId) {
      showError('Licença do perfil não encontrada.')
      return
    }
    setPasswordBusy(true)
    try {
      const senha = await licenseService.getUserPassword(passwordTarget.licenseId, adminPassword, profile?.id)
      setRevealedPassword(senha)
      setShowRevealed(true)
    } catch (err) {
      showError('Não foi possível consultar a senha', err instanceof Error ? err.message : undefined)
    } finally {
      setPasswordBusy(false)
    }
  }

  const columns: Column<ManagedProfile>[] = [
      {
        key: 'user',
        header: 'Perfil',
        render: (row) => (
          <div className="min-w-0">
            <p className="truncate font-semibold text-txt-primary">{row.fullName}</p>
            <p className="truncate text-xs text-txt-muted">{row.email}</p>
          </div>
        ),
      },
      {
        key: 'role',
        header: 'Papel',
        render: (row) => (
          <span className="rounded-full bg-subtle px-2 py-1 text-xs font-semibold text-txt-secondary">
            {row.role === 'admin' ? 'Administrador' : row.role === 'gestor' ? 'Gestor' : 'Contador'}
          </span>
        ),
      },
      {
        key: 'status',
        header: 'Situação',
        size: 150,
        mobileValueClassName: 'flex-1 text-left',
        render: (row) => {
          if (row.role !== 'admin' && row.licenseStatus === 'ativo' && row.termsAccepted === false) {
            return (
              <span
                className="inline-flex items-center gap-1.5 rounded-full border border-warning-border bg-warning-soft px-2.5 py-1 text-xs font-semibold text-warning-fg"
                title="O usuário precisa aceitar os termos de uso para concluir a ativação."
              >
                <CircleAlert className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                <span>Aceite pendente</span>
              </span>
            )
          }
          return <StatusBadge status={(row.licenseStatus as LicenseStatus) ?? 'pendente'} />
        },
      },
      {
        key: 'validade',
        header: 'Validade',
        render: (row) =>
          row.validUntil ? formatDate(row.validUntil) : <span className="text-txt-muted">Indefinida</span>,
      },
      {
        key: 'certLimit',
        header: 'Limite cert.',
        render: (row) => <span className="tabular text-sm">{row.maxCertificadosEmpresas ?? 'Sem limite'}</span>,
      },
      {
        key: 'certs',
        header: 'Certificados',
        render: (row) =>
          row.role === 'admin' ? (
            <span className="text-txt-muted">Não se aplica</span>
          ) : row.certificateCompanyIds.length ? (
            <span className="text-sm">{row.certificateCompanyIds.length} vinculado(s)</span>
          ) : (
            <span className="text-txt-muted">Nenhum</span>
          ),
      },
      {
        key: 'permissions',
        header: 'Permissões',
        render: (row) =>
          row.role !== 'contador' ? (
            <span className="text-txt-muted">Acesso completo</span>
          ) : (
            <span className="text-sm">
              {(row.permissions === null
                ? ALL_PERMISSION_KEYS.length
                : ALL_PERMISSION_KEYS.filter((key) => row.permissions?.[key]).length)}{' '}
              de {ALL_PERMISSION_KEYS.length}
            </span>
          ),
      },
      {
        key: 'actions',
        header: 'Ações',
        render: (row) => {
          if (row.role === 'admin') return <span className="text-txt-muted">—</span>
          const busy = codeBusy === row.id
          return (
            <DropdownMenu.Root modal={false}>
              <DropdownMenu.Trigger asChild>
                <button
                  type="button"
                  aria-label="Abrir ações"
                  aria-haspopup="menu"
                  className="inline-flex h-9 w-9 items-center justify-center rounded-sm border border-line bg-surface text-txt-secondary transition-colors hover:bg-hover hover:text-txt-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-50"
                  title="Configurações"
                >
                  <Settings className="h-4 w-4" />
                </button>
              </DropdownMenu.Trigger>
              <DropdownMenu.Portal>
                <DropdownMenu.Content
                  align="end"
                  sideOffset={6}
                  collisionPadding={8}
                  className="z-50 min-w-[190px] rounded-md border border-line bg-surface p-1 shadow-lg outline-none data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0 data-[state=closed]:zoom-out-95 data-[state=open]:zoom-in-95"
                >
                  <DropdownMenu.Item
                    className="flex cursor-pointer select-none items-center gap-2 rounded-sm px-3 py-2 text-sm text-txt-secondary outline-none hover:bg-hover focus:bg-hover data-[disabled]:pointer-events-none data-[disabled]:opacity-50"
                    onSelect={() => openEdit(row)}
                  >
                    <Edit3 className="h-4 w-4" /> Editar
                  </DropdownMenu.Item>
                  <DropdownMenu.Item
                    className="flex cursor-pointer select-none items-center gap-2 rounded-sm px-3 py-2 text-sm text-danger-fg outline-none hover:bg-danger-soft focus:bg-danger-soft"
                    onSelect={() => void toggleStatus(row)}
                  >
                    {row.licenseStatus === 'ativo' ? <ShieldOff className="h-4 w-4" /> : <CheckCircle2 className="h-4 w-4" />}
                    {row.licenseStatus === 'ativo' ? 'Bloquear' : 'Ativar'}
                  </DropdownMenu.Item>
                  <DropdownMenu.Item
                    className="flex cursor-pointer select-none items-center gap-2 rounded-sm px-3 py-2 text-sm text-txt-secondary outline-none hover:bg-hover focus:bg-hover"
                    onSelect={() => setResetTarget(row)}
                  >
                    <KeyRound className="h-4 w-4" /> Senha
                  </DropdownMenu.Item>
                  {actorRole === 'admin' && (
                    <DropdownMenu.Item
                      className="flex cursor-pointer select-none items-center gap-2 rounded-sm px-3 py-2 text-sm text-txt-secondary outline-none hover:bg-hover focus:bg-hover"
                      onSelect={() => openPassword(row)}
                    >
                      <Eye className="h-4 w-4" /> Ver senha
                    </DropdownMenu.Item>
                  )}
                  <DropdownMenu.Item
                    className="flex cursor-pointer select-none items-center gap-2 rounded-sm px-3 py-2 text-sm text-txt-secondary outline-none hover:bg-hover focus:bg-hover data-[disabled]:pointer-events-none data-[disabled]:opacity-50"
                    disabled={busy}
                    onSelect={() => { if (!busy) void generateCode(row) }}
                  >
                    <RefreshCw className={busy ? 'h-4 w-4 animate-spin' : 'h-4 w-4'} />
                    {busy ? 'Gerando código...' : 'Novo código'}
                  </DropdownMenu.Item>
                  <DropdownMenu.Separator className="my-1 h-px bg-line" />
                  <DropdownMenu.Item
                    className="flex cursor-pointer select-none items-center gap-2 rounded-sm px-3 py-2 text-sm text-danger-fg outline-none hover:bg-danger-soft focus:bg-danger-soft"
                    onSelect={() => setDeleteTarget(row)}
                  >
                    <Trash2 className="h-4 w-4" /> Excluir
                  </DropdownMenu.Item>
                </DropdownMenu.Content>
              </DropdownMenu.Portal>
            </DropdownMenu.Root>
          )
        },
      },
  ]

  const renderPermissionPicker = (selected: string[], setSelected: (next: string[]) => void) => (
    <div className="space-y-4">
      {PERMISSION_GROUPS.map((group) => (
        <div key={group.label}>
          <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-txt-muted">
            {group.label}
          </p>
          <div className="grid gap-2 sm:grid-cols-2">
            {group.items.map((item) => (
              <label
                key={item.key}
                className="flex cursor-pointer items-center gap-2 rounded-sm border border-line bg-subtle px-3 py-2 text-sm text-txt-secondary"
              >
                <input
                  type="checkbox"
                  checked={selected.includes(item.key)}
                  onChange={() => toggle(selected, setSelected, item.key)}
                />
                <span>{item.label}</span>
              </label>
            ))}
          </div>
        </div>
      ))}
      <p className="text-xs text-txt-muted">
        Cadastros &gt; Perfis, criação de perfis, vínculo de certificados e geração de códigos
        nunca são liberados ao Contador.
      </p>
    </div>
  )

  const renderCertificatePicker = (selected: string[], setSelected: (next: string[]) => void) => (
    <div className="space-y-2">
      {availableCerts.length === 0 ? (
        <p className="text-sm text-txt-muted">
          Nenhum certificado disponível. Cadastre o certificado em Empresas primeiro.
        </p>
      ) : (
        availableCerts.map((cert) => (
          <label
            key={cert.companyId}
            className="flex cursor-pointer items-start gap-2 rounded-sm border border-line bg-subtle px-3 py-2 text-sm"
          >
            <input
              type="checkbox"
              className="mt-0.5"
              checked={selected.includes(cert.companyId)}
              onChange={() => toggle(selected, setSelected, cert.companyId)}
            />
            <span className="min-w-0">
              <span className="block truncate font-medium text-txt-primary">
                {cert.nomeExibicao || cert.razaoSocial}
              </span>
              <span className="block truncate text-xs text-txt-muted">{cert.razaoSocial}</span>
            </span>
          </label>
        ))
      )}
    </div>
  )

  return (
    <div>
      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div className="flex items-center gap-3">
          <span className="flex h-9 w-9 items-center justify-center rounded-sm bg-accent-soft text-primary-fg">
            <Users className="h-4 w-4" />
          </span>
          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-txt-primary">Perfis</h1>
            <p className="mt-1 text-sm text-txt-secondary">
              Gerencie Seus Perfis
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {actorRole === 'gestor' && (
            <span className="rounded-full border border-line bg-subtle px-3 py-1.5 text-xs font-semibold text-txt-secondary">
              {limit.used ?? 0} de {limit.max ?? 0} perfis utilizados
            </span>
          )}
          <Button variant="secondary" size="sm" onClick={() => void load()}>
            Atualizar lista
          </Button>
          <Button size="sm" onClick={openCreate} disabled={limitReached}>
            <Plus className="h-4 w-4" /> Criar perfil
          </Button>
        </div>
      </div>

      {limitReached && (
        <div className="mb-4 rounded-sm border border-warning-border bg-warning-soft p-3 text-sm text-warning-fg">
          Limite de perfis atingido ({limit.used} de {limit.max}). O botão de criar fica bloqueado
          até o administrador aumentar o limite.
        </div>
      )}

      <Card className="p-4 sm:p-5">
        {loading ? (
          <div className="space-y-3">
            {Array.from({ length: 3 }).map((_, index) => (
              <Skeleton key={index} className="h-16 w-full" />
            ))}
          </div>
        ) : (
          <Table
            columns={columns}
            data={items}
            rowKey={(row) => row.id}
            empty={
              <div className="flex flex-col items-center gap-3 rounded-sm surface p-10 text-center">
                <Users className="h-8 w-8 text-txt-muted" />
                <p className="text-sm font-semibold text-txt-primary">Nenhum perfil encontrado</p>
                <p className="text-xs text-txt-muted">
                  {actorRole === 'gestor'
                    ? 'Crie o primeiro Contador para começar.'
                    : 'Crie o primeiro Gestor ou Contador para começar.'}
                </p>
              </div>
            }
          />
        )}
      </Card>

      {/* Criar perfil */}
      <Modal
        open={createOpen}
        onOpenChange={setCreateOpen}
        title="Criar perfil"
        description="O código de licença será exibido uma única vez após a criação."
        size="lg"
        footer={
          <>
            <Button variant="secondary" onClick={() => setCreateOpen(false)}>
              Cancelar
            </Button>
            <Button loading={creating} loadingText="Criando..." onClick={submitCreate}>
              Criar perfil
            </Button>
          </>
        }
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Input
            label="Nome completo"
            containerClassName="sm:col-span-2"
            value={createForm.fullName}
            onChange={(event) => setCreateForm({ ...createForm, fullName: event.target.value })}
          />
          <Input
            label="E-mail"
            type="email"
            containerClassName="sm:col-span-2"
            value={createForm.email}
            onChange={(event) => setCreateForm({ ...createForm, email: event.target.value })}
          />
          <CnpjInput
            label="CNPJ da empresa que responde"
            required
            containerClassName="sm:col-span-2"
            placeholder="00.000.000/0000-00"
            value={createForm.cnpjResponsavel}
            onValueChange={(digits) => setCreateForm({ ...createForm, cnpjResponsavel: digits })}
          />
          <Input
            label="Senha inicial"
            type="password"
            value={createForm.password}
            onChange={(event) => setCreateForm({ ...createForm, password: event.target.value })}
          />
          <div>
            <label className="mb-1.5 block text-xs font-medium text-txt-secondary" htmlFor="novo-papel">
              Perfil
            </label>
            <select
              id="novo-papel"
              className="field h-10 w-full px-3 text-sm"
              value={createForm.role}
              disabled={actorRole === 'gestor'}
              onChange={(event) => {
                const role = event.target.value as 'gestor' | 'contador'
                setCreateForm({ ...createForm, role })
                setCreateCerts([])
                setCreatePerms(['dashboard'])
                if (role === 'contador') void loadCertificates()
              }}
            >
              <option value="contador">Contador</option>
              {actorRole === 'admin' && <option value="gestor">Gestor</option>}
            </select>
          </div>
          <div>
            <label className="mb-1.5 block text-xs font-medium text-txt-secondary" htmlFor="novo-prazo">
              Tempo de uso
            </label>
            <select
              id="novo-prazo"
              className="field h-10 w-full px-3 text-sm"
              value={createForm.days}
              onChange={(event) => setCreateForm({ ...createForm, days: Number(event.target.value) })}
            >
              {DURATIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </div>
          {actorRole === 'admin' && (
            <div>
              <label className="mb-1.5 block text-xs font-medium text-txt-secondary" htmlFor="max-certs-create">
                Limite de empresas com certificado
              </label>
              <input
                id="max-certs-create"
                type="number"
                min="0"
                max="999"
                className="field h-10 w-full px-3 text-sm"
                placeholder="Sem limite"
                value={createForm.maxCertificados}
                onChange={(event) => setCreateForm({ ...createForm, maxCertificados: event.target.value })}
              />
            </div>
          )}
          {createForm.role === 'gestor' && actorRole === 'admin' && (
            <Input
              label="Limite de Contadores"
              type="number"
              min={0}
              max={999}
              value={String(createForm.maxContadores)}
              onChange={(event) =>
                setCreateForm({ ...createForm, maxContadores: Number(event.target.value) })
              }
              containerClassName="sm:col-span-2"
            />
          )}
        </div>

        {createForm.role === 'gestor' && actorRole === 'admin' && (
          <div className="mt-6 border-t border-line pt-5">
            <h3 className="mb-2 text-sm font-semibold text-txt-primary">
              Empresas/certificados sob responsabilidade do Gestor
            </h3>
            {renderCertificatePicker(createCerts, setCreateCerts)}
            <p className="mt-2 text-xs text-txt-muted">
              O Gestor só poderá vincular aos Contadores os certificados das empresas selecionadas
              aqui.
            </p>
          </div>
        )}

        {createForm.role === 'contador' && (
          <div className="mt-6 space-y-6 border-t border-line pt-5">
            <div>
              <h3 className="mb-2 text-sm font-semibold text-txt-primary">Certificados liberados</h3>
              {renderCertificatePicker(createCerts, setCreateCerts)}
            </div>
            <div>
              <h3 className="mb-2 text-sm font-semibold text-txt-primary">Permissões</h3>
              {renderPermissionPicker(createPerms, setCreatePerms)}
            </div>
          </div>
        )}
      </Modal>

      {/* Editar perfil */}
      <Modal
        open={editing !== null}
        onOpenChange={(open) => !open && setEditing(null)}
        title={`Editar ${editing?.fullName ?? 'perfil'}`}
        size="lg"
        footer={
          <>
            <Button variant="secondary" onClick={() => setEditing(null)}>
              Cancelar
            </Button>
            <Button loading={savingEdit} loadingText="Salvando..." onClick={submitEdit}>
              Salvar
            </Button>
          </>
        }
      >
        {editing && (
          <div className="grid gap-4 sm:grid-cols-2">
            <Input
              label="Nome completo"
              containerClassName="sm:col-span-2"
              value={editForm.fullName}
              onChange={(event) => setEditForm({ ...editForm, fullName: event.target.value })}
            />
            <div>
              <label className="mb-1.5 block text-xs font-medium text-txt-secondary" htmlFor="edit-status">
                Situação da licença
              </label>
              <select
                id="edit-status"
                className="field h-10 w-full px-3 text-sm"
                value={editForm.status}
                onChange={(event) =>
                  setEditForm({ ...editForm, status: event.target.value as LicenseStatus })
                }
              >
                <option value="ativo">Ativo</option>
                <option value="bloqueado">Bloqueado</option>
                <option value="pendente">Pendente</option>
                <option value="expirado">Expirado</option>
              </select>
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-medium text-txt-secondary" htmlFor="edit-prazo">
                Prazo (a partir de agora)
              </label>
              <select
                id="edit-prazo"
                className="field h-10 w-full px-3 text-sm"
                value={editForm.days}
                onChange={(event) => setEditForm({ ...editForm, days: event.target.value })}
              >
                <option value="">Não alterar</option>
                {DURATIONS.map((option) => (
                  <option key={option.value} value={String(option.value)}>
                    {option.label}
                  </option>
                ))}
              </select>
            </div>
            {actorRole === 'admin' && (
              <div>
                <label className="mb-1.5 block text-xs font-medium text-txt-secondary" htmlFor="max-certs-edit">
                  Limite de empresas com certificado
                </label>
                <input
                  id="max-certs-edit"
                  type="number"
                  min="0"
                  max="999"
                  className="field h-10 w-full px-3 text-sm"
                  placeholder="Sem limite"
                  value={editForm.maxCertificados}
                  onChange={(event) => setEditForm({ ...editForm, maxCertificados: event.target.value })}
                />
              </div>
            )}
            {editing.role === 'gestor' && profile?.role === 'admin' && (
              <Input
                label="Limite de Contadores"
                type="number"
                min={0}
                max={999}
                value={String(editForm.maxContadores)}
                onChange={(event) =>
                  setEditForm({ ...editForm, maxContadores: Number(event.target.value) })
                }
              />
            )}
            {editing.role === 'gestor' && profile?.role === 'admin' && (
              <div className="sm:col-span-2">
                <h3 className="mb-2 text-sm font-semibold text-txt-primary">
                  Empresas/certificados sob responsabilidade do Gestor
                </h3>
                {renderCertificatePicker(editCerts, setEditCerts)}
              </div>
            )}
            {editing.role === 'contador' && (
              <div className="space-y-6 sm:col-span-2">
                <div>
                  <h3 className="mb-2 text-sm font-semibold text-txt-primary">Certificados liberados</h3>
                  {renderCertificatePicker(editCerts, setEditCerts)}
                </div>
                <div>
                  <h3 className="mb-2 text-sm font-semibold text-txt-primary">Permissões</h3>
                  {renderPermissionPicker(editPerms, setEditPerms)}
                </div>
              </div>
            )}
          </div>
        )}
      </Modal>

      {/* Código de licença */}
      <Modal
        open={codeModal !== null}
        onOpenChange={(open) => !open && setCodeModal(null)}
        title="Código de licença"
        description={`Repasse este código para ${codeModal?.name ?? 'o usuário'}. Ele não será exibido novamente.`}
        size="sm"
        footer={
          <Button variant="secondary" onClick={() => setCodeModal(null)}>
            Fechar
          </Button>
        }
      >
        <div className="rounded-sm border border-line bg-subtle p-4">
          <code className="block break-all text-center text-lg font-semibold tracking-wider text-txt-primary">
            {codeModal?.code}
          </code>
        </div>
        <Button
          className="mt-4 w-full"
          variant="secondary"
          onClick={() => {
            if (codeModal) void navigator.clipboard.writeText(codeModal.code)
            success('Código copiado.')
          }}
        >
          <Copy className="h-4 w-4" /> Copiar código
        </Button>
        <p className="mt-3 text-[11px] text-txt-muted">
          O código é de uso único. Ao gerar um novo, o anterior ainda não usado é invalidado.
        </p>
      </Modal>

      {/* Redefinir senha */}
      <Modal
        open={resetTarget !== null}
        onOpenChange={(open) => !open && setResetTarget(null)}
        title="Redefinir senha"
        description={`Defina uma nova senha para ${resetTarget?.fullName ?? 'o usuário'}.`}
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setResetTarget(null)}>
              Cancelar
            </Button>
            <Button loading={resetBusy} loadingText="Salvando..." onClick={submitReset}>
              Redefinir
            </Button>
          </>
        }
      >
        <Input
          label="Nova senha"
          type="password"
          value={newPassword}
          onChange={(event) => setNewPassword(event.target.value)}
        />
      </Modal>

            {/* Excluir */}
      <Modal
        open={deleteTarget !== null}
        onOpenChange={(open) => !open && closeDelete()}
        title="Excluir perfil"
        description={`Excluir ${deleteTarget?.fullName ?? 'o perfil'}? Esta ação não pode ser desfeita.`}
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={closeDelete}>
              Cancelar
            </Button>
            <Button variant="danger" loading={deleteBusy} loadingText="Excluindo..." onClick={submitDelete}>
              Excluir
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <div className="rounded-sm border border-danger-border bg-danger-soft p-3 text-sm text-danger-fg">
            O acesso, a licença e os vínculos deste usuário serão removidos.
          </div>
          {actorRole === 'admin' && (
            <>
              <Input
                label="Senha do administrador"
                type={showDeleteAdminPassword ? 'text' : 'password'}
                value={deleteAdminPassword}
                onChange={(event) => setDeleteAdminPassword(event.target.value)}
              />
              <button
                type="button"
                className="inline-flex items-center gap-1.5 text-xs font-medium text-primary-fg hover:underline"
                onClick={() => setShowDeleteAdminPassword((current) => !current)}
              >
                {showDeleteAdminPassword ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                {showDeleteAdminPassword ? 'Ocultar senha do administrador' : 'Mostrar senha do administrador'}
              </button>
              <label className="flex items-start gap-2 rounded-sm border border-line bg-subtle p-3 text-sm text-txt-secondary">
                <input
                  type="checkbox"
                  className="mt-0.5"
                  checked={deleteData}
                  onChange={(e) => setDeleteData(e.target.checked)}
                />
                <span>
                  <span className="font-medium text-txt-primary">Apagar também todos os dados relacionados</span>
                  <span className="mt-1 block text-xs text-txt-muted">
                    Remove empresas em que este usuário é o único membro, incluindo documentos/XMLs, certificados, etiquetas, SPED e arquivos no storage. Empresas compartilhadas com outros usuários não são apagadas.
                  </span>
                </span>
              </label>
            </>
          )}
        </div>
      </Modal>

{/* Ver senha (admin) */}
      <Modal
        open={passwordTarget !== null}
        onOpenChange={(open) => !open && closePassword()}
        title="Visualizar senha do usuário"
        description={`Confirme sua senha de administrador para ver a senha de ${passwordTarget?.fullName ?? 'o usuário'}.`}
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={closePassword}>
              {revealedPassword !== null ? 'Fechar' : 'Cancelar'}
            </Button>
            {revealedPassword === null && (
              <Button loading={passwordBusy} loadingText="Confirmando..." onClick={submitPasswordView}>
                Mostrar senha
              </Button>
            )}
          </>
        }
      >
        {revealedPassword === null ? (
          <div className="space-y-4">
            <Input
              label="Senha do administrador"
              type={showAdminPassword ? 'text' : 'password'}
              value={adminPassword}
              onChange={(event) => setAdminPassword(event.target.value)}
            />
            <button
              type="button"
              className="inline-flex items-center gap-1.5 text-xs font-medium text-primary-fg hover:underline"
              onClick={() => setShowAdminPassword((current) => !current)}
            >
              {showAdminPassword ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
              {showAdminPassword ? 'Ocultar senha do administrador' : 'Mostrar senha do administrador'}
            </button>
          </div>
        ) : (
          <div className="rounded-sm border border-line bg-subtle p-4">
            <p className="text-xs font-medium text-txt-secondary">Senha de {passwordTarget?.fullName}</p>
            <div className="mt-2 flex items-center gap-2">
              <code className="min-w-0 flex-1 truncate rounded-sm border border-line bg-surface px-3 py-2 text-sm text-txt-primary">
                {showRevealed ? revealedPassword : 'Senha oculta'}
              </code>
              <Button
                variant="ghost"
                size="icon"
                aria-label={showRevealed ? 'Ocultar senha' : 'Mostrar senha'}
                onClick={() => setShowRevealed((current) => !current)}
              >
                {showRevealed ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </Button>
            </div>
            <p className="mt-3 text-[11px] text-txt-muted">
              A senha fica registrada de forma criptografada no servidor e só é exibida a administradores.
            </p>
          </div>
        )}
      </Modal>
    </div>
  )
}
