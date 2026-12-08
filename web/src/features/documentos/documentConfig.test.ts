import { describe, expect, it } from 'vitest'
import {
  EMPTY_FILTERS,
  filterFieldsFor,
  sanitizeFilterValues,
  type FilterValues,
} from './documentConfig'

function valores(patch: Partial<FilterValues>): FilterValues {
  return { ...EMPTY_FILTERS, ...patch }
}

function chaves(tipo: Parameters<typeof filterFieldsFor>[0], aba = '', manifestacao = false): string[] {
  return filterFieldsFor(tipo, aba, manifestacao).map((field) => field.key)
}

describe('documentConfig — filtros por tipo/taba', () => {
  it('NFC-e não recebe CFOP/finalidade; NFS-e não recebe CFOP/finalidade/série/origem', () => {
    expect(chaves('nfce')).not.toContain('cfop')
    expect(chaves('nfce')).not.toContain('finalidade')
    expect(chaves('nfse')).not.toContain('cfop')
    expect(chaves('nfse')).not.toContain('finalidade')
    expect(chaves('nfse')).not.toContain('serie')
    expect(chaves('nfse')).not.toContain('origem')
  })

  it('NF-e tem transportador/citada/manifestação só na taba e flag correta', () => {
    expect(chaves('nfe_recebida', 'recebida', true)).not.toContain('transportador')
    expect(chaves('nfe_recebida', 'transporte', true)).toContain('transportador')
    expect(chaves('nfe_recebida', 'citada', true)).toContain('citada_como')
    expect(chaves('nfe_recebida', 'recebida', false)).not.toContain('manifestacao')
    expect(chaves('nfe_recebida', 'recebida', true)).toContain('manifestacao')
    expect(chaves('nfe_emitida', 'emitida', true)).not.toContain('transportador')
  })

  it('sanitizeFilterValues remove parâmetros não permitidos sem apagar comuns', () => {
    const atual = valores({
      numero: '12',
      serie: '1',
      cfops: ['5102'],
      finalidade: 'normal',
      origem: 'x',
      consumidorDocumento: '123',
      prestador: 'x',
      tomador: 'y',
      municipio: 'São Paulo',
      tagIds: ['t1'],
    })
    const nfse = sanitizeFilterValues(atual, filterFieldsFor('nfse', '', false))
    expect(nfse.numero).toBe('12')
    expect(nfse.tagIds).toEqual(['t1'])
    expect(nfse.serie).toBe('')
    expect(nfse.cfops).toEqual([])
    expect(nfse.finalidade).toBe('')
    expect(nfse.origem).toBe('')
    expect(nfse.consumidorDocumento).toBe('')
    expect(nfse.prestador).toBe('x')
    expect(nfse.municipio).toBe('São Paulo')

    const nfce = sanitizeFilterValues(atual, filterFieldsFor('nfce', '', false))
    expect(nfce.consumidorDocumento).toBe('123')
    expect(nfce.origem).toBe('x')
    expect(nfce.serie).toBe('1')
    expect(nfce.cfops).toEqual([])
    expect(nfce.finalidade).toBe('')
    expect(nfce.prestador).toBe('')
  })
})
