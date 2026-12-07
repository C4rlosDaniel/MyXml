import { describe, expect, it } from 'vitest'
import type { Tag } from '@/services/tags.service'
import {
  aplicarTagsLocalmente, contrastText, diffTags, nextToggleState, tagStateFor, truncateTag,
} from './tagUtils'

const tag = (id: string): Tag => ({
  id, companyId: 'co', name: id, color: null, status: 'ativa', usageCount: 0, createdAt: '',
})

describe('estado indeterminado e diff de etiquetas', () => {
  it('marca todas, algumas ou nenhuma nota', () => {
    const com = [{ tags: [tag('a')] }, { tags: [tag('a')] }]
    const parte = [{ tags: [tag('a')] }, { tags: [] }]
    const nenhuma = [{ tags: [] }, { tags: [] }]
    expect(tagStateFor('a', com)).toBe('checked')
    expect(tagStateFor('a', parte)).toBe('mixed')
    expect(tagStateFor('a', nenhuma)).toBe('unchecked')
    expect(tagStateFor('a', [])).toBe('unchecked')
  })

  it('alterna mixed e unchecked para checked; checked para unchecked', () => {
    expect(nextToggleState('mixed')).toBe('checked')
    expect(nextToggleState('unchecked')).toBe('checked')
    expect(nextToggleState('checked')).toBe('unchecked')
  })

  it('gera diff somente do que mudou', () => {
    const base = { a: 'unchecked' as const, b: 'checked' as const, c: 'mixed' as const }
    const diff = diffTags(base, { a: 'checked', b: 'unchecked', c: 'unchecked' })
    expect(diff.tagIdsToAdd).toEqual(['a'])
    expect(diff.tagIdsToRemove).toEqual(['b', 'c'])
    expect(diff.hasChanges).toBe(true)
    expect(diffTags(base, base).hasChanges).toBe(false)
  })

  it('atualiza chips localmente e mantém os demais documentos', () => {
    const docs = [
      { documentType: 'nfce', chave: '1', tags: [tag('a')] },
      { documentType: 'nfce', chave: '2', tags: [] },
    ]
    const atualizados = aplicarTagsLocalmente(docs, [{ document_type: 'nfce', document_key: '2' }], [tag('b')], ['b'], [])
    expect(atualizados[0].tags.map((t) => t.id)).toEqual(['a'])
    expect(atualizados[1].tags.map((t) => t.id)).toEqual(['b'])
  })
})

describe('contraste e truncation', () => {
  it('usa texto escuro em cor clara e branco em cor escura', () => {
    expect(contrastText('#FFFF00')).toBe('#0b1220')
    expect(contrastText('#000000')).toBe('#ffffff')
    expect(contrastText('#ef4444')).toBe('#0b1220')
  })

  it('trunca nomes longos com reticências', () => {
    expect(truncateTag('Etiqueta muito longa', 8)).toBe('Etiquet…')
    expect(truncateTag('BAR')).toBe('BAR')
  })
})
