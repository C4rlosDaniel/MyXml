import * as Tooltip from '@radix-ui/react-tooltip'
import { X } from 'lucide-react'
import type { Tag } from '@/services/tags.service'
import { contrastText, truncateTag } from './tagUtils'

interface Props {
  tag: Pick<Tag, 'id' | 'name' | 'color'>
  onClick?: (tagId: string) => void
  onRemove?: (tagId: string) => void
  removeLabel?: string
  pending?: boolean
  compact?: boolean
}

/** Chip colorido com contraste AA automático; clique filtra a listagem. */
export function TagChip({ tag, onClick, onRemove, removeLabel, pending, compact }: Props) {
  const cor = tag.color || '#64748b'
  const cls = `inline-flex max-w-[170px] items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium leading-4 focus-ring ${compact ? 'text-[10px]' : ''} ${pending ? 'animate-pulse' : ''}`
  if (onRemove) {
    return (
      <span className={cls} style={{ background: cor, color: contrastText(cor) }}>
        <button
          type="button"
          title={tag.name}
          aria-label={onClick ? `Filtrar por etiqueta ${tag.name}` : `Etiqueta ${tag.name}`}
          onClick={() => onClick?.(tag.id)}
          disabled={!onClick}
          className="min-w-0 focus-ring rounded-full"
        >
          <span className="truncate">{truncateTag(tag.name)}</span>
        </button>
        <button
          type="button"
          aria-label={removeLabel ?? `Remover etiqueta ${tag.name}`}
          title={removeLabel ?? `Remover etiqueta ${tag.name}`}
          onClick={(event) => {
            event.stopPropagation()
            onRemove(tag.id)
          }}
          className="focus-ring shrink-0 rounded-full p-0.5 hover:bg-black/15"
        >
          <X className="h-3 w-3" aria-hidden="true" />
        </button>
      </span>
    )
  }
  const chip = (
    <button
      type="button"
      title={tag.name}
      aria-label={onClick ? `Filtrar por etiqueta ${tag.name}` : `Etiqueta ${tag.name}`}
      onClick={() => onClick?.(tag.id)}
      disabled={!onClick}
      className={cls}
      style={{ background: cor, color: contrastText(cor) }}
    >
      <span className="truncate">{truncateTag(tag.name)}</span>
    </button>
  )
  if (tag.name.length <= 16) return chip
  return (
    <Tooltip.Provider delayDuration={250}>
      <Tooltip.Root>
        <Tooltip.Trigger asChild>{chip}</Tooltip.Trigger>
        <Tooltip.Portal>
          <Tooltip.Content sideOffset={4} className="surface-raised z-[70] max-w-[260px] rounded-sm px-2 py-1 text-xs shadow">
            {tag.name}
          </Tooltip.Content>
        </Tooltip.Portal>
      </Tooltip.Root>
    </Tooltip.Provider>
  )
}
