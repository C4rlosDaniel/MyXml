import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { EMPTY_FILTERS, filterFieldsFor, type FilterValues } from './documentConfig'
import { FilterDrawer } from './FilterDrawer'

function renderDrawer(
  fields: ReturnType<typeof filterFieldsFor>,
  values: FilterValues = { ...EMPTY_FILTERS },
  onChange = vi.fn(),
) {
  render(
    <FilterDrawer
      open
      onOpenChange={vi.fn()}
      fields={fields}
      values={values}
      onChange={onChange}
      dateFields={[{ value: 'emitida_em', label: 'Emissão' }]}
      dateField="emitida_em"
      onDateFieldChange={vi.fn()}
      issueFrom="2026-01-01"
      issueTo="2026-01-31"
      onIssueFromChange={vi.fn()}
      onIssueToChange={vi.fn()}
      periodPreset="padrao"
      onPeriodPreset={vi.fn()}
      activeCount={0}
      onClear={vi.fn()}
      onApply={vi.fn()}
      facets={null}
      facetsLoading={false}
      facetsError={null}
      onRetryFacets={vi.fn()}
      capabilities={{}}
      tags={[]}
      canManageTags={false}
      onCreateTag={vi.fn()}
      onManageTags={vi.fn()}
    />,
  )
  return onChange
}

describe('FilterDrawer — mapeamento por campo', () => {
  it('NF-e natureza_operacao grava `natureza` (não cria chave paralela)', async () => {
    const onChange = renderDrawer(filterFieldsFor('nfe_recebida', 'recebida', false))
    const input = screen.getByLabelText('Natureza da operação')
    fireEvent.change(input, { target: { value: 'Venda' } })
    expect(onChange).toHaveBeenLastCalledWith({ natureza: 'Venda' })
  })

  it('NF-e renderiza CFOP e citada_como na taba correta', () => {
    renderDrawer(filterFieldsFor('nfe_recebida', 'citada', false))
    expect(screen.getByRole('button', { name: /CFOP/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Citada como/i })).toBeInTheDocument()
  })
})
