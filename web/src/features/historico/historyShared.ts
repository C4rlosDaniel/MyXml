export type Period = 'today' | '7d' | '30d' | 'custom'

export const PERIOD_OPTIONS: { value: Period; label: string }[] = [
  { value: 'today', label: 'Hoje' },
  { value: '7d', label: '7 dias' },
  { value: '30d', label: '30 dias' },
  { value: 'custom', label: 'Personalizado' },
]

export const MODULE_LABELS: Record<string, string> = {
  perfis: 'Perfis',
  acesso: 'Acesso',
  historico: 'Histórico',
  licencas: 'Licenças',
  empresas: 'Empresas',
  certificados: 'Certificados',
  documentos: 'Documentos',
  sped: 'SPED',
  termos: 'Termos',
  configuracoes: 'Configurações',
  sistema: 'Sistema',
}

export function moduleLabel(m: string) {
  const key = (m || '').toLowerCase()
  return MODULE_LABELS[key] || m || 'Sistema'
}

/** Data atual (YYYY-MM-DD) no fuso de Brasília. */
export function brTodayIso(): string {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'America/Sao_Paulo',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(new Date())
  const get = (type: string) => parts.find((p) => p.type === type)?.value || ''
  return `${get('year')}-${get('month')}-${get('day')}`
}

/** Soma (ou subtrai) dias de uma data YYYY-MM-DD sem depender do fuso local. */
export function addDaysIso(iso: string, days: number): string {
  const [y, m, d] = iso.split('-').map(Number)
  if (!y || !m || !d) return iso
  const date = new Date(Date.UTC(y, m - 1, d) + days * 86400000)
  return date.toISOString().slice(0, 10)
}

/** Formata YYYY-MM-DD como dd/mm/aaaa. */
export function formatBrDate(iso: string): string {
  const [y, m, d] = (iso || '').split('-')
  if (!y || !m || !d) return iso || ''
  return `${d}/${m}/${y}`
}

export function joinLabels(labels: string[]): string {
  if (labels.length === 0) return ''
  if (labels.length === 1) return labels[0]
  return `${labels.slice(0, -1).join(', ')} e ${labels[labels.length - 1]}`
}
