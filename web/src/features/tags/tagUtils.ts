import type { Tag } from '@/services/tags.service'

export type TriState = 'checked' | 'mixed' | 'unchecked'

/** Estado de uma etiqueta dado o conjunto de notas selecionadas. */
export function tagStateFor(tagId: string, docs: Array<{ tags: Array<{ id: string }> }>): TriState {
  if (docs.length === 0) return 'unchecked'
  const comTag = docs.filter((doc) => doc.tags.some((tag) => tag.id === tagId)).length
  if (comTag === 0) return 'unchecked'
  if (comTag === docs.length) return 'checked'
  return 'mixed'
}

/** Aplica o clique: mixed e unchecked passam a checked; checked passa a unchecked. */
export function nextToggleState(atual: TriState): TriState {
  return atual === 'checked' ? 'unchecked' : 'checked'
}

/** Diferença entre o estado persistido e o pendente (ainda não salvo). */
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

export function resumoAplicacao(
  catalogo: Tag[],
  add: string[],
  remove: string[],
  quantidade: number,
): string {
  const nome = (id: string) => catalogo.find((t) => t.id === id)?.name ?? id
  if (add.length === 1 && remove.length === 0) return `Aplicar ${nome(add[0])} a ${quantidade} ${quantidade === 1 ? 'nota' : 'notas'}`
  if (remove.length === 1 && add.length === 0) return `Remover ${nome(remove[0])} de ${quantidade} ${quantidade === 1 ? 'nota' : 'notas'}`
  return `Aplicar alterações a ${quantidade} ${quantidade === 1 ? 'nota' : 'notas'}`
}
