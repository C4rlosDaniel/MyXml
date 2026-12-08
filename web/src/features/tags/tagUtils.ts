import type { Tag } from '@/services/tags.service'

export type TriState = 'checked' | 'mixed' | 'unchecked'

export type TagCounts = Record<string, number>

/** Estado de uma etiqueta dado o conjunto de notas selecionadas. */
export function tagStateFor(tagId: string, docs: Array<{ tags: Array<{ id: string }> }>): TriState {
  if (docs.length === 0) return 'unchecked'
  const comTag = docs.filter((doc) => doc.tags.some((tag) => tag.id === tagId)).length
  return tagStateFromCount(comTag, docs.length)
}

/** Estado a partir da contagem (servidor ou local). */
export function tagStateFromCount(count: number, total: number): TriState {
  if (total <= 0 || count <= 0) return 'unchecked'
  if (count >= total) return 'checked'
  return 'mixed'
}

/** Aplica o clique: mixed e unchecked passam a checked; checked passa a unchecked. */
export function nextToggleState(atual: TriState): TriState {
  return atual === 'checked' ? 'unchecked' : 'checked'
}

export interface TagEffect {
  tagId: string
  name: string
  action: 'add' | 'remove'
  count: number
}

export interface DiffEffect {
  changes: TagEffect[]
  addTotal: number
  removeTotal: number
  hasChanges: boolean
}

/** Diff exato por etiqueta: quantas notas ganham/perdem cada etiqueta. */
export function diffEffect(
  tags: Tag[],
  baseCounts: TagCounts,
  pending: Record<string, TriState>,
  total: number,
): DiffEffect {
  const changes: TagEffect[] = []
  let addTotal = 0
  let removeTotal = 0
  for (const tag of tags) {
    const baseCount = baseCounts[tag.id] ?? 0
    const estado = pending[tag.id] ?? tagStateFromCount(baseCount, total)
    const alvo = estado === 'checked' ? total : estado === 'unchecked' ? 0 : baseCount
    const adicionar = Math.max(0, alvo - baseCount)
    const remover = Math.max(0, baseCount - alvo)
    if (adicionar > 0) {
      changes.push({ tagId: tag.id, name: tag.name, action: 'add', count: adicionar })
      addTotal += adicionar
    }
    if (remover > 0) {
      changes.push({ tagId: tag.id, name: tag.name, action: 'remove', count: remover })
      removeTotal += remover
    }
  }
  return { changes, addTotal, removeTotal, hasChanges: changes.length > 0 }
}

/** Compat: diff por ids (sem contagem) usado por telas antigas. */
export function diffTags(
  base: Record<string, TriState>,
  pending: Record<string, TriState>,
): { tagIdsToAdd: string[]; tagIdsToRemove: string[]; hasChanges: boolean } {
  const tagIdsToAdd: string[] = []
  const tagIdsToRemove: string[] = []
  for (const [tagId, estado] of Object.entries(pending)) {
    const anterior = base[tagId] ?? 'unchecked'
    if (estado === anterior) continue
    if (estado === 'checked') tagIdsToAdd.push(tagId)
    else if (estado === 'unchecked') tagIdsToRemove.push(tagId)
  }
  return { tagIdsToAdd, tagIdsToRemove, hasChanges: tagIdsToAdd.length + tagIdsToRemove.length > 0 }
}

/** Rótulo do botão principal descrevendo o efeito exato. */
export function resumoDiff(
  tags: Tag[],
  baseCounts: TagCounts,
  pending: Record<string, TriState>,
  total: number,
): string {
  const diff = diffEffect(tags, baseCounts, pending, total)
  if (!diff.hasChanges) return 'Aplicar alterações'
  if (diff.changes.length === 1) {
    const item = diff.changes[0]
    const sufixo = item.count === 1 ? 'nota' : 'notas'
    if (item.action === 'add') return `Adicionar ${item.name} a ${item.count} ${sufixo}`
    return `Remover ${item.name} de ${item.count} ${sufixo}`
  }
  return `Aplicar alterações (+${diff.addTotal} / −${diff.removeTotal})`
}

/** Contraste WCAG: texto escuro sobre cores claras e branco sobre cores escuras. */
export function contrastText(hex: string): string {
  const valor = hex.replace('#', '')
  if (!/^[0-9a-f]{6}$/i.test(valor)) return '#ffffff'
  const canais = [0, 2, 4].map((i) => parseInt(valor.slice(i, i + 2), 16) / 255)
  const linear = canais.map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
  const luminancia = 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]
  return luminancia > 0.179 ? '#0b1220' : '#ffffff'
}

export function truncateTag(name: string, max = 16): string {
  const texto = String(name ?? '').trim()
  return texto.length > max ? `${texto.slice(0, max - 1)}…` : texto
}

/** Atualiza localmente os chips de um conjunto de documentos (update otimista). */
export function aplicarTagsLocalmente<T extends { tags: Tag[] }>(
  docs: T[],
  refs: Array<{ document_type: string; document_key: string }>,
  catalogo: Tag[],
  tagIdsToAdd: string[],
  tagIdsToRemove: string[],
): T[] {
  const alvo = new Set(refs.map((r) => `${r.document_type}:${r.document_key}`))
  return docs.map((doc) => {
    const chave = `${(doc as unknown as { documentType?: string }).documentType ?? ''}:${(doc as unknown as { chave?: string }).chave ?? ''}`
    if (!alvo.has(chave)) return doc
    const novas = new Map(doc.tags.map((t) => [t.id, t]))
    for (const id of tagIdsToRemove) novas.delete(id)
    for (const id of tagIdsToAdd) {
      const tag = catalogo.find((t) => t.id === id)
      if (tag) novas.set(id, tag)
    }
    return { ...doc, tags: [...novas.values()] }
  })
}

/** Compat: resumo simples por ids (outras telas). */
export function resumoAplicacao(
  catalogo: Tag[],
  add: string[],
  remove: string[],
  quantidade: number,
): string {
  const nome = (id: string) => catalogo.find((t) => t.id === id)?.name ?? id
  if (add.length === 1 && remove.length === 0) return `Adicionar ${nome(add[0])} a ${quantidade} ${quantidade === 1 ? 'nota' : 'notas'}`
  if (remove.length === 1 && add.length === 0) return `Remover ${nome(remove[0])} de ${quantidade} ${quantidade === 1 ? 'nota' : 'notas'}`
  return `Aplicar alterações a ${quantidade} ${quantidade === 1 ? 'nota' : 'notas'}`
}
