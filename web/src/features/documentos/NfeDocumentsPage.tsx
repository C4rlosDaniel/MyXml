import { useSearchParams } from 'react-router-dom'
import { DocumentExplorer, type DocumentTab } from './DocumentExplorer'
import type { DocumentType } from '@/services/tags.service'

const tabs: DocumentTab[] = [
  { key: 'recebidas', label: 'Recebidas', types: ['nfe_recebida'], href: '/nfe' },
  { key: 'emitidas', label: 'Emitidas', types: ['nfe_emitida'], href: '/nfe/emitidas' },
]

export function NfeDocumentsPage() {
  const [sp, setSp] = useSearchParams()
  const active = sp.get('aba') === 'emitidas' ? 'emitidas' : 'recebidas'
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
