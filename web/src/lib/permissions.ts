import type { Profile } from '@/types'

export interface PermissionItem {
  key: string
  label: string
}

export interface PermissionGroup {
  label: string
  items: PermissionItem[]
}

export const PERMISSION_GROUPS: PermissionGroup[] = [
  {
    label: 'Geral',
    items: [
      { key: 'dashboard', label: 'Visão geral' },
      { key: 'historico', label: 'Histórico de Ações' },
    ],
  },
  {
    label: 'Consulta',
    items: [
      { key: 'documentos_nfe', label: 'Consulta NF-e' },
      { key: 'documentos_nfce', label: 'Consulta NFC-e' },
      { key: 'documentos_nfse', label: 'Consulta NFS-e' },
      { key: 'notas', label: 'Busca global' },
    ],
  },
  {
    label: 'Download',
    items: [
      { key: 'baixar_nfce', label: 'Baixar NFC-e' },
      { key: 'baixar_nfe_recebida', label: 'Baixar NF-e recebida' },
      { key: 'baixar_nfe_emitida', label: 'Baixar NF-e emitida' },
      { key: 'baixar_nfse', label: 'Baixar NFS-e' },
    ],
  },
  {
    label: 'Operação',
    items: [
      { key: 'fechamento', label: 'Fechamento de mês' },
      { key: 'sped', label: 'SPED Fiscal' },
      { key: 'empresas', label: 'Empresas e certificados' },
      { key: 'configuracoes', label: 'Configurações' },
    ],
  },
]

export const ALL_PERMISSION_KEYS = PERMISSION_GROUPS.flatMap((group) =>
  group.items.map((item) => item.key),
)

export function canAccess(profile: Profile | null, module: string): boolean {
  if (!profile) return false
  if (profile.role === 'admin' || profile.role === 'gestor') return true
  if (profile.permissions === null || profile.permissions === undefined) return true
  return Boolean(profile.permissions[module])
}
