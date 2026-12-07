import { CheckCircle2, Info } from 'lucide-react'
import { Button } from '@/design-system'
import type { TagJob } from '@/services/tags.service'

interface Props {
  pageCount: number
  total: number
  active: boolean
  onSelectAll: () => void
  onClear: () => void
  job?: TagJob | null
}

/** Aviso quando "Selecionar todas" vai além da página atual (processamento por filtro). */
export function BulkSelectionBanner({ pageCount, total, active, onSelectAll, onClear, job }: Props) {
  if (total <= pageCount && !active) return null
  const emProgresso = Boolean(job && (job.status === 'queued' || job.status === 'running'))
  return (
    <div role="status" className="flex flex-wrap items-center gap-2 rounded-md border border-accent bg-subtle px-3 py-2 text-sm">
      {active ? <CheckCircle2 className="h-4 w-4 text-success-fg" /> : <Info className="h-4 w-4 text-info-fg" />}
      {active ? (
        <span className="flex-1">Todas as {total} notas do filtro estão selecionadas.</span>
      ) : (
        <span className="flex-1">Selecionadas {pageCount} desta página. Selecionar todas as {total}?</span>
      )}
      {!active && <Button size="sm" onClick={onSelectAll}>Selecionar todas as {total}</Button>}
      {active && <Button size="sm" variant="ghost" onClick={onClear}>Voltar à página</Button>}
      {emProgresso && (
        <div className="w-full" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={job?.progress ?? 0}>
          <div className="mb-1 text-xs">Processando {job?.processed}/{job?.total} notas…</div>
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-hover">
            <div className="h-full bg-accent transition-all" style={{ width: `${job?.progress ?? 0}%` }} />
          </div>
        </div>
      )}
    </div>
  )
}
