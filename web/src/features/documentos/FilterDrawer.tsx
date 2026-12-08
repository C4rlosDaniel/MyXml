import * as Dialog from '@radix-ui/react-dialog'
import { CalendarDays, Loader2, X } from 'lucide-react'
import { Button } from '@/design-system'
import type { Tag } from '@/services/tags.service'
import type { FacetsResponse } from '@/services/documents.service'
import { TagFilter, type TagFilterValue } from '@/features/tags'
import {
  filterValueKey,
  type DateFieldKey,
  type DateFieldOption,
  type FilterField,
  type FilterKey,
  type FilterOption,
  type FilterSection,
  type FilterValues,
} from './documentConfig'
import { formatChave, formatCpfCnpj, normalizeDigits } from './filterValues'
import { MultiSelect } from './MultiSelect'

function valorDoCampo(fieldKey: FilterKey): keyof FilterValues {
  return filterValueKey(fieldKey)
}

function patchDoCampo(fieldKey: FilterKey, value: string | string[]): Partial<FilterValues> {
  return { [valorDoCampo(fieldKey)]: value } as Partial<FilterValues>
}

export type PeriodPreset = 'padrao' | 'hoje' | 'ontem' | '7d' | 'mes_atual' | 'mes_anterior' | 'personalizado'

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
  fields: FilterField[]
  values: FilterValues
  onChange: (patch: Partial<FilterValues>) => void
  dateFields: DateFieldOption[]
  dateField: DateFieldKey
  onDateFieldChange: (value: DateFieldKey) => void
  issueFrom: string
  issueTo: string
  onIssueFromChange: (value: string) => void
  onIssueToChange: (value: string) => void
  periodPreset: PeriodPreset
  onPeriodPreset: (preset: PeriodPreset) => void
  activeCount: number
  onClear: () => void
  onApply: () => void
  facets: FacetsResponse | null
  facetsLoading: boolean
  facetsError: string | null
  onRetryFacets: () => void
  capabilities: Record<string, boolean>
  tags: Tag[]
  canManageTags: boolean
  onCreateTag: () => void
  onManageTags: () => void
}

const SECTION_TITLE: Record<FilterSection, string> = {
  principais: 'Principais',
  avancados: 'Avançados',
  etiquetas: 'Etiquetas',
}

const PRESETS: Array<{ value: PeriodPreset; label: string }> = [
  { value: 'hoje', label: 'Hoje' },
  { value: 'ontem', label: 'Ontem' },
  { value: '7d', label: 'Últimos 7 dias' },
  { value: 'mes_atual', label: 'Mês atual' },
  { value: 'mes_anterior', label: 'Mês anterior' },
  { value: 'personalizado', label: 'Personalizado' },
]

function dynamicOptions(
  field: FilterField,
  facets: FacetsResponse | null,
): FilterOption[] {
  if (field.optionsFrom && facets) {
    const lista = facets[field.optionsFrom] as FilterOption[] | undefined
    if (Array.isArray(lista)) return lista
  }
  return field.options ?? []
}

export function FilterDrawer({
  open,
  onOpenChange,
  fields,
  values,
  onChange,
  dateFields,
  dateField,
  onDateFieldChange,
  issueFrom,
  issueTo,
  onIssueFromChange,
  onIssueToChange,
  periodPreset,
  onPeriodPreset,
  activeCount,
  onClear,
  onApply,
  facets,
  facetsLoading,
  facetsError,
  onRetryFacets,
  capabilities,
  tags,
  canManageTags,
  onCreateTag,
  onManageTags,
}: Props) {
  const secoes: FilterSection[] = ['principais', 'avancados', 'etiquetas']

  function renderCampo(field: FilterField) {
    const indisponivel = field.capability ? capabilities[field.capability] === false : false
    const opcoes = dynamicOptions(field, facets)
    const carregando = Boolean(field.optionsFrom) && facetsLoading
    const erroOpcoes = Boolean(field.optionsFrom) && facetsError

    if (field.kind === 'tags') {
      const tagValue: TagFilterValue = {
        tagIds: values.tagIds,
        tagMode: values.tagMode === 'all' ? 'and' : 'or',
        untagged: values.untagged,
      }
      return (
        <div className="col-span-2">
          <TagFilter
            tags={tags}
            value={tagValue}
            onChange={(valor) =>
              onChange({
                tagIds: valor.tagIds,
                tagMode: valor.tagMode === 'and' ? 'all' : 'any',
                untagged: valor.untagged,
              })
            }
          />
          {canManageTags && (
            <div className="mt-1 flex gap-3 text-xs">
              <button type="button" onClick={onCreateTag} className="focus-ring rounded-sm underline">Nova etiqueta</button>
              <button type="button" onClick={onManageTags} className="focus-ring rounded-sm underline">Gerenciar etiquetas</button>
            </div>
          )}
        </div>
      )
    }

    if (field.kind === 'number-range') {
      return (
        <div className="col-span-2">
          <span className="mb-1 block text-xs text-[var(--ink-muted)]">{field.label}</span>
          <div className="grid grid-cols-2 gap-2">
            <input
              type="number"
              inputMode="decimal"
              min={0}
              step="0.01"
              aria-label={`${field.label} — mínimo`}
              placeholder="Mínimo"
              value={field.key === 'valor' ? values.valorMin : values.aliquotaMin}
              disabled={indisponivel}
              onChange={(e) => onChange(field.key === 'valor' ? { valorMin: e.target.value } : { aliquotaMin: e.target.value })}
              className="field h-9 w-full rounded-sm px-2 text-sm"
            />
            <input
              type="number"
              inputMode="decimal"
              min={0}
              step="0.01"
              aria-label={`${field.label} — máximo`}
              placeholder="Máximo"
              value={field.key === 'valor' ? values.valorMax : values.aliquotaMax}
              disabled={indisponivel}
              onChange={(e) => onChange(field.key === 'valor' ? { valorMax: e.target.value } : { aliquotaMax: e.target.value })}
              className="field h-9 w-full rounded-sm px-2 text-sm"
            />
          </div>
          {indisponivel && <p className="mt-1 text-[11px] text-[var(--ink-muted)]">Disponível em breve</p>}
        </div>
      )
    }

    if (field.kind === 'select') {
      const valor = (values[valorDoCampo(field.key)] as string) ?? ''
      return (
        <div>
          <label className="mb-1 block text-xs text-[var(--ink-muted)]" htmlFor={`filtro-${field.key}`}>{field.label}</label>
          <select
            id={`filtro-${field.key}`}
            className="field h-9 w-full rounded-sm px-2 text-sm"
            value={valor}
            disabled={indisponivel || carregando}
            onChange={(e) => {
              if (field.key === 'iss_retido') onChange({ issRetido: e.target.value as FilterValues['issRetido'] })
              else onChange(patchDoCampo(field.key, e.target.value))
            }}
          >
            <option value="">{carregando ? 'Carregando…' : 'Todos'}</option>
            {opcoes.map((option) => (
              <option key={option.value} value={option.value}>{option.label}</option>
            ))}
          </select>
          {indisponivel && <p className="mt-1 text-[11px] text-[var(--ink-muted)]">Disponível em breve</p>}
          {erroOpcoes && !indisponivel && (
            <button type="button" onClick={onRetryFacets} className="mt-1 text-[11px] underline focus-ring">
              Opções indisponíveis. Tentar novamente
            </button>
          )}
        </div>
      )
    }

    if (field.kind === 'multi') {
      return (
        <div>
          <span className="mb-1 block text-xs text-[var(--ink-muted)]">{field.label}</span>
          <MultiSelect
            label={field.label}
            options={opcoes}
            value={(values[valorDoCampo(field.key)] as string[]) ?? []}
            onChange={(value) => onChange(patchDoCampo(field.key, value))}
            disabled={indisponivel}
            loading={carregando}
            error={erroOpcoes ? 'Não foi possível carregar as opções.' : null}
            onRetry={onRetryFacets}
            placeholder={field.placeholder ?? 'Todos'}
          />
          {indisponivel && <p className="mt-1 text-[11px] text-[var(--ink-muted)]">Disponível em breve</p>}
        </div>
      )
    }

    const valor = (values[valorDoCampo(field.key)] as string) ?? ''
    const exibicao = field.mask === 'cpf_cnpj'
      ? formatCpfCnpj(valor)
      : field.mask === 'chave'
        ? formatChave(valor)
        : valor
    return (
      <div>
        <label className="mb-1 block text-xs text-[var(--ink-muted)]" htmlFor={`filtro-${field.key}`}>{field.label}</label>
        <input
          id={`filtro-${field.key}`}
          type="text"
          inputMode={field.mask ? 'numeric' : undefined}
          value={exibicao}
          disabled={indisponivel}
          placeholder={field.placeholder}
          onChange={(e) => onChange(patchDoCampo(
            field.key,
            field.mask ? normalizeDigits(e.target.value) : e.target.value,
          ))}
          className="field h-9 w-full rounded-sm px-2 text-sm"
        />
        {indisponivel && <p className="mt-1 text-[11px] text-[var(--ink-muted)]">Disponível em breve</p>}
      </div>
    )
  }

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-black/40 backdrop-blur-[1px]" />
        <Dialog.Content className="surface-raised fixed right-0 top-0 z-50 flex h-full w-[min(100vw,460px)] flex-col border-l shadow-2xl max-md:w-full">
          <div className="flex items-start justify-between gap-3 border-b px-5 py-4">
            <div>
              <Dialog.Title className="text-base font-semibold">Filtros avançados</Dialog.Title>
              <Dialog.Description className="mt-0.5 text-xs text-[var(--ink-muted)]">
                {activeCount === 0 ? 'Nenhum filtro ativo' : `${activeCount} ${activeCount === 1 ? 'filtro ativo' : 'filtros ativos'}`}
              </Dialog.Description>
            </div>
            <Dialog.Close asChild>
              <button type="button" aria-label="Fechar filtros" className="focus-ring rounded-sm p-1 hover:bg-hover">
                <X className="h-4 w-4" />
              </button>
            </Dialog.Close>
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">
            {secoes.map((secao) => {
              const campos = fields.filter((f) => f.section === secao)
              if (campos.length === 0 && secao !== 'principais') return null
              return (
                <details key={secao} open={secao === 'principais'} className="mb-3 border-b pb-3 last:border-b-0">
                  <summary className="cursor-pointer list-none text-sm font-semibold focus-ring">
                    {SECTION_TITLE[secao]}
                  </summary>
                  <div className="mt-3 grid grid-cols-2 gap-3">
                    {secao === 'principais' && (
                      <>
                        <div className="col-span-2">
                          <div className="mb-1 flex items-center justify-between gap-2">
                            <span className="text-xs text-[var(--ink-muted)]">Período</span>
                            <CalendarDays className="h-3.5 w-3.5 text-[var(--ink-muted)]" aria-hidden="true" />
                          </div>
                          <select
                            aria-label="Campo do período"
                            className="field mb-2 h-9 w-full rounded-sm px-2 text-sm"
                            value={dateField}
                            onChange={(e) => onDateFieldChange(e.target.value as DateFieldKey)}
                          >
                            {dateFields.map((option) => {
                              const indisponivel = option.capability ? capabilities[option.capability] === false : false
                              return (
                                <option key={option.value} value={option.value} disabled={indisponivel}>
                                  {option.label}{indisponivel ? ' (disponível em breve)' : ''}
                                </option>
                              )
                            })}
                          </select>
                          <div className="mb-2 flex flex-wrap gap-1">
                            {PRESETS.map((preset) => (
                              <button
                                key={preset.value}
                                type="button"
                                onClick={() => onPeriodPreset(preset.value)}
                                aria-pressed={periodPreset === preset.value}
                                className={`focus-ring rounded-full border px-2 py-1 text-[11px] ${periodPreset === preset.value ? 'border-accent bg-accent text-white' : 'hover:bg-hover'}`}
                              >
                                {preset.label}
                              </button>
                            ))}
                          </div>
                          <div className="grid grid-cols-2 gap-2">
                            <label className="text-[11px] text-[var(--ink-muted)]">
                              De
                              <input type="date" value={issueFrom} onChange={(e) => onIssueFromChange(e.target.value)} className="field mt-0.5 h-9 w-full rounded-sm px-2 text-sm" />
                            </label>
                            <label className="text-[11px] text-[var(--ink-muted)]">
                              Até
                              <input type="date" value={issueTo} onChange={(e) => onIssueToChange(e.target.value)} className="field mt-0.5 h-9 w-full rounded-sm px-2 text-sm" />
                            </label>
                          </div>
                        </div>
                      </>
                    )}
                    {campos.map((field) => (
                      <div key={field.key} className={field.kind === 'number-range' || field.kind === 'tags' ? 'col-span-2' : ''}>
                        {renderCampo(field)}
                      </div>
                    ))}
                    {secao === 'avancados' && facetsLoading && (
                      <p className="col-span-2 flex items-center gap-2 text-xs text-[var(--ink-muted)]">
                        <Loader2 className="h-3.5 w-3.5 animate-spin" /> Carregando opções dinâmicas…
                      </p>
                    )}
                  </div>
                </details>
              )
            })}
          </div>

          <div className="flex items-center justify-between gap-2 border-t px-5 py-3">
            <Button variant="ghost" size="sm" onClick={onClear}>Limpar filtros</Button>
            <Button size="sm" onClick={onApply}>Aplicar{activeCount > 0 ? ` (${activeCount})` : ''}</Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
