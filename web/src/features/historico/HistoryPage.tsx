import { History } from 'lucide-react'
import { Card } from '@/design-system'

export function HistoryPage() {
  return (
    <div>
      <header className="mb-6 flex items-center gap-3">
        <span className="flex h-9 w-9 items-center justify-center rounded-sm bg-accent-soft text-primary-fg">
          <History className="h-4 w-4" />
        </span>
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-txt-primary">Histórico de Ações</h1>
          <p className="mt-1 text-sm text-txt-secondary">
            Acompanhe as ações e execuções do sistema.
          </p>
        </div>
      </header>

      <Card className="p-8">
        <div className="mx-auto max-w-lg text-center">
          <p className="text-sm font-medium text-txt-primary">Nenhum registro para exibir no momento.</p>
          <p className="mt-2 text-sm text-txt-secondary">
            O histórico de ações será reestruturado em futuras atualizações.
          </p>
        </div>
      </Card>
    </div>
  )
}
