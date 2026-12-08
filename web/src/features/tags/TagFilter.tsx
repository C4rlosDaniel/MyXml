import type { Tag } from '@/services/tags.service'

export interface TagFilterValue {
  tagIds: string[]
  tagMode: 'and' | 'or'
  untagged: boolean
}

interface Props {
  tags: Tag[]
  value: TagFilterValue
  onChange: (valor: TagFilterValue) => void
}

/** Filtro "Etiquetadas com" (multiseleção E/OU) + "Sem etiqueta". */
export function TagFilter({ tags, value, onChange }: Props) {
  function alternar(id: string) {
    onChange({
      ...value,
      tagIds: value.tagIds.includes(id) ? value.tagIds.filter((t) => t !== id) : [...value.tagIds, id],
    })
  }

  return (
    <fieldset className="col-span-2">
      <legend className="mb-1 text-xs text-[var(--ink-muted)]">Etiquetadas com</legend>
      <div className="rounded border p-2">
        <div className="mb-2 flex items-center gap-2 text-xs">
          <label htmlFor="tag-mode">Combinação:</label>
          <select id="tag-mode" aria-label="Combinação das etiquetas" className="field h-8 rounded-sm px-2 text-xs"
            value={value.tagMode} onChange={(e) => onChange({ ...value, tagMode: e.target.value as 'and' | 'or' })}>
            <option value="or">OU (qualquer uma)</option>
            <option value="and">E (todas)</option>
          </select>
        </div>
        <div className="max-h-40 space-y-1 overflow-auto">
          {tags.length === 0 && <p className="text-xs text-[var(--ink-muted)]">Nenhuma etiqueta criada.</p>}
          {tags.map((tag) => (
            <label key={tag.id} className="flex cursor-pointer items-center gap-2 text-sm">
              <input type="checkbox" checked={value.tagIds.includes(tag.id)} onChange={() => alternar(tag.id)} />
              <span className="inline-block h-2 w-2 rounded-full" style={{ background: tag.color || '#64748b' }} aria-hidden="true" />
              <span className="truncate">{tag.name}</span>
            </label>
          ))}
        </div>
        <div className="mt-2 border-t pt-2">
          <label className="flex cursor-pointer items-center gap-2 text-sm">
            <input type="checkbox" checked={value.untagged}
              onChange={(e) => onChange({ ...value, untagged: e.target.checked })} />
            Sem etiqueta
          </label>
          <p className="ml-6 text-[10px] text-[var(--ink-muted)]">Notas que ainda precisam ser processadas.</p>
        </div>
      </div>
    </fieldset>
  )
}
