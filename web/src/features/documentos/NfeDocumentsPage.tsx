import { useSearchParams } from 'react-router-dom'
import { DocumentExplorer, type DocumentTab } from './DocumentExplorer'
import type { DocumentType } from '@/services/tags.service'

const tabs: DocumentTab[] = [
  { key: 'recebidas', label: 'Recebidas', types: ['nfe_recebida'], aba: 'recebida', href: '/nfe' },
  { key: 'emitidas', label: 'Emitidas', types: ['nfe_emitida'], aba: 'emitida', href: '/nfe/emitidas' },
  { key: 'transporte', label: 'Transporte', types: ['nfe_recebida'], aba: 'transporte', href: '/documentos/nfe?aba=transporte' },
  { key: 'citadas', label: 'Citadas', types: ['nfe_recebida'], aba: 'citada', href: '/documentos/nfe?aba=citadas' },
]

const ABAS_VALIDAS = ['recebidas', 'emitidas', 'transporte', 'citadas'] as const

export function NfeDocumentsPage() {
  const [sp, setSp] = useSearchParams()
  const abaParam = sp.get('aba') ?? 'recebidas'
  const active = (ABAS_VALIDAS as readonly string[]).includes(abaParam) ? (abaParam as string) : 'recebidas'
  const current = tabs.find((t) => t.key === active) ?? tabs[0]

  return (
    <DocumentExplorer
      title="NF-e (Nota Fiscal Eletrônica)"
      types={current.types as DocumentType[]}
      tabs={tabs}
      activeTab={active}
      onTabChange={(key) =>
        setSp((prev) => {
          const next = new URLSearchParams(prev)
          next.set('aba', key)
          return next
        })
      }
      consultaHref={current.href}
    />
  )
}
