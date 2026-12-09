import { Clock3, FileSpreadsheet } from 'lucide-react'
import { Card } from '@/design-system'

export function SpedPage() {
  return (
    <div>
      <header className="mb-6 flex items-center gap-3">
        <span className="flex h-9 w-9 items-center justify-center rounded-sm bg-accent-soft text-primary-fg">
          <FileSpreadsheet className="h-4 w-4" />
        </span>
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-txt-primary">SPED Fiscal</h1>
          <p className="mt-1 text-sm text-txt-secondary">
            Módulo em preparação para futuras atualizações.
          </p>
        </div>
      </header>

      <Card className="p-8">
        <div className="mx-auto flex max-w-lg flex-col items-center text-center">
          <span className="mb-4 flex h-12 w-12 items-center justify-center rounded-full bg-accent-soft text-primary-fg">
            <Clock3 className="h-6 w-6" />
          </span>
          <p className="text-base font-semibold text-txt-primary">Em breve</p>
          <p className="mt-2 text-sm text-txt-secondary">
            O SPED Fiscal está temporariamente indisponível nesta versão. Em breve teremos futuras atualizações.
          </p>
        </div>
      </Card>
    </div>
  )
}
