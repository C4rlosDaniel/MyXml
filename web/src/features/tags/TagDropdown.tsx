import * as DropdownMenu from '@radix-ui/react-dropdown-menu'
import { ChevronDown, Loader2, Plus, Settings2 } from 'lucide-react'
import { useEffect, useMemo, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from 'react'
import { Button } from '@/design-system'
import type { Tag, TagJob } from '@/services/tags.service'
import { Skeleton } from '@/design-system/Skeleton'
import { TagCheckboxItem } from './TagCheckboxItem'
import { diffEffect, nextToggleState, resumoDiff, tagStateFromCount, type TriState } from './tagUtils'

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
  tags: Tag[]
  loading: boolean
  docs: Array<{ tags: Tag[] }>
  selectionCount: number
  tagCounts?: Record<string, number>
  canManage: boolean
  applying: boolean
  error?: string | null
  job?: TagJob | null
  onApply: (changes: Array<{ tagId: string; action: 'add' | 'remove' }>) => Promise<void>
  onManage: () => void
  onCreate: (term?: string) => void
  onClearSelection?: () => void
}

/** Painel de etiquetas: seleção explícita, estados tri-state e aplicação pendente. */
export function TagDropdown({
  open, onOpenChange, tags, loading, docs, selectionCount, tagCounts, canManage,
  applying, error, job, onApply, onManage, onCreate, onClearSelection,
}: Props) {
  const [search, setSearch] = useState('')
  const [pending, setPending] = useState<Record<string, TriState>>({})
  const [activeIndex, setActiveIndex] = useState(-1)
  const rows = useRef<Array<HTMLDivElement | null>>([])
  const busca = useRef<HTMLInputElement | null>(null)

  const contagens = useMemo(
    () =>
      tagCounts ??
      Object.fromEntries(
        tags.map((tag) => [
          tag.id,
          docs.filter((doc) => doc.tags.some((item) => item.id === tag.id)).length,
        ]),
      ),
    [tags, docs, tagCounts],
  )
  const base = useMemo(
    () => Object.fromEntries(tags.map((t) => [t.id, tagStateFromCount(contagens[t.id] ?? 0, selectionCount)])),
    [tags, contagens, selectionCount],
  )
  const estado = (id: string): TriState => pending[id] ?? base[id] ?? 'unchecked'
  const diff = useMemo(() => diffEffect(tags, contagens, pending, selectionCount), [tags, contagens, pending, selectionCount])
  const filtradas = useMemo(() => {
    const termo = search.trim().toLocaleLowerCase()
    return termo ? tags.filter((t) => t.name.toLocaleLowerCase().includes(termo)) : tags
  }, [tags, search])

  useEffect(() => {
    if (!open) return
    setPending({})
    setSearch('')
    setActiveIndex(-1)
    const id = window.setTimeout(() => busca.current?.focus(), 30)
    return () => window.clearTimeout(id)
  }, [open])

  function alternar(tagId: string) {
    setPending((anterior) => ({ ...anterior, [tagId]: nextToggleState(estado(tagId)) }))
  }

  function aoTeclado(event: ReactKeyboardEvent<HTMLDivElement>) {
    if (filtradas.length === 0) return
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault()
      const delta = event.key === 'ArrowDown' ? 1 : -1
      const proximo = activeIndex < 0 ? (delta > 0 ? 0 : filtradas.length - 1)
        : Math.min(filtradas.length - 1, Math.max(0, activeIndex + delta))
      setActiveIndex(proximo)
      rows.current[proximo]?.focus()
    } else if (event.key === 'Home' || event.key === 'End') {
      event.preventDefault()
      const proximo = event.key === 'Home' ? 0 : filtradas.length - 1
      setActiveIndex(proximo)
      rows.current[proximo]?.focus()
    } else if ((event.key === 'Enter' || event.key === ' ') && activeIndex >= 0) {
      event.preventDefault()
      alternar(filtradas[activeIndex].id)
    }
  }

  async function aplicar() {
    if (!diff.hasChanges || applying) return
    try {
      await onApply(diff.changes.map(({ tagId, action }) => ({ tagId, action })))
      setPending({})
    } catch {
      // Erro/toast tratado pelo componente pai; painel permanece aberto.
    }
  }

  const rotuloAplicar = resumoDiff(tags, contagens, pending, selectionCount)
  const emProgresso = Boolean(job && (job.status === 'queued' || job.status === 'running'))

  return (
    <DropdownMenu.Root open={open} onOpenChange={onOpenChange}>
      <DropdownMenu.Trigger asChild>
        <Button
          variant="secondary"
          disabled={selectionCount === 0 || applying}
          title={selectionCount === 0 ? 'Selecione ao menos uma nota' : 'Etiquetas'}
          aria-label="Etiquetas"
        >
          {applying ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : null}
          Etiquetas <ChevronDown className="ml-1 h-4 w-4" />
        </Button>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="start"
          sideOffset={6}
          onKeyDown={aoTeclado}
          className="surface-raised z-40 flex max-h-[min(70vh,520px)] w-[min(92vw,340px)] flex-col overflow-hidden rounded-lg border p-0 shadow-xl max-md:!fixed max-md:!bottom-0 max-md:!left-0 max-md:!right-0 max-md:!top-auto max-md:!mt-0 max-md:!w-full max-md:rounded-b-none"
        >
          <div className="border-b px-3 py-2">
            <div className="flex items-center justify-between gap-2">
              <DropdownMenu.Label className="text-sm font-semibold">
                {selectionCount} {selectionCount === 1 ? 'nota selecionada' : 'notas selecionadas'}
              </DropdownMenu.Label>
              {onClearSelection && (
                <button type="button" onClick={onClearSelection} className="focus-ring rounded-sm text-xs underline">
                  Desmarcar seleção
                </button>
              )}
            </div>
            <input
              ref={busca}
              type="search"
              value={search}
              onChange={(e) => { setSearch(e.target.value); setActiveIndex(-1) }}
              placeholder="Buscar etiqueta..."
              aria-label="Buscar etiqueta"
              className="field mt-2 h-9 w-full rounded-sm px-2 text-sm"
            />
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto p-1" role="group" aria-label="Etiquetas disponíveis">
            {loading ? (
              <div className="space-y-2 p-2" aria-label="Carregando etiquetas">
                {[0, 1, 2].map((i) => <Skeleton key={i} className="h-8 w-full" />)}
              </div>
            ) : filtradas.length === 0 ? (
              <div className="p-4 text-center text-sm text-[var(--ink-muted)]">
                {tags.length === 0 ? (
                  <>
                    <p>Nenhuma etiqueta criada.</p>
                    {canManage && (
                      <button type="button" onClick={() => onCreate()} className="mt-2 font-semibold underline focus-ring">
                        Criar primeira etiqueta
                      </button>
                    )}
                  </>
                ) : (
                  <>
                    <p>Nenhuma etiqueta encontrada.</p>
                    {canManage && (
                      <button type="button" onClick={() => onCreate(search.trim())} className="mt-2 font-semibold underline focus-ring">
                        Criar “{search.trim()}”
                      </button>
                    )}
                  </>
                )}
              </div>
            ) : (
              filtradas.map((tag, index) => (
                <TagCheckboxItem
                  key={tag.id}
                  ref={(el) => { rows.current[index] = el }}
                  tag={tag}
                  state={estado(tag.id)}
                  count={contagens[tag.id] ?? 0}
                  total={selectionCount}
                  active={activeIndex === index}
                  onToggle={() => alternar(tag.id)}
                  onFocus={() => setActiveIndex(index)}
                />
              ))
            )}
          </div>

          {(error || emProgresso) && (
            <div className="border-t px-3 py-2 text-xs">
              {error && <p role="alert" className="mb-1 text-danger-fg">{error}</p>}
              {emProgresso && (
                <div>
                  <p className="mb-1">Processando {job?.processed}/{job?.total || '…'} notas…</p>
                  <div role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={job?.progress ?? 0}
                    className="h-1.5 w-full overflow-hidden rounded-full bg-hover">
                    <div className="h-full bg-accent transition-all" style={{ width: `${job?.progress ?? 0}%` }} />
                  </div>
                </div>
              )}
            </div>
          )}

          <div className="border-t px-3 py-2">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              {canManage && (
                <>
                  <button type="button" onClick={() => onCreate()} className="inline-flex items-center gap-1 focus-ring rounded-sm hover:underline">
                    <Plus className="h-3.5 w-3.5" /> Nova etiqueta
                  </button>
                  <button type="button" onClick={onManage} className="inline-flex items-center gap-1 focus-ring rounded-sm hover:underline">
                    <Settings2 className="h-3.5 w-3.5" /> Gerenciar etiquetas
                  </button>
                </>
              )}
            </div>
            <div className="mt-2 flex items-center justify-end gap-2">
              <Button variant="ghost" size="sm" onClick={() => { setPending({}); onOpenChange(false) }}>
                Cancelar
              </Button>
              <Button size="sm" disabled={!diff.hasChanges || applying || emProgresso} onClick={() => void aplicar()}>
                {applying ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : null}
                {rotuloAplicar}
              </Button>
            </div>
          </div>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  )
}
