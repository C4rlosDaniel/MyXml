export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return '-'
  const data = new Date(iso)
  if (Number.isNaN(data.getTime())) return '-'
  return data.toLocaleDateString('pt-BR')
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '-'
  const data = new Date(iso)
  if (Number.isNaN(data.getTime())) return '-'
  return data.toLocaleString('pt-BR', {
    day: '2-digit', month: '2-digit', year: 'numeric',
    hour: '2-digit', minute: '2-digit',
  })
}
