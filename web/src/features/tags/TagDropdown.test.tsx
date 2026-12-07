import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import type { ComponentProps } from 'react'
import type { Tag } from '@/services/tags.service'
import { TagDropdown } from './TagDropdown'

const tags: Tag[] = [
  { id: 't1', companyId: 'co', name: 'BAR', color: '#ef4444', status: 'ativa', usageCount: 3, createdAt: '' },
  { id: 't2', companyId: 'co', name: 'Loja', color: '#3b82f6', status: 'ativa', usageCount: 1, createdAt: '' },
]

function renderDropdown(overrides: Partial<ComponentProps<typeof TagDropdown>> = {}) {
  const props: ComponentProps<typeof TagDropdown> = {
    open: true,
    onOpenChange: vi.fn(),
    tags,
    loading: false,
    docs: [{ tags: [tags[0]] }, { tags: [] }],
    selectionCount: 2,
    canManage: true,
    applying: false,
    payloadBase: { total: 2 },
    onApply: vi.fn().mockResolvedValue({ async: false }),
    onManage: vi.fn(),
    onCreate: vi.fn(),
    ...overrides,
  }
  return { props, ...render(<TagDropdown {...props} />) }
}

describe('TagDropdown', () => {
  it('mostra a contagem e os três estados das etiquetas', async () => {
    renderDropdown()
    expect(await screen.findByText('2 notas selecionadas')).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: 'BAR, marcada em algumas' })).toHaveAttribute('aria-checked', 'mixed')
    expect(screen.getByRole('checkbox', { name: 'Loja, não marcada' })).toHaveAttribute('aria-checked', 'false')
    expect(screen.getByRole('checkbox', { name: 'BAR, marcada em algumas' })).toHaveTextContent('3')
  })

  it('desabilita o botão quando não há notas selecionadas', () => {
    renderDropdown({ selectionCount: 0, open: false })
    expect(screen.getByRole('button', { name: 'Etiquetas' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Etiquetas' })).toHaveAttribute('title', 'Selecione ao menos uma nota')
  })

  it('busca etiquetas e oferece criar o termo quando não encontra', async () => {
    const onCreate = vi.fn()
    renderDropdown({ onCreate })
    await userEvent.type(screen.getByLabelText('Buscar etiqueta'), 'xyz')
    expect(await screen.findByText('Nenhuma etiqueta encontrada.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Criar “xyz”' }))
    expect(onCreate).toHaveBeenCalledWith('xyz')
  })

  it('Aplicar começa desabilitado e cita nome/quantidade após marcar', async () => {
    const onApply = vi.fn().mockResolvedValue({ async: false })
    renderDropdown({ onApply })
    expect(screen.getByRole('button', { name: 'Aplicar alterações a 2 notas' })).toBeDisabled()
    await userEvent.click(screen.getByRole('checkbox', { name: 'Loja, não marcada' }))
    const aplicar = screen.getByRole('button', { name: 'Aplicar Loja a 2 notas' })
    expect(aplicar).toBeEnabled()
    await userEvent.click(aplicar)
    await waitFor(() => expect(onApply).toHaveBeenCalledWith(['t2'], []))
  })

  it('navega com setas e alterna com Enter', async () => {
    const onApply = vi.fn().mockResolvedValue({ async: false })
    renderDropdown({ onApply })
    screen.getByLabelText('Buscar etiqueta').focus()
    await userEvent.keyboard('{ArrowDown}{ArrowDown}{Enter}')
    expect(screen.getByRole('checkbox', { name: 'Loja, marcada em todas' })).toHaveAttribute('aria-checked', 'true')
  })

  it('Cancelar limpa as mudanças pendentes', async () => {
    const onOpenChange = vi.fn()
    renderDropdown({ onOpenChange })
    await userEvent.click(screen.getByRole('checkbox', { name: 'Loja, não marcada' }))
    expect(screen.getByRole('button', { name: 'Aplicar Loja a 2 notas' })).toBeEnabled()
    await userEvent.click(screen.getByRole('button', { name: 'Cancelar' }))
    expect(onOpenChange).toHaveBeenCalledWith(false)
  })
})
