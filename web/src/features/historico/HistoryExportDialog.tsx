import * as Dialog from '@radix-ui/react-dialog'
import { AlertCircle, AlertTriangle, Download, Loader2, X } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Button, useToast } from '@/design-system'
import {
  historyService,
  type HistoryCategoryCount,
  type HistoryExportFormat,
  type HistoryFilters,
} from '@/services/history.service'
import {
  addDaysIso,
  brTodayIso,
  formatBrDate,
  joinLabels,
  moduleLabel,
  PERIOD_OPTIONS,
  type Period,
} from './historyShared'

export interface HistoryExportActiveFilters {
  q?: string
  result?: string
  module?: string
  actorUserId?: string
  actorLabel?: string
}

interface HistoryExportDialogProps {
  onClose: () => void
  defaultPeriod: Period
  defaultDateFrom?: string
  defaultDateTo?: string
  activeFilters: HistoryExportActiveFilters
}

const FORMAT_OPTIONS: { value: HistoryExportFormat; label: string; summary: string }[] = [
  { value: 'xlsx', label: 'Excel (.xlsx)', summary: 'Excel' },
  { value: 'csv', label: 'CSV', summary: 'CSV' },
  { value: 'pdf', label: 'PDF', summary: 'PDF' },
]

const RESULT_LABELS: Record<string, string> = {
  sucesso: 'Sucesso',
  falha: 'Falha',
  alerta: 'Alerta',
}

const WARN_THRESHOLD = 50000

function sectionTitleClass() {
  return 'text-[11px] font-semibold uppercase tracking-wide text-txt-muted'
}

export function HistoryExportDialog({
  onClose,
  defaultPeriod,
  defaultDateFrom,
  defaultDateTo,
  activeFilters,
}: HistoryExportDialogProps) {
  const { success } = useToast()
  const today = useMemo(() => brTodayIso(), [])

  const [period, setPeriod] = useState<Period>(defaultPeriod)
  const [customFrom, setCustomFrom] = useState(defaultDateFrom || today)
  const [customTo, setCustomTo] = useState(defaultDateTo || today)
  const [applyFilters, setApplyFilters] = useState(true)
  const [format, setFormat] = useState<HistoryExportFormat>('xlsx')

  const [categories, setCategories] = useState<HistoryCategoryCount[]>([])
  const [countsLoading, setCountsLoading] = useState(true)
  const [countsError, setCountsError] = useState<string | null>(null)
  const [reloadCountsKey, setReloadCountsKey] = useState(0)
  const [selectedModules, setSelectedModules] = useState<Set<string>>(new Set())
  const selectionInitializedRef = useRef(false)

  const [exporting, setExporting] = useState(false)
  const [exportError, setExportError] = useState<string | null>(null)

  const fq = activeFilters.q || ''
  const fresult = activeFilters.result || ''
  const fmodule = activeFilters.module || ''
  const factorUserId = activeFilters.actorUserId || ''
  const actorLabel = activeFilters.actorLabel || factorUserId
  const hasActiveFilters = Boolean(fq || fresult || fmodule || factorUserId)

  const activeFilterTags = useMemo(() => {
    const tags: { key: string; label: string }[] = []
    if (fq) tags.push({ key: 'q', label: `Busca: ${fq}` })
    if (fresult) tags.push({ key: 'result', label: `Resultado: ${RESULT_LABELS[fresult] || fresult}` })
    if (fmodule) tags.push({ key: 'module', label: `Categoria: ${moduleLabel(fmodule)}` })
    if (factorUserId) tags.push({ key: 'actor', label: `Usuário: ${actorLabel}` })
    return tags
  }, [fq, fresult, fmodule, factorUserId, actorLabel])

  const dateError = useMemo(() => {
    if (period !== 'custom') return null
    if (!customFrom || !customTo) return 'Informe a data inicial e a data final.'
    if (customFrom > customTo) return 'A data final deve ser igual ou posterior à data inicial.'
    if (customFrom > today) return 'A data inicial não pode ser futura.'
    if (customTo > today) return 'A data final não pode ser futura.'
    return null
  }, [period, customFrom, customTo, today])

  const resolvedDates = useMemo(() => {
    if (period === 'today') return { start: today, end: today }
    if (period === '7d') return { start: addDaysIso(today, -7), end: today }
    if (period === '30d') return { start: addDaysIso(today, -30), end: today }
    return { start: customFrom, end: customTo }
  }, [period, customFrom, customTo, today])

  useEffect(() => {
    if (dateError) {
      setCountsLoading(false)
      setCountsError(null)
      setCategories([])
      return
    }
    let cancelled = false
    setCountsLoading(true)
    setCountsError(null)
    const query: HistoryFilters = { period }
    if (period === 'custom') {
      query.date_from = customFrom
      query.date_to = customTo
    }
    if (hasActiveFilters && applyFilters) {
      if (fq) query.q = fq
      if (fresult) query.result = fresult
      if (fmodule) query.module = fmodule
      if (factorUserId) query.actor_user_id = factorUserId
    }
    historyService
      .exportCategories(query)
      .then((data) => {
        if (cancelled) return
        const nextCategories = data.categories || []
        setCategories(nextCategories)
        if (!selectionInitializedRef.current) {
          selectionInitializedRef.current = true
          setSelectedModules(new Set(nextCategories.map((c) => c.module)))
        }
        setCountsLoading(false)
      })
      .catch((e: unknown) => {
        if (cancelled) return
        setCountsError(e instanceof Error ? e.message : 'Não foi possível carregar as contagens.')
        setCountsLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [
    period,
    customFrom,
    customTo,
    dateError,
    hasActiveFilters,
    applyFilters,
    fq,
    fresult,
    fmodule,
    factorUserId,
    reloadCountsKey,
  ])

  const checkedCategories = useMemo(
    () => categories.filter((c) => selectedModules.has(c.module)),
    [categories, selectedModules],
  )
  const checkedModules = useMemo(() => checkedCategories.map((c) => c.module), [checkedCategories])
  const selectedCategoryCount = checkedModules.length
  const noCategorySelected = selectedCategoryCount === 0

  const totalSelected = useMemo(
    () => checkedCategories.reduce((sum, c) => sum + (Number(c.count) || 0), 0),
    [checkedCategories],
  )

  const countsReady = !dateError && !countsLoading && !countsError
  const canExport =
    countsReady && !noCategorySelected && totalSelected > 0 && !exporting

  const formatSummary = FORMAT_OPTIONS.find((o) => o.value === format)?.summary || format

  const summaryText = (() => {
    if (dateError) return 'Informe um período válido para continuar.'
    if (countsLoading) return 'Atualizando contagens...'
    if (countsError) return 'Não foi possível carregar o resumo da exportação.'
    if (noCategorySelected) return 'Selecione ao menos uma categoria.'
    if (totalSelected === 0) return 'Nenhum registro encontrado com essas opções.'
    const contributingLabels = checkedCategories
      .filter((c) => Number(c.count) > 0)
      .map((c) => c.label || moduleLabel(c.module))
    const recordsText = `${totalSelected.toLocaleString('pt-BR')} ${
      totalSelected === 1 ? 'registro' : 'registros'
    }`
    const filtersText = hasActiveFilters && applyFilters ? ', com os filtros atuais' : ''
    return `Serão exportados ${recordsText} de ${joinLabels(contributingLabels)}, de ${formatBrDate(
      resolvedDates.start,
    )} a ${formatBrDate(resolvedDates.end)}${filtersText}, em formato ${formatSummary}.`
  })()

  const handleToggleModule = (module: string, checked: boolean) => {
    setSelectedModules((prev) => {
      const next = new Set(prev)
      if (checked) next.add(module)
      else next.delete(module)
      return next
    })
  }

  const handleExport = async () => {
    if (!canExport || exporting) return
    setExporting(true)
    setExportError(null)
    const filename = `historico-acoes_${resolvedDates.start}_a_${resolvedDates.end}.${format}`
    try {
      await historyService.exportFile(
        {
          period,
          ...(period === 'custom'
            ? { date_from: resolvedDates.start, date_to: resolvedDates.end }
            : {}),
          modules: checkedModules,
          format,
          ...(hasActiveFilters && applyFilters
            ? {
                ...(fq ? { q: fq } : {}),
                ...(fresult ? { result: fresult } : {}),
                ...(fmodule ? { module: fmodule } : {}),
                ...(factorUserId ? { actor_user_id: factorUserId } : {}),
              }
            : {}),
        },
        filename,
      )
      success(`Exportação concluída: ${filename}`)
      onClose()
    } catch (e: unknown) {
      setExportError(
        e instanceof Error ? e.message : 'Não foi possível exportar o histórico. Tente novamente.',
      )
      setExporting(false)
    }
  }

  const requestClose = () => {
    if (!exporting) onClose()
  }

  const buttonLabel = `Exportar ${totalSelected.toLocaleString('pt-BR')} ${
    totalSelected === 1 ? 'registro' : 'registros'
  }`

  return (
    <Dialog.Root
      open
      onOpenChange={(nextOpen) => {
        if (!nextOpen) requestClose()
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="animate-fade fixed inset-0 z-50 bg-slate-900/50" />
        <Dialog.Content
          onEscapeKeyDown={(event) => {
            if (exporting) event.preventDefault()
          }}
          onInteractOutside={(event) => {
            if (exporting) event.preventDefault()
          }}
          className="animate-export-dialog fixed inset-0 z-50 flex h-[100dvh] w-full flex-col bg-surface text-txt-primary shadow-lg focus:outline-none sm:inset-auto sm:left-1/2 sm:top-1/2 sm:h-auto sm:max-h-[90vh] sm:w-[calc(100%-2rem)] sm:max-w-2xl sm:-translate-x-1/2 sm:-translate-y-1/2 sm:rounded-md sm:border sm:border-line"
        >
          <header className="flex flex-none items-start justify-between gap-4 border-b border-line px-4 py-4 sm:px-6">
            <div className="min-w-0">
              <Dialog.Title className="text-lg font-semibold text-txt-primary">
                Exportar histórico de ações
              </Dialog.Title>
              <Dialog.Description className="mt-1 text-sm text-txt-secondary">
                Escolha o que deseja incluir no arquivo.
              </Dialog.Description>
            </div>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              aria-label="Fechar"
              className="-mr-2 -mt-1 flex-none"
              onClick={requestClose}
              disabled={exporting}
            >
              <X className="h-4 w-4" />
            </Button>
          </header>

          <div className="flex-1 space-y-5 overflow-y-auto px-4 py-4 sm:px-6 sm:py-5">
            {/* PERÍODO */}
            <section className="space-y-2.5" aria-labelledby="export-period-label">
              <h2 id="export-period-label" className={sectionTitleClass()}>
                Período
              </h2>
              <div className="flex flex-wrap gap-2" role="group" aria-labelledby="export-period-label">
                {PERIOD_OPTIONS.map((option) => {
                  const active = period === option.value
                  return (
                    <button
                      key={option.value}
                      type="button"
                      onClick={() => setPeriod(option.value)}
                      disabled={exporting}
                      aria-pressed={active}
                      className={`rounded-full px-3 py-1.5 text-xs font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-60 ${
                        active
                          ? 'bg-accent text-accent-on'
                          : 'bg-hover text-txt-secondary hover:text-txt-primary'
                      }`}
                    >
                      {option.label}
                    </button>
                  )
                })}
              </div>

              {period === 'custom' && (
                <div className="grid gap-3 sm:grid-cols-2">
                  <label className="block">
                    <span className="mb-1 block text-xs font-medium text-txt-secondary">
                      Data inicial
                    </span>
                    <input
                      type="date"
                      value={customFrom}
                      max={today}
                      onChange={(e) => setCustomFrom(e.target.value)}
                      disabled={exporting}
                      aria-invalid={dateError ? true : undefined}
                      aria-describedby={dateError ? 'export-date-error' : undefined}
                      className="h-9 w-full rounded-sm border border-line bg-surface px-2 text-sm text-txt-primary outline-none focus:border-accent disabled:cursor-not-allowed disabled:opacity-60"
                    />
                  </label>
                  <label className="block">
                    <span className="mb-1 block text-xs font-medium text-txt-secondary">
                      Data final
                    </span>
                    <input
                      type="date"
                      value={customTo}
                      max={today}
                      onChange={(e) => setCustomTo(e.target.value)}
                      disabled={exporting}
                      aria-invalid={dateError ? true : undefined}
                      aria-describedby={dateError ? 'export-date-error' : undefined}
                      className="h-9 w-full rounded-sm border border-line bg-surface px-2 text-sm text-txt-primary outline-none focus:border-accent disabled:cursor-not-allowed disabled:opacity-60"
                    />
                  </label>
                </div>
              )}

              {dateError ? (
                <p
                  id="export-date-error"
                  role="alert"
                  className="flex items-center gap-1.5 text-xs text-danger-fg"
                >
                  <AlertCircle className="h-3.5 w-3.5 flex-none" aria-hidden="true" />
                  {dateError}
                </p>
              ) : (
                <p className="text-xs text-txt-secondary">
                  Intervalo:{' '}
                  <span className="tabular font-medium text-txt-primary">
                    {formatBrDate(resolvedDates.start)} a {formatBrDate(resolvedDates.end)}
                  </span>
                </p>
              )}
            </section>

            {/* CATEGORIAS */}
            <section className="space-y-2.5 border-t border-line pt-4" aria-labelledby="export-categories-label">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 id="export-categories-label" className={sectionTitleClass()}>
                  Categorias
                </h2>
                <div className="flex items-center gap-3">
                  <button
                    type="button"
                    onClick={() => setSelectedModules(new Set(categories.map((c) => c.module)))}
                    disabled={exporting || categories.length === 0}
                    className="text-xs font-medium text-accent hover:underline disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    Selecionar todas
                  </button>
                  <button
                    type="button"
                    onClick={() => setSelectedModules(new Set())}
                    disabled={exporting || categories.length === 0}
                    className="text-xs font-medium text-accent hover:underline disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    Limpar seleção
                  </button>
                </div>
              </div>

              {categories.length === 0 && countsLoading ? (
                <div className="grid gap-2 sm:grid-cols-2" aria-hidden="true">
                  {[1, 2, 3, 4].map((i) => (
                    <div key={i} className="h-9 animate-pulse rounded-sm bg-hover" />
                  ))}
                </div>
              ) : categories.length === 0 && dateError ? (
                <p className="text-xs text-txt-secondary">
                  Corrija o período para ver as categorias disponíveis.
                </p>
              ) : categories.length === 0 && countsError ? (
                <p className="text-xs text-danger-fg">
                  Não foi possível carregar as categorias.
                </p>
              ) : (
                <div
                  className="grid gap-2 sm:grid-cols-2"
                  aria-busy={countsLoading || undefined}
                >
                  {categories.map((category) => {
                    const checked = selectedModules.has(category.module)
                    return (
                      <label
                        key={category.module}
                        className={`flex items-center gap-2 rounded-sm border border-line bg-surface px-3 py-2 text-sm text-txt-primary hover:bg-hover ${
                          exporting ? 'cursor-not-allowed opacity-60' : 'cursor-pointer'
                        }`}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={(e) => handleToggleModule(category.module, e.target.checked)}
                          disabled={exporting}
                          className="h-4 w-4 flex-none accent-accent"
                        />
                        {countsLoading ? (
                          <>
                            <span className="min-w-0 truncate">
                              {category.label || moduleLabel(category.module)}
                            </span>
                            <Loader2
                              className="ml-auto h-3.5 w-3.5 flex-none animate-spin text-txt-muted"
                              aria-hidden="true"
                            />
                          </>
                        ) : (
                          <span className="min-w-0 truncate">
                            {`${category.label || moduleLabel(category.module)} (${(Number(category.count) || 0).toLocaleString('pt-BR')})`}
                          </span>
                        )}
                      </label>
                    )
                  })}
                </div>
              )}

              {noCategorySelected && (
                <p role="alert" className="text-xs font-medium text-danger-fg">
                  Selecione ao menos uma categoria.
                </p>
              )}
            </section>

            {/* FILTROS ATIVOS DA TELA */}
            {hasActiveFilters && (
              <section className="space-y-2.5 border-t border-line pt-4" aria-labelledby="export-filters-label">
                <h2 id="export-filters-label" className={sectionTitleClass()}>
                  Filtros ativos da tela
                </h2>
                <div className="flex flex-wrap gap-1.5">
                  {activeFilterTags.map((tag) => (
                    <span
                      key={tag.key}
                      className="inline-flex max-w-full items-center rounded-full bg-accent-soft px-2.5 py-1 text-xs text-txt-primary"
                    >
                      <span className="truncate">{tag.label}</span>
                    </span>
                  ))}
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    role="switch"
                    aria-checked={applyFilters}
                    aria-labelledby="export-apply-filters-label"
                    onClick={() => setApplyFilters((v) => !v)}
                    disabled={exporting}
                    className={`relative inline-flex h-5 w-9 flex-none items-center rounded-full transition-colors focus-ring disabled:cursor-not-allowed disabled:opacity-60 ${
                      applyFilters ? 'bg-accent' : 'bg-line-strong'
                    }`}
                  >
                    <span
                      aria-hidden="true"
                      className={`inline-block h-4 w-4 rounded-full bg-white shadow transition-transform ${
                        applyFilters ? 'translate-x-[18px]' : 'translate-x-0.5'
                      }`}
                    />
                  </button>
                  <span id="export-apply-filters-label" className="text-sm text-txt-primary">
                    Aplicar os filtros atuais na exportação
                  </span>
                </div>
              </section>
            )}

            {/* FORMATO DO ARQUIVO */}
            <section className="space-y-2.5 border-t border-line pt-4" aria-labelledby="export-format-label">
              <h2 id="export-format-label" className={sectionTitleClass()}>
                Formato do arquivo
              </h2>
              <div
                className="grid gap-2 sm:grid-cols-3"
                role="radiogroup"
                aria-labelledby="export-format-label"
              >
                {FORMAT_OPTIONS.map((option) => {
                  const active = format === option.value
                  return (
                    <label
                      key={option.value}
                      className={`flex items-center gap-2 rounded-sm border px-3 py-2 text-sm transition-colors ${
                        exporting ? 'cursor-not-allowed opacity-60' : 'cursor-pointer'
                      } ${
                        active
                          ? 'border-accent bg-accent-soft font-medium text-txt-primary'
                          : 'border-line bg-surface text-txt-secondary hover:bg-hover'
                      }`}
                    >
                      <input
                        type="radio"
                        name="history-export-format"
                        value={option.value}
                        checked={active}
                        onChange={() => setFormat(option.value)}
                        disabled={exporting}
                        className="h-4 w-4 accent-accent"
                      />
                      <span>{option.label}</span>
                    </label>
                  )
                })}
              </div>
            </section>

            {/* RESUMO DA EXPORTAÇÃO */}
            <section className="space-y-2.5 border-t border-line pt-4" aria-labelledby="export-summary-label">
              <h2 id="export-summary-label" className={sectionTitleClass()}>
                Resumo da exportação
              </h2>
              <div
                className="rounded-md border border-accent-border bg-accent-soft p-4"
                aria-live="polite"
              >
                <p className="flex items-start gap-2 text-sm text-txt-primary">
                  <Download className="mt-0.5 h-4 w-4 flex-none text-primary-fg" aria-hidden="true" />
                  <span>{summaryText}</span>
                </p>
                {countsError && (
                  <div className="mt-2 flex items-center gap-2">
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      onClick={() => setReloadCountsKey((k) => k + 1)}
                      disabled={exporting}
                    >
                      Tentar novamente
                    </Button>
                  </div>
                )}
                {countsReady && !noCategorySelected && totalSelected > WARN_THRESHOLD && (
                  <div
                    role="status"
                    className="mt-3 flex items-start gap-2 rounded-sm border border-warning-border bg-warning-soft p-3 text-xs text-warning-fg"
                  >
                    <AlertTriangle className="mt-0.5 h-4 w-4 flex-none" aria-hidden="true" />
                    <span>
                      A exportação tem mais de 50.000 registros e pode demorar. Você será avisado
                      quando o arquivo estiver pronto.
                    </span>
                  </div>
                )}
              </div>

              {exportError && (
                <div
                  role="alert"
                  className="flex flex-col gap-2 rounded-md border border-danger-border bg-danger-soft px-3 py-3 text-sm text-danger-fg sm:flex-row sm:items-center sm:justify-between"
                >
                  <span className="flex items-start gap-2">
                    <AlertCircle className="mt-0.5 h-4 w-4 flex-none" aria-hidden="true" />
                    <span>{exportError}</span>
                  </span>
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={handleExport}
                    disabled={!canExport}
                    className="flex-none"
                  >
                    Tentar novamente
                  </Button>
                </div>
              )}
            </section>
          </div>

          <footer className="flex flex-none flex-col gap-2 border-t border-line bg-subtle px-4 py-4 sm:flex-row sm:justify-end sm:px-6">
            <Button
              type="button"
              variant="secondary"
              onClick={requestClose}
              disabled={exporting}
              className="w-full sm:w-auto"
            >
              Cancelar
            </Button>
            <Button
              type="button"
              variant="primary"
              onClick={handleExport}
              disabled={!canExport}
              loading={exporting}
              loadingText="Gerando arquivo..."
              className="w-full sm:w-auto"
            >
              {buttonLabel}
            </Button>
          </footer>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
