import { Check, Minus } from 'lucide-react'
import { forwardRef } from 'react'
import type { Tag } from '@/services/tags.service'
import type { TriState } from './tagUtils'

interface Props {
  tag: Tag
  state: TriState
  count: number
  total: number
  active: boolean
  onToggle: () => void
  onFocus: () => void
}

const rotulo: Record<TriState, string> = {
  checked: 'marcada em todas',
  mixed: 'marcada em algumas',
  unchecked: 'não marcada',
}

/** Linha com checkbox de três estados (aria-checked="mixed" quando parcial). */
export const TagCheckboxItem = forwardRef<HTMLDivElement, Props>(function TagCheckboxItem(
  { tag, state, count, total, active, onToggle, onFocus },
  ref,
) {
  return (
    <div
      ref={ref}
      role="checkbox"
      aria-checked={state === 'mixed' ? 'mixed' : state === 'checked'}
      aria-label={`${tag.name}, ${rotulo[state]}`}
      tabIndex={active ? 0 : -1}
      data-tag-row=""
      onClick={onToggle}
      onFocus={onFocus}
      className="flex cursor-pointer items-center gap-2 rounded-sm px-2 py-2 text-sm outline-none transition-colors hover:bg-hover focus-visible:ring-2 focus-visible:ring-accent data-[disabled]:opacity-50"
    >
      <span
        aria-hidden="true"
        className={`flex h-4 w-4 shrink-0 items-center justify-center rounded-sm border ${state === 'unchecked' ? 'border-line' : 'border-accent bg-accent text-white'}`}
      >
        {state === 'checked' && <Check className="h-3 w-3" />}
        {state === 'mixed' && <Minus className="h-3 w-3" />}
      </span>
      <span className="inline-block h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: tag.color || '#64748b' }} aria-hidden="true" />
      <span className="min-w-0 flex-1 truncate">{tag.name}</span>
      <span className="shrink-0 text-xs text-[var(--ink-muted)]" aria-label={`${count} de ${total} notas`}>{count} de {total}</span>
    </div>
  )
})
