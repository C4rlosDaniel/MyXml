import type { DocumentItem, DocumentsFilters } from './documents.service'
import type { DocumentType } from './tags.service'

/** Dados sintéticos usados apenas quando o front roda em modo demo (sem API/Supabase). */
function chave(seed: number): string {
  const base = '3526113072042000010365001000000123'
  return `${base}${String(seed).padStart(10, '0')}`.slice(0, 44).padEnd(44, '0')
}

function daysAgo(days: number): string {
  const d = new Date()
  d.setDate(d.getDate() - days)
  return d.toISOString()
}

const nomes = ['Villa Santa Maria Agro Ltda', 'Agropecuária Central', 'Mercado Bom Preço', 'Transportes Rápidos']

function item(
  companyId: string,
  documentType: DocumentType,
  index: number,
  valor: number,
  situacao: string,
): DocumentItem {
  const emitenteCnpj = documentType === 'nfce' ? '' : '30720420000103'
  const destinatarioCnpj = documentType === 'nfse' ? '12345678000190' : documentType === 'nfe_emitida' ? '98765432000110' : '30720420000103'
  return {
    id: `${documentType}-${index}`,
    companyId,
    documentType,
    tipoLabel: { nfce: 'NFC-e', nfe_recebida: 'NF-e recebida', nfe_emitida: 'NF-e emitida', nfse: 'NFS-e' }[documentType],
    chave: chave(index + 1),
    numero: String(1000 + index),
    serie: String((index % 3) + 1),
    emitidaEm: daysAgo(index % 60),
    valor,
    situacao,
    emitenteCnpj,
    destinatarioCnpj,
    emitenteNome: documentType === 'nfce' ? '' : nomes[index % nomes.length],
    destinatarioNome: documentType === 'nfce' ? nomes[index % nomes.length] : nomes[(index + 1) % nomes.length],
    storagePath: index % 4 === 0 ? `mock/${documentType}-${index}.xml` : null,
    xmlDisponivel: index % 4 === 0,
    tags: [],
    documentoNivel: 'completo',
    origem: documentType === 'nfce' ? 'sefaz_nfce' : documentType === 'nfse' ? 'adn_nfse' : 'sefaz_distdfe',
    cfops: [],
    finalidade: null,
    eventosTipos: [],
    importedAt: daysAgo(index % 60),
  }
}

const TYPES: DocumentType[] = ['nfce', 'nfe_recebida', 'nfe_emitida', 'nfse']

export function mockDocuments(filters: DocumentsFilters): {
  items: DocumentItem[]
  total: number
  page: number
  pageSize: number
} {
  const types = filters.types?.length ? filters.types : TYPES
  const companyId = filters.companyId || 'co-1'
  const all = types.flatMap((type) =>
    Array.from({ length: 12 }, (_, i) =>
      item(companyId, type, i + 1, 75 + i * 13.5, i % 7 === 0 ? 'cancelada' : 'autorizada'),
    ),
  )

  let rows = all
  if (filters.q) {
    const needle = filters.q.toLowerCase()
    rows = rows.filter((it) =>
      `${it.chave} ${it.numero} ${it.emitenteNome} ${it.destinatarioNome} ${it.emitenteCnpj} ${it.destinatarioCnpj}`
        .toLowerCase()
        .includes(needle),
    )
  }
  if (filters.status?.length) rows = rows.filter((it) => filters.status!.includes(it.situacao))
  if (filters.issueFrom) rows = rows.filter((it) => (it.emitidaEm ?? '') >= filters.issueFrom!)
  if (filters.issueTo) rows = rows.filter((it) => (it.emitidaEm ?? '') <= filters.issueTo!)
  if (filters.tagIds?.length) rows = []

  rows = [...rows].sort((a, b) => {
    if (filters.sort === 'issue_asc') return (a.emitidaEm ?? '').localeCompare(b.emitidaEm ?? '')
    return (b.emitidaEm ?? '').localeCompare(a.emitidaEm ?? '')
  })

  const total = rows.length
  const page = filters.page ?? 1
  const pageSize = filters.pageSize ?? 15
  const start = (page - 1) * pageSize
  return { items: rows.slice(start, start + pageSize), total, page, pageSize }
}
