import type { ReactNode } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  Clock3,
  Info,
  Loader2,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from 'lucide-react'
import { Button } from '@/design-system'
import { cn } from '@/lib/utils'
import type {
  SyncHealth,
  SyncHealthAction,
  SyncHealthItem,
  SyncHealthSeverity,
  SyncHealthStatus,
} from '@/services/sync.service'

const TYPE_LABELS: Record<string, string> = {
  nfe_recebida: 'NF-e recebida',
  nfe_emitida: 'NF-e emitida',
  nfce: 'NFC-e',
  nfse: 'NFS-e',
}

const TYPE_ICONS: Record<string, string> = {
  nfe_recebida: '↓',
  nfe_emitida: '↑',
  nfce: '▣',
  nfse: '▤',
}

const STATUS_META: Record<
  SyncHealthStatus,
  { label: string; className: string; icon: typeof CheckCircle2; spin?: boolean }
> = {
  ok: {
    label: 'Saudável',
    className: 'border-success-border bg-success-soft text-success-fg',
    icon: CheckCircle2,
  },
  warning: {
    label: 'Atenção',
    className: 'border-warning-border bg-warning-soft text-warning-fg',
    icon: AlertTriangle,
  },
  error: {
    label: 'Falha',
    className: 'border-danger-border bg-danger-soft text-danger-fg',
    icon: XCircle,
  },
  running: {
    label: 'Em execução',
    className: 'border-info-border bg-info-soft text-info-fg',
    icon: Loader2,
    spin: true,
  },
  idle: {
    label: 'Aguardando',
    className: 'border-line bg-subtle text-txt-muted',
    icon: Clock3,
  },
  disabled: {
    label: 'Desativado',
    className: 'border-line bg-subtle text-txt-muted',
    icon: Info,
  },
}

const ACTION_TONE: Record<SyncHealthSeverity, string> = {
  error: 'border-danger-border bg-danger-soft text-danger-fg',
  warning: 'border-warning-border bg-warning-soft text-warning-fg',
  info: 'border-info-border bg-info-soft text-info-fg',
}

function formatHealthDate(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  return new Intl.DateTimeFormat('pt-BR', {
    dateStyle: 'short',
    timeStyle: 'short',
    timeZone: 'America/Sao_Paulo',
  }).format(date)
}

function formatOrNever(value: string | null | undefined): string {
  return value ? formatHealthDate(value) : 'Nunca'
}

function HealthBadge({ status }: { status: SyncHealthStatus }) {
  const meta = STATUS_META[status] ?? STATUS_META.idle
  const Icon = meta.icon
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium',
        meta.className,
      )}
    >
      <Icon
        className={cn('h-3 w-3', meta.spin && 'animate-spin')}
        aria-hidden="true"
      />
      {meta.label}
    </span>
  )
}

function SummaryCard({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="rounded-sm border border-line bg-subtle p-3">
      <p className="text-[10px] font-semibold uppercase tracking-wide text-txt-muted">
        {label}
      </p>
      <div className="mt-1.5">{children}</div>
    </div>
  )
}

function ActionAlert({
  action,
  prominent = false,
}: {
  action: SyncHealthAction
  prominent?: boolean
}) {
  return (
    <div
      role={prominent ? 'status' : undefined}
      className={cn(
        'rounded-sm border px-2.5 py-2 text-[11px]',
        ACTION_TONE[action.severity] ?? ACTION_TONE.info,
        prominent && 'mt-3 px-3 py-2.5 text-xs',
      )}
    >
      <p className="flex items-start gap-2 font-semibold">
        <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span>
          {prominent ? 'Próxima ação recomendada: ' : 'Próxima ação: '}
          {action.title}
        </span>
      </p>
      <p
        className={cn(
          'mt-1 text-[10px] leading-snug opacity-90',
          prominent && 'pl-[22px] text-[11px]',
        )}
      >
        {action.description}
      </p>
    </div>
  )
}

function HealthItemCard({ item }: { item: SyncHealthItem }) {
  const label = TYPE_LABELS[item.document_type] || item.document_type
  const error = item.last_error
  const errorTone =
    error?.severity === 'error'
      ? 'border-danger-border bg-danger-soft text-danger-fg'
      : ACTION_TONE.warning
  const subtitle = !item.enabled
    ? 'Desativado nas preferências'
    : item.status === 'running'
      ? 'Execução em andamento'
      : item.status === 'idle'
        ? item.last_job_status === 'queued'
          ? 'Aguardando na fila'
          : 'Sem execuções recentes'
        : 'Monitorado automaticamente'

  return (
    <article
      className="rounded-sm border border-line bg-surface p-3"
      aria-label={`Saúde de ${label}`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2">
          <span
            className="flex h-7 w-7 shrink-0 items-center justify-center rounded-sm bg-subtle text-xs font-semibold text-accent"
            aria-hidden="true"
          >
            {TYPE_ICONS[item.document_type] || '•'}
          </span>
          <div className="min-w-0">
            <h5 className="truncate text-xs font-semibold text-txt-primary">
              {label}
            </h5>
            <p className="text-[10px] text-txt-muted">{subtitle}</p>
          </div>
        </div>
        <HealthBadge status={item.status} />
      </div>

      <dl className="mt-2.5 grid gap-1.5 text-[11px] sm:grid-cols-2">
        <div>
          <dt className="text-txt-muted">Última tentativa</dt>
          <dd className="mt-0.5 font-medium text-txt-secondary">
            {formatOrNever(item.last_attempt_at)}
          </dd>
        </div>
        <div>
          <dt className="text-txt-muted">Último sucesso</dt>
          <dd className="mt-0.5 font-medium text-txt-secondary">
            {formatOrNever(item.last_success_at)}
          </dd>
        </div>
      </dl>

      {error && (
        <div
          className={cn(
            'mt-2 rounded-sm border px-2.5 py-2 text-[11px]',
            errorTone,
          )}
        >
          <p className="font-semibold">Último erro: {error.message}</p>
          {error.technical && (
            <p
              className="mt-0.5 break-words text-[10px] opacity-80"
              title={error.technical}
            >
              Detalhe técnico: {error.technical}
            </p>
          )}
        </div>
      )}

      {item.recommended_action && <ActionAlert action={item.recommended_action} />}

      {item.throttle.blocked && (
        <p className="mt-1.5 text-[10px] text-warning-fg">
          SEFAZ bloqueada até {formatHealthDate(item.throttle.next_allowed_at)}
          {item.throttle.consecutive_656 > 0
            ? ` · ${item.throttle.consecutive_656} bloqueio(s) 656 consecutivo(s)`
            : ''}
        </p>
      )}
    </article>
  )
}

export interface SyncHealthPanelProps {
  health: SyncHealth | null
  loading: boolean
  error?: string | null
  onRefresh: () => void
  companyName?: string
  companySelector?: ReactNode
}

export function SyncHealthPanel({
  health,
  loading,
  error,
  onRefresh,
  companyName,
  companySelector,
}: SyncHealthPanelProps) {
  const summary = health?.summary
  const certificate = summary?.certificate
  const nextTypeLabel = summary?.next_type
    ? TYPE_LABELS[summary.next_type] || summary.next_type
    : '—'
  const activeCount = summary?.active_type_count ?? 0
  const nextPosition =
    activeCount > 0 && summary?.next_type
      ? Math.min((summary.next_type_index ?? 0) + 1, activeCount)
      : 0
  const certificateTone =
    certificate?.status === 'vencido' || certificate?.status === 'ausente'
      ? 'text-danger-fg'
      : certificate?.status === 'vencendo' ||
          certificate?.status === 'sem_validade'
        ? 'text-warning-fg'
        : 'text-success-fg'

  return (
    <section
      className="mt-5 border-t border-line pt-4"
      aria-label="Saúde da busca automática"
      aria-live="polite"
      aria-busy={loading}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="flex items-center gap-1.5 text-xs font-semibold text-txt-primary">
            <ShieldCheck className="h-3.5 w-3.5 text-accent" aria-hidden="true" />
            Saúde da busca automática
          </h3>
          <p className="mt-1 text-[11px] text-txt-muted">
            {companyName ? `${companyName} · ` : ''}
            Última tentativa, último sucesso e próxima ação por tipo de nota.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {companySelector}
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={onRefresh}
            loading={loading}
            loadingText="Atualizando..."
            aria-label="Atualizar saúde da busca automática"
          >
            {!loading && <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />}
            Atualizar
          </Button>
        </div>
      </div>

      {loading && !health ? (
        <div className="mt-3 flex items-center gap-2 text-xs text-txt-secondary">
          <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
          Carregando saúde da busca automática...
        </div>
      ) : error && !health ? (
        <div
          role="alert"
          className="mt-3 rounded-sm border border-warning-border bg-warning-soft p-3 text-xs text-warning-fg"
        >
          <p className="font-semibold">Não foi possível carregar a saúde da busca automática.</p>
          <p className="mt-1 text-[11px] opacity-90">{error}</p>
        </div>
      ) : !health || !summary || !certificate ? (
        <div className="mt-3 rounded-sm border border-line bg-subtle p-3 text-xs text-txt-muted">
          Sem dados de saúde para esta empresa. Use Atualizar para tentar novamente.
        </div>
      ) : (
        <>
          <div className="mt-3 grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
            <SummaryCard label="Status geral">
              <HealthBadge status={summary.status} />
              <p className="mt-1.5 text-[11px] leading-snug text-txt-secondary">
                {summary.enabled ? 'Busca automática ativa' : 'Busca automática desativada'} ·{' '}
                {summary.counts.ok} saudável(is) · {summary.counts.warning} atenção ·{' '}
                {summary.counts.error} falha(s)
              </p>
              <dl className="mt-2 space-y-0.5 text-[10px] text-txt-muted">
                <div className="flex justify-between gap-2">
                  <dt>Última tentativa:</dt>
                  <dd className="font-medium text-txt-secondary">
                    {formatOrNever(summary.last_attempt_at)}
                  </dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt>Último sucesso:</dt>
                  <dd className="font-medium text-txt-secondary">
                    {formatOrNever(summary.last_success_at)}
                  </dd>
                </div>
              </dl>
            </SummaryCard>

            <SummaryCard label="Certificado digital">
              <p
                className={cn(
                  'flex items-center gap-1.5 text-xs font-semibold',
                  certificateTone,
                )}
              >
                {certificate.status === 'vencido' ||
                certificate.status === 'ausente' ? (
                  <XCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                ) : certificate.status === 'vencendo' ||
                  certificate.status === 'sem_validade' ? (
                  <AlertTriangle
                    className="h-3.5 w-3.5 shrink-0"
                    aria-hidden="true"
                  />
                ) : (
                  <ShieldCheck
                    className="h-3.5 w-3.5 shrink-0"
                    aria-hidden="true"
                  />
                )}
                {certificate.label}
              </p>
              <p className="mt-1.5 text-[11px] leading-snug text-txt-muted">
                {certificate.message}
              </p>
            </SummaryCard>

            <SummaryCard label="Próxima execução">
              <p
                className={cn(
                  'text-xs font-semibold',
                  summary.overdue ? 'text-warning-fg' : 'text-txt-primary',
                )}
              >
                {summary.overdue
                  ? 'Atrasada'
                  : formatHealthDate(summary.next_run_at)}
              </p>
              <p className="mt-1.5 text-[11px] leading-snug text-txt-muted">
                {summary.overdue
                  ? `Prevista para ${formatHealthDate(summary.next_run_at)}.`
                  : summary.next_run_at
                    ? `Próximo tipo: ${nextTypeLabel}.`
                    : 'Nenhuma execução agendada.'}
              </p>
            </SummaryCard>

            <SummaryCard label="Ciclo atual">
              <p className="text-xs font-semibold text-txt-primary">
                {activeCount > 0
                  ? `${nextPosition} de ${activeCount} · ${nextTypeLabel}`
                  : 'Sem tipos ativos'}
              </p>
              <p className="mt-1.5 text-[11px] leading-snug text-txt-muted">
                Último ciclo concluído: {formatHealthDate(summary.last_cycle_completed_at)} ·
                Ciência automática: {summary.manifestacao_ciencia_auto ? 'ativa' : 'inativa'}
              </p>
            </SummaryCard>
          </div>

          <p className="mt-2 text-[10px] text-txt-muted">
            Painel atualizado em {formatHealthDate(health.generated_at)}
          </p>

          {summary.recommended_action && (
            <ActionAlert action={summary.recommended_action} prominent />
          )}

          <div className="mt-4">
            <div className="flex items-center justify-between gap-2">
              <h4 className="text-[11px] font-semibold text-txt-secondary">
                Por tipo de nota
              </h4>
              {loading && (
                <span className="flex items-center gap-1 text-[10px] text-txt-muted">
                  <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
                  Atualizando...
                </span>
              )}
            </div>
            <div className="mt-2 grid gap-2 lg:grid-cols-2">
              {health.items.map((item) => (
                <HealthItemCard key={item.document_type} item={item} />
              ))}
            </div>
          </div>
        </>
      )}
    </section>
  )
}
