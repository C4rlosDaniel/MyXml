import { ChevronDown, Loader2, Search, X } from 'lucide-react'
import { useEffect, useId, useMemo, useRef, useState } from 'react'
import type { FilterOption } from './documentConfig'

interface Props {
  label: string
  options: FilterOption[]
  value: string[]
  onChange: (value: string[]) => void
  placeholder?: string
  disabled?: boolean
  loading?: boolean
  error?: string | null
  onRetry?: () => void
  emptyLabel?: string
}

/** Multi-select pesquisável com chips, sem dependência nova. */
export function MultiSelect({
  label,
  options,
  value,
  onChange,
  placeholder = 'Selecionar…',
  disabled,
  loading,
  error,
  onRetry,
  emptyLabel = 'Nenhuma opção encontrada.',
}: Props) {
  const [open, setOpen] = useState(false)
  const [search, setSearch] = useState('')
  const container = useRef<HTMLDivElement | null>(null)
  const busca = useRef<HTMLInputElement | null>(null)
  const listId = useId()

  const selecionados = useMemo(() => new Set(value), [value])
  const porValor = useMemo(() => new Map(options.map((o) => [o.value, o])), [options])
  const filtradas = useMemo(() => {
    const termo = search.trim().toLocaleLowerCase()
    return termo
      ? options.filter((o) => `${o.label} ${o.value}`.toLocaleLowerCase().includes(termo))
      : options
  }, [options, search])

  useEffect(() => {
    if (!open) return
    const aoClicar = (event: MouseEvent) => {
      if (!container.current?.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', aoClicar)
    const id = window.setTimeout(() => busca.current?.focus(), 20)
    return () => {
      document.removeEventListener('mousedown', aoClicar)
      window.clearTimeout(id)
    }
  }, [open])

  function alternar(valor: string) {
    if (selecionados.has(valor)) onChange(value.filter((v) => v !== valor))
    else onChange([...value, valor])
  }

  return (
    <div ref={container} className="relative">
      <div
        className={`field flex min-h-9 w-full flex-wrap items-center gap-1 rounded-sm px-2 py-1 text-sm ${disabled ? 'cursor-not-allowed opacity-60' : ''}`}
        onClick={() => !disabled && setOpen((v) => !v)}
      >
        {value.length === 0 ? (
          <span className="min-w-0 flex-1 truncate text-[var(--ink-muted)]">{placeholder}</span>
        ) : (
          <span className="flex min-w-0 flex-1 flex-wrap gap-1">
            {value.map((item) => (
              <span key={item} className="inline-flex max-w-full items-center gap-1 rounded-full bg-hover px-2 py-0.5 text-xs">
                <span className="truncate">{porValor.get(item)?.label ?? item}</span>
                <button
                  type="button"
                  aria-label={`Remover ${porValor.get(item)?.label ?? item}`}
                  className="focus-ring rounded-full p-0.5"
                  onClick={(event) => {
                    event.stopPropagation()
                    onChange(value.filter((v) => v !== item))
                  }}
                >
                  <X className="h-3 w-3" />
                </button>
              </span>
            ))}
          </span>
        )}
        <ChevronDown className="h-4 w-4 shrink-0 text-[var(--ink-muted)]" aria-hidden="true" />
      </div>
      <button
        type="button"
        className="sr-only"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listId}
        aria-label={`${label}: ${value.length ? `${value.length} selecionado(s)` : 'nenhum selecionado'}`}
        onClick={() => setOpen((v) => !v)}
      >
        {label}
      </button>

      {open && (
        <div className="surface-raised absolute left-0 right-0 top-[calc(100%+4px)] z-50 rounded-lg border p-2 shadow-xl">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--ink-muted)]" aria-hidden="true" />
            <input
              ref={busca}
              type="search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Escape') {
                  event.stopPropagation()
                  setOpen(false)
                }
              }}
              placeholder="Buscar…"
              aria-label={`Buscar ${label}`}
              className="field h-8 w-full rounded-sm pl-7 pr-2 text-sm"
            />
          </div>
          <div id={listId} role="listbox" aria-multiselectable="true" aria-label={label} className="mt-1 max-h-56 overflow-y-auto">
            {loading ? (
              <p className="flex items-center gap-2 px-2 py-3 text-xs text-[var(--ink-muted)]">
                <Loader2 className="h-3.5 w-3.5 animate-spin" /> Carregando opções…
              </p>
            ) : error ? (
              <div role="alert" className="px-2 py-3 text-xs text-danger-fg">
                <p>{error}</p>
                {onRetry && (
                  <button type="button" onClick={onRetry} className="mt-1 font-semibold underline focus-ring">
                    Tentar novamente
                  </button>
                )}
              </div>
            ) : filtradas.length === 0 ? (
              <p className="px-2 py-3 text-xs text-[var(--ink-muted)]">{emptyLabel}</p>
            ) : (
              filtradas.map((option) => {
                const marcado = selecionados.has(option.value)
                return (
                  <button
                    key={option.value}
                    type="button"
                    role="option"
                    aria-selected={marcado}
                    onClick={() => alternar(option.value)}
                    className="flex w-full items-center gap-2 rounded-sm px-2 py-1.5 text-left text-sm hover:bg-hover focus-ring"
                  >
                    <span className={`flex h-4 w-4 shrink-0 items-center justify-center rounded-sm border ${marcado ? 'border-accent bg-accent text-white' : 'border-line'}`} aria-hidden="true">
                      {marcado && <span className="text-[10px]">✓</span>}
                    </span>
                    <span className="min-w-0 flex-1 truncate">{option.label}</span>
                    {option.count != null && <span className="text-xs text-[var(--ink-muted)]">{option.count}</span>}
                  </button>
                )
              })
            )}
          </div>
          {value.length > 0 && (
            <div className="mt-1 border-t pt-1 text-right">
              <button type="button" onClick={() => onChange([])} className="focus-ring rounded-sm text-xs underline">
                Limpar seleção
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
