import * as Dialog from '@radix-ui/react-dialog'
import * as DropdownMenu from '@radix-ui/react-dropdown-menu'
import { AnimatePresence, motion } from 'framer-motion'
import {
  Bell,
  Building2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Download,
  FileDown,
  FileSpreadsheet,
  FileText,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  Moon,
  RefreshCw,
  Search,
  Settings,
  Sun,
  UserCircle2,
  Users,
  type LucideIcon,
} from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { Logo } from '@/components/Logo'
import { Button } from '@/design-system'
import { canAccess } from '@/lib/permissions'
import { cn } from '@/lib/utils'
import { useAuth } from '@/features/auth/AuthProvider'
import { useDownloadGuard } from '@/features/download/DownloadGuard'
import { useCompany } from '@/features/empresas/CompanyProvider'
import { CommandPalette, type Command as PaletteCommand } from './CommandPalette'
import { getBreadcrumbs } from './breadcrumbs'

interface NavItem {
  to: string
  label: string
  icon: LucideIcon
  end?: boolean
  children?: NavItem[]
  disabled?: boolean
  badge?: string
  /** Módulo exigido para o CONTADOR com permissões granulares. */
  permission?: string
}

interface NavGroup {
  label: string
  items: NavItem[]
}

function ThemeToggle() {
  // Entrada sempre clara; o escuro é uma escolha explícita dentro da sessão.
  const [theme, setTheme] = useState<'dark' | 'light'>('light')

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    localStorage.setItem('myxml-theme', theme)
    localStorage.setItem('myxml-theme-v2', '1')
  }, [theme])

  return (
    <Button
      variant="ghost"
      size="icon"
      aria-label={theme === 'dark' ? 'Ativar tema claro' : 'Ativar tema escuro'}
      onClick={() => setTheme((current) => (current === 'dark' ? 'light' : 'dark'))}
    >
      {theme === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
    </Button>
  )
}

export function AppShell() {
  const { profile, signOut } = useAuth()
  const { companies, selectedCompany, selectedCompanyId, loading: companiesLoading, selectCompany } = useCompany()
  const { requestNavigation } = useDownloadGuard()
  const navigate = useNavigate()
  const location = useLocation()
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem('myxml-sidebar') === 'collapsed')
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [paletteOpen, setPaletteOpen] = useState(false)
  const [expandedNav, setExpandedNav] = useState<string | null>(null)
  const [notifOpen, setNotifOpen] = useState(false)
  const [notifs, setNotifs] = useState<{id:string;action_label?:string|null;created_at:string;read_at?:string|null;action_history_id:string;result?:string|null}[]>([])
  const [notifUnread, setNotifUnread] = useState(0)
  const [notifLoading, setNotifLoading] = useState(false)
  const lastG = useRef(0)

  const canSeeNotifs = profile?.role === 'admin' || profile?.role === 'gestor' || profile?.role === 'contador'

  const loadNotifs = useCallback(async () => {
    if (!profile || !canSeeNotifs) return
    setNotifLoading(true)
    try {
      const mod = await import('@/services/history.service')
      const data = await mod.historyService.listNotifications(10)
      setNotifs((data.items || []) as any)
      setNotifUnread(data.unread || 0)
    } catch {
      // silencioso: sininho não deve quebrar o shell
    } finally {
      setNotifLoading(false)
    }
  }, [profile?.id, canSeeNotifs])

  useEffect(() => { loadNotifs() }, [loadNotifs])
  useEffect(() => {
    if (!canSeeNotifs) return
    const tick = () => { if (!document.hidden) void loadNotifs() }
    const id = window.setInterval(tick, 5 * 60 * 1000) // 5 min (economia Render)
    window.addEventListener('focus', tick)
    document.addEventListener('visibilitychange', tick)
    return () => { window.clearInterval(id); window.removeEventListener('focus', tick); document.removeEventListener('visibilitychange', tick) }
  }, [loadNotifs, canSeeNotifs])

  const markAllNotifsRead = useCallback(async () => {
    try {
      const mod = await import('@/services/history.service')
      await mod.historyService.markAllNotificationsRead()
      setNotifUnread(0)
      setNotifs((prev) => prev.map((n) => ({ ...n, read_at: n.read_at || new Date().toISOString() })))
    } catch { /* ignore */ }
  }, [])

  useEffect(() => {
    localStorage.setItem('myxml-sidebar', collapsed ? 'collapsed' : 'expanded')
  }, [collapsed])

  const navGroups = useMemo<NavGroup[]>(
    () => [
      {
        label: 'Geral',
        items: [
          { to: '/', label: 'Visão geral', icon: LayoutDashboard, end: true, permission: 'dashboard' },
          { to: '/historico', label: 'Histórico de Ações', icon: History, permission: 'historico' },
        ],
      },
      {
        label: 'Fiscal',
        items: [
          {
            to: '/documentos/nfe',
            label: 'Consulta',
            icon: Search,
            children: [
              { to: '/documentos/nfe', label: 'NF-e', icon: FileText, permission: 'documentos_nfe' },
              { to: '/documentos/nfce', label: 'NFC-e', icon: FileText, permission: 'documentos_nfce' },
              { to: '/documentos/nfse', label: 'NFS-e', icon: FileText, permission: 'documentos_nfse' },
              { to: '/notas', label: 'Busca global', icon: Search, permission: 'notas' },
            ],
          },
          {
            to: '/baixar',
            label: 'Baixar notas',
            icon: Download,
            children: [
              { to: '/baixar', label: 'NFC-e', icon: FileDown, end: true, permission: 'baixar_nfce' },
              {
                to: '/nfe',
                label: 'NF-e recebida',
                icon: FileDown,
                end: true,
                permission: 'baixar_nfe_recebida',
              },
              {
                to: '/nfe/emitidas',
                label: 'NF-e emitida',
                icon: FileDown,
                permission: 'baixar_nfe_emitida',
              },
              { to: '/nfse', label: 'NFS-e', icon: FileDown, permission: 'baixar_nfse' },
            ],
          },
        ],
      },
      {
        label: 'Acerto de contas',
        items: [
          {
            to: '/acerto-de-contas/fechamento-de-mes',
            label: 'Fechamento de mês',
            icon: FileText,
            permission: 'fechamento',
          },
          { to: '/sped', label: 'SPED Fiscal', icon: FileSpreadsheet, permission: 'sped' },
        ],
      },
      {
        label: 'Cadastros',
        items: [
          { to: '/empresas', label: 'Empresas', icon: Building2, permission: 'empresas' },
          ...(profile?.role === 'admin' || profile?.role === 'gestor'
            ? [{ to: '/perfis', label: 'Perfis', icon: Users }]
            : []),
          ...(profile?.role === 'admin'
            ? [{ to: '/termos-licencas', label: 'Termos e Licenças', icon: FileText }]
            : []),
        ],
      },
      {
        label: 'Configurações',
        items: [
          {
            to: '/configuracoes',
            label: 'Geral',
            icon: Settings,
            permission: 'configuracoes',
            end: true,
          },
          {
            to: '/configuracoes/busca-automatica',
            label: 'Busca automática',
            icon: RefreshCw,
            permission: 'configuracoes',
          },
        ],
      },
    ],
    [profile?.role],
  )

  const visibleNavGroups = useMemo<NavGroup[]>(() => {
    return navGroups
      .map((group) => {
        const items = group.items
          .map((item) => {
            const children = item.children?.filter(
              (child) => !child.permission || canAccess(profile, child.permission),
            )
            if (item.children) {
              if (!children || children.length === 0) return null
              return { ...item, children }
            }
            if (item.permission && !canAccess(profile, item.permission)) return null
            return item
          })
          .filter((item): item is NavItem => item !== null)
        return { ...group, items }
      })
      .filter((group) => group.items.length > 0)
  }, [navGroups, profile])

  const commands = useMemo<PaletteCommand[]>(() => {
    const navCommands = visibleNavGroups.flatMap((group) =>
      group.items.flatMap((item) => [
        {
          id: item.children ? `${item.to}-grupo` : item.to,
          label: item.label,
          group: group.label,
          icon: item.icon,
          run: () => requestNavigation(() => navigate(item.to)),
        },
        ...(item.children ?? []).map((filho) => ({
          id: filho.to,
          label: filho.label,
          group: group.label,
          icon: filho.icon,
          run: () => requestNavigation(() => navigate(filho.to)),
        })),
      ]),
    )
    return [
      ...navCommands,
      {
        id: 'download',
        label: 'Baixar notas agora',
        group: 'Ações',
        icon: Download,
        run: () => requestNavigation(() => navigate('/baixar')),
      },
    ]
  }, [visibleNavGroups, navigate, requestNavigation])

  const handleSignOut = useCallback(() => {
    requestNavigation(async () => {
      await signOut()
      navigate('/', { replace: true })
    })
  }, [signOut, navigate, requestNavigation])

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null
      const isTyping =
        target?.tagName === 'INPUT' ||
        target?.tagName === 'TEXTAREA' ||
        target?.tagName === 'SELECT' ||
        target?.isContentEditable

      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setPaletteOpen(true)
        return
      }
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'n') {
        event.preventDefault()
        requestNavigation(() => navigate('/baixar'))
        return
      }
      if (event.key === '/' && !isTyping) {
        event.preventDefault()
        setPaletteOpen(true)
        return
      }
      if (!isTyping && event.key.toLowerCase() === 'g') {
        lastG.current = Date.now()
        return
      }
      if (!isTyping && event.key.toLowerCase() === 'd' && Date.now() - lastG.current < 900) {
        requestNavigation(() => navigate('/'))
      }
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [navigate, requestNavigation])

  const sidebarWidth = collapsed ? 'md:pl-16' : 'md:pl-60'
  const breadcrumbs = getBreadcrumbs(location.pathname, location.search)

  const renderNav = (compact: boolean) => (
    <nav aria-label="Navegação principal" className="space-y-5">
      {navGroups.map((group) => (
        <div key={group.label}>
          {!compact && (
            <p className="mb-2 px-3 text-[11px] font-semibold uppercase tracking-wider text-txt-muted">
              {group.label}
            </p>
          )}
          <div className="space-y-0.5">
            {group.items.map((item) =>
              item.children && !compact ? (
                <div key={`grupo-${item.to}`}>
                  <button
                    type="button"
                    aria-expanded={expandedNav === item.to}
                    onClick={() =>
                      setExpandedNav((current) => (current === item.to ? null : item.to))
                    }
                    className="flex w-full items-center gap-3 rounded-sm border-l-2 border-transparent px-3 py-2 text-sm font-medium text-txt-secondary transition-colors hover:bg-hover hover:text-txt-primary focus-ring"
                  >
                    <item.icon className="h-[18px] w-[18px] shrink-0" />
                    <span className="flex-1 truncate text-left">{item.label}</span>
                    {expandedNav === item.to ? (
                      <ChevronDown className="h-4 w-4 shrink-0" />
                    ) : (
                      <ChevronRight className="h-4 w-4 shrink-0" />
                    )}
                  </button>
                  {expandedNav === item.to && (
                    <div className="ml-6 mt-0.5 space-y-0.5 border-l border-line pl-2">
                      {item.children.map((filho) => (
                        <NavLink
                          key={filho.to}
                          to={filho.to}
                          end={filho.end}
                          onClick={(event) => {
                            event.preventDefault()
                            requestNavigation(() => {
                              setDrawerOpen(false)
                              navigate(filho.to)
                            })
                          }}
                          className={({ isActive }) =>
                            cn(
                              'flex items-center gap-2 rounded-sm px-2 py-1.5 text-xs font-medium transition-colors focus-ring',
                              isActive
                                ? 'bg-accent-soft text-txt-primary'
                                : 'text-txt-muted hover:bg-hover hover:text-txt-primary',
                            )
                          }
                        >
                          <filho.icon
                            className="h-[18px] w-[18px] shrink-0"
                            strokeWidth={2}
                            aria-hidden="true"
                          />
                          <span className="truncate">{filho.label}</span>
                        </NavLink>
                      ))}
                    </div>
                  )}
                </div>
              ) : (
                item.disabled ? (
                  <span
                    key={item.to}
                    title={compact ? `${item.label} — ${item.badge ?? 'Em breve'}` : (item.badge ?? 'Em breve')}
                    className={cn(
                      'flex items-center gap-3 rounded-sm py-2 text-sm font-medium text-txt-muted opacity-60 cursor-not-allowed',
                      compact ? 'justify-center px-2' : 'px-3',
                      'border-l-2 border-transparent',
                    )}
                  >
                    <item.icon className="h-[18px] w-[18px] shrink-0" />
                    {!compact && (
                      <>
                        <span className="truncate">{item.label}</span>
                        {item.badge && <span className="ml-auto rounded-full bg-bg-muted px-2 py-0.5 text-[10px] font-semibold text-txt-muted">{item.badge}</span>}
                      </>
                    )}
                  </span>
                ) : (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  title={compact ? item.label : undefined}
                  onClick={(event) => {
                    event.preventDefault()
                    requestNavigation(() => {
                      setDrawerOpen(false)
                      navigate(item.to)
                    })
                  }}
                  className={({ isActive }) =>
                    cn(
                      'flex items-center gap-3 rounded-sm py-2 text-sm font-medium transition-colors focus-ring',
                      compact ? 'justify-center px-2' : 'px-3',
                      isActive
                        ? 'border-l-2 border-accent bg-accent-soft text-primary-fg'
                        : 'border-l-2 border-transparent text-txt-secondary hover:bg-hover hover:text-txt-primary',
                    )
                  }
                >
                  <item.icon className="h-[18px] w-[18px] shrink-0" />
                  {!compact && <span className="truncate">{item.label}</span>}
                </NavLink>
                )
              ),
            )}
          </div>
        </div>
      ))}
    </nav>
  )

  return (
    <div className="min-h-screen bg-app">
      <a
        href="#conteudo"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[100] focus:rounded-sm focus:bg-surface focus:px-4 focus:py-2 focus:text-sm focus:font-semibold focus:text-txt-primary focus:shadow-md"
      >
        Pular para o conteúdo
      </a>

      {/* Sidebar desktop */}
      <aside
        className={cn(
          'fixed inset-y-0 left-0 z-30 hidden flex-col border-r border-line bg-surface transition-[width] duration-150 md:flex',
          collapsed ? 'w-16' : 'w-60',
        )}
      >
        <div className={cn('flex h-14 items-center border-b border-line', collapsed ? 'justify-center px-2' : 'justify-between px-4')}>
          {collapsed ? (
            <Logo className="h-8" />
          ) : (
            <Logo className="h-10" />
          )}
          <button
            type="button"
            onClick={() => setCollapsed((value) => !value)}
            aria-label={collapsed ? 'Expandir menu' : 'Recolher menu'}
            className={cn('focus-ring rounded-sm p-1 text-txt-muted hover:bg-hover', collapsed && 'absolute -right-3 top-4 rounded-full border border-line bg-surface shadow-xs')}
          >
            {collapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
          </button>
        </div>

        <div className="flex-1 overflow-y-auto px-3 py-5">{renderNav(collapsed)}</div>
      </aside>

      <div className={cn('transition-[padding] duration-150', sidebarWidth)}>
        {/* Topbar */}
        <header className="sticky top-0 z-20 flex h-14 items-center justify-between gap-3 border-b border-line bg-surface px-4 md:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              className="focus-ring rounded-sm p-1.5 text-txt-secondary hover:bg-hover md:hidden"
              aria-label="Abrir menu"
              onClick={() => setDrawerOpen(true)}
            >
              <Menu className="h-5 w-5" />
            </button>

            <nav aria-label="Breadcrumb" className="hidden min-w-0 items-center gap-1.5 text-sm sm:flex">
              {breadcrumbs.map((crumb, index) => (
                <span key={crumb} className="flex min-w-0 items-center gap-1.5">
                  {index > 0 && <ChevronRight className="h-3.5 w-3.5 text-txt-muted" />}
                  <span className={cn('truncate', index === breadcrumbs.length - 1 ? 'font-medium text-txt-primary' : 'text-txt-muted')}>
                    {crumb}
                  </span>
                </span>
              ))}
            </nav>
          </div>

          <div className="flex items-center gap-1.5">
            <DropdownMenu.Root>
              <DropdownMenu.Trigger asChild>
                <Button variant="ghost" size="sm" className="hidden gap-2 lg:inline-flex">
                  <Building2 className="h-4 w-4" />
                  <span className="max-w-[140px] truncate">
                    {selectedCompany?.nomeExibicao ?? selectedCompany?.razaoSocial ?? (companiesLoading ? 'Carregando empresas...' : 'Selecionar empresa')}
                  </span>
                  <ChevronDown className="h-3 w-3" />
                </Button>
              </DropdownMenu.Trigger>
              <DropdownMenu.Portal>
                <DropdownMenu.Content align="end" sideOffset={6} className="surface-raised z-50 w-72 p-1 shadow-md">
                  <DropdownMenu.Label className="px-3 py-2 text-[11px] font-semibold uppercase tracking-wider text-txt-muted">
                    Empresa selecionada
                  </DropdownMenu.Label>
                  {companies.map((company) => (
                    <DropdownMenu.Item
                      key={company.id}
                      className="flex cursor-pointer items-center justify-between gap-2 rounded-sm px-3 py-2 text-sm outline-none data-[highlighted]:bg-hover"
                      onSelect={() => requestNavigation(() => {
                        selectCompany(company.id)
                        navigate('/')
                      })}
                    >
                      <span className="min-w-0">
                        <span className="block truncate font-medium text-txt-primary">
                          {company.nomeExibicao || company.razaoSocial}
                        </span>
                        <span className="block truncate text-xs text-txt-muted">{company.razaoSocial}</span>
                      </span>
                      {selectedCompanyId === company.id && (
                        <span className="h-2 w-2 shrink-0 rounded-full bg-accent" aria-hidden="true" />
                      )}
                    </DropdownMenu.Item>
                  ))}
                  {companiesLoading && companies.length === 0 && (
                    <DropdownMenu.Item disabled className="px-3 py-2 text-xs text-txt-muted">
                      Carregando empresas...
                    </DropdownMenu.Item>
                  )}
                  {!companiesLoading && companies.length === 0 && (
                    <DropdownMenu.Item disabled className="px-3 py-2 text-xs text-txt-muted">
                      Nenhuma empresa com certificado disponível para seu perfil
                    </DropdownMenu.Item>
                  )}
                  <DropdownMenu.Separator className="my-1 h-px bg-line" />
                  <DropdownMenu.Item
                    className="cursor-pointer rounded-sm px-3 py-2 text-sm text-primary-fg outline-none data-[highlighted]:bg-accent-soft"
                    onSelect={() => requestNavigation(() => navigate('/empresas'))}
                  >
                    + Gerenciar empresas / certificados
                  </DropdownMenu.Item>
                </DropdownMenu.Content>
              </DropdownMenu.Portal>
            </DropdownMenu.Root>

            {canSeeNotifs && (
            <DropdownMenu.Root open={notifOpen} onOpenChange={(o) => { setNotifOpen(o); if (o) { loadNotifs(); } }}>
              <DropdownMenu.Trigger asChild>
                <button
                  aria-label="Notificações do sistema"
                  className="focus-ring relative flex h-9 w-9 items-center justify-center rounded-sm border border-line bg-surface text-txt-secondary hover:bg-hover"
                  title="Notificações"
                >
                  <Bell className="h-4 w-4" />
                  {notifUnread > 0 && (
                    <span className="absolute -right-1 -top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-accent px-1 text-[10px] font-semibold text-accent-on">
                      {notifUnread > 9 ? '9+' : notifUnread}
                    </span>
                  )}
                </button>
              </DropdownMenu.Trigger>
              <DropdownMenu.Portal>
                <DropdownMenu.Content align="end" sideOffset={6} className="surface-raised z-50 w-[340px] p-2 shadow-md">
                  <div className="flex items-center justify-between px-2 py-1.5">
                    <p className="text-sm font-semibold text-txt-primary">Notificações</p>
                    <div className="flex items-center gap-2">
                      {notifUnread > 0 && <button type="button" className="text-xs text-txt-secondary hover:underline" onClick={() => { void markAllNotifsRead() }}>Marcar lidas</button>}
                      <button type="button" className="text-xs text-primary-fg hover:underline" onClick={() => { setNotifOpen(false); requestNavigation(() => navigate('/historico')); }}>Ver histórico</button>
                    </div>
                  </div>
                  <DropdownMenu.Separator className="my-1 h-px bg-line" />
                  {notifLoading && <p className="px-3 py-3 text-sm text-txt-secondary">Carregando...</p>}
                  {!notifLoading && notifs.length === 0 && (
                    <p className="px-3 py-3 text-sm text-txt-secondary">Nenhuma atividade automática recente.</p>
                  )}
                  {!notifLoading && notifs.map((n) => (
                    <DropdownMenu.Item
                      key={n.id}
                      className="cursor-pointer rounded-sm px-3 py-2 outline-none data-[highlighted]:bg-hover"
                      onSelect={() => {
                        void import('@/services/history.service').then(m => m.historyService.markNotificationRead(n.id).catch(() => {}))
                        setNotifs((prev) => prev.map(x => x.id === n.id ? { ...x, read_at: x.read_at || new Date().toISOString() } : x))
                        setNotifUnread((prev) => Math.max(0, prev - (n.read_at ? 0 : 1)))
                        requestNavigation(() => navigate(`/historico?id=${n.action_history_id}`))
                      }}
                    >
                      <p className={`text-sm line-clamp-2 ${n.read_at ? 'text-txt-secondary' : 'text-txt-primary font-medium'}`}>{n.action_label || 'Atividade do sistema'}</p>
                      <p className="mt-0.5 text-[11px] text-txt-muted">{new Date(n.created_at).toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo' })}</p>
                    </DropdownMenu.Item>
                  ))}
                </DropdownMenu.Content>
              </DropdownMenu.Portal>
            </DropdownMenu.Root>
            )}

            <ThemeToggle />

            <DropdownMenu.Root>
              <DropdownMenu.Trigger asChild>
                <button
                  aria-label="Menu do usuário"
                  className="focus-ring flex h-9 w-9 items-center justify-center rounded-full border border-line bg-subtle text-txt-secondary hover:bg-hover"
                >
                  <UserCircle2 className="h-5 w-5" />
                </button>
              </DropdownMenu.Trigger>
              <DropdownMenu.Portal>
                <DropdownMenu.Content align="end" sideOffset={6} className="surface-raised z-50 w-60 p-2 shadow-md">
                  <div className="px-3 py-2">
                    <p className="truncate text-sm font-medium text-txt-primary">{profile?.fullName}</p>
                    <p className="truncate text-xs text-txt-muted">{profile?.email}</p>
                    <p className="mt-1 text-[11px] font-semibold uppercase tracking-wide text-primary-fg">
                      {profile?.role === 'admin'
                        ? 'Administrador'
                        : profile?.role === 'gestor'
                          ? 'Gestor'
                          : 'Contador'}
                    </p>
                  </div>
                  <DropdownMenu.Separator className="my-1 h-px bg-line" />
                  <DropdownMenu.Item
                    className="flex cursor-pointer items-center gap-2 rounded-sm px-3 py-2 text-sm text-danger-fg outline-none data-[highlighted]:bg-danger-soft"
                    onSelect={handleSignOut}
                  >
                    <LogOut className="h-4 w-4" /> Sair
                  </DropdownMenu.Item>
                </DropdownMenu.Content>
              </DropdownMenu.Portal>
            </DropdownMenu.Root>
          </div>
        </header>

        <main id="conteudo" className="mx-auto w-full max-w-[1160px] px-4 pb-24 pt-6 md:px-8 md:pb-10">
          <AnimatePresence mode="wait">
            <motion.div
              key={location.pathname}
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -4 }}
              transition={{ duration: 0.18, ease: 'easeOut' }}
            >
              <Outlet />
            </motion.div>
          </AnimatePresence>
        </main>
      </div>

      {/* Drawer mobile */}
      <Dialog.Root open={drawerOpen} onOpenChange={setDrawerOpen}>
        <Dialog.Portal>
          <Dialog.Overlay className="animate-fade fixed inset-0 z-40 bg-slate-900/50" />
          <Dialog.Content className="animate-slide-up fixed inset-y-0 left-0 z-50 w-72 border-r border-line bg-surface p-4 focus:outline-none">
            <Dialog.Title className="sr-only">Menu</Dialog.Title>
            <div className="mb-6 flex items-center justify-between">
              <Logo className="h-10" />
              <Dialog.Close className="focus-ring rounded-sm p-1 text-txt-muted" aria-label="Fechar menu">
                <span aria-hidden="true">✕</span>
              </Dialog.Close>
            </div>
            {renderNav(false)}
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>

      {/* Bottom bar mobile */}
      <nav aria-label="Navegação mobile" className="fixed inset-x-3 bottom-3 z-30 flex items-center justify-around rounded-md border border-line bg-surface px-2 py-2 shadow-md md:hidden">
        {visibleNavGroups.flatMap((group) => group.items).slice(0, 4).map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            onClick={(event) => {
              event.preventDefault()
              requestNavigation(() => navigate(item.to))
            }}
            className={({ isActive }) =>
              cn('flex min-w-0 flex-1 flex-col items-center gap-1 rounded-sm py-1 text-[11px] font-medium', isActive ? 'text-primary-fg' : 'text-txt-muted')
            }
          >
            <item.icon className="h-5 w-5" />
            <span className="truncate">{item.label}</span>
          </NavLink>
        ))}
        <button type="button" onClick={() => setDrawerOpen(true)} className="flex min-w-0 flex-1 flex-col items-center gap-1 py-1 text-[11px] font-medium text-txt-muted">
          <Menu className="h-5 w-5" />
          Mais
        </button>
      </nav>

      <CommandPalette open={paletteOpen} onOpenChange={setPaletteOpen} commands={commands} />
    </div>
  )
}
