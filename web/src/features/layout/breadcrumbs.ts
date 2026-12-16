const routeLabels: Record<string, string> = {
  '/': 'Visão geral',
  '/notas': 'Busca global',
  '/baixar': 'Baixar NFC-e',
  '/empresas': 'Empresas',
  '/perfis': 'Perfis',
  '/historico': 'Histórico de Ações',
  '/nfe': 'NF-e',
  '/nfse': 'NFS-e',
  '/sped': 'SPED Fiscal',
  '/configuracoes': 'Configurações',
  '/configuracoes/busca-automatica': 'Busca automática',
  '/admin/licencas': 'Licenças',
}

const ABA_LABELS: Record<string, string> = {
  recebidas: 'Recebidas',
  emitidas: 'Emitidas',
  transporte: 'Transporte',
  citadas: 'Citadas',
}

export function getBreadcrumbs(pathname: string, search = ''): string[] {
  const segments = pathname.split('/').filter(Boolean)
  if (segments.length === 0) return ['Visão geral']
  if (segments[0] === 'notas' && segments[1]) return ['Busca global', 'Detalhe da nota']
  if (segments[0] === 'documentos') {
    const aba = new URLSearchParams(search).get('aba') ?? ''
    if (segments[1] === 'nfe') return ['Fiscal', 'NF-e', ABA_LABELS[aba] ?? 'Recebidas']
    if (segments[1] === 'nfce') return ['Fiscal', 'NFC-e']
    if (segments[1] === 'nfse') return ['Fiscal', 'NFS-e']
  }
  if (segments[0] === 'nfe' && segments[1]) {
    return ['NF-e', segments[1] === 'emitidas' ? 'Emitida' : 'Detalhe']
  }
  return [routeLabels[`/${segments[0]}`] ?? 'Página']
}
