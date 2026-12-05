import { useState } from 'react'
import { DocumentExplorer } from './DocumentExplorer'
import { Button } from '@/design-system'

const tabs = [
  { key: 'recebidas', label: 'Recebidas', types: ['nfe_recebida'] as const, href: '/nfe' },
  { key: 'emitidas', label: 'Emitidas', types: ['nfe_emitida'] as const, href: '/nfe/emitidas' },
]

export function NfeDocumentsPage() {
  const [tab, setTab] = useState<'recebidas' | 'emitidas'>('recebidas')
  const current = tabs.find(t => t.key === tab) ?? tabs[0]
  return (
    <div className="space-y-4">
      <div className="flex gap-2 border-b pb-2">
        {tabs.map(t => (
          <Button key={t.key} variant={tab === t.key ? 'primary' : 'secondary'} onClick={() => setTab(t.key as any)}>
            {t.label}
          </Button>
        ))}
      </div>
      <DocumentExplorer
        title={`NF-e ${current.label}`}
        subtitle="Consulta e organização de NF-e. Use “Consulta completa” para executar a busca/atualização na SEFAZ."
        types={[...current.types] as any}
        consultaHref={current.href}
        showManifestacao={tab === 'recebidas'}
      />
    </div>
  )
}
