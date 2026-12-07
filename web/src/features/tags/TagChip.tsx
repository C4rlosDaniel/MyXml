import * as Tooltip from '@radix-ui/react-tooltip'
import type { Tag } from '@/services/tags.service'
import { contrastText, truncateTag } from './tagUtils'

interface Props {
  tag: Pick<Tag, 'id' | 'name' | 'color'>
  onClick?: (tagId: string) => void
  pending?: boolean
  compact?: boolean
}

/** Chip colorido com contraste AA automático; clique filtra a listagem. */
export function TagChip({ tag, onClick, pending, compact }: Props) {
  const cor = tag.color || '#64748b'
  const cls = `inline-flex max-w-[150px] items-center rounded-full px-2 py-0.5 text-[11px] font-medium leading-4 focus-ring ${compact ? 'text-[10px]' : ''} ${pending ? 'animate-pulse' : ''}`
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
