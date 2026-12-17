import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import type { ComponentProps } from 'react'
import type { SyncHealth, SyncHealthItem } from '@/services/sync.service'
import { SyncHealthPanel } from './SyncHealthPanel'

const okItem: SyncHealthItem = {
  document_type: 'nfe_recebida',
  enabled: true,
  status: 'ok',
  last_attempt_at: '2026-12-17T11:01:00+00:00',
  last_success_at: '2026-12-17T11:05:00+00:00',
  last_job_status: 'completed',
  last_error: null,
  recommended_action: null,
  throttle: {
    paused: false,
    blocked: false,
    next_allowed_at: null,
    last_cstat: null,
    consecutive_656: 0,
  },
}

const blockedItem: SyncHealthItem = {
  document_type: 'nfce',
  enabled: true,
  status: 'warning',
  last_attempt_at: '2026-12-17T11:40:00+00:00',
  last_success_at: null,
  last_job_status: 'failed',
  last_error: {
    code: 'sefaz_656',
    message: 'A SEFAZ bloqueou temporariamente a consulta (código 656).',
    technical: 'SEFAZ bloqueada por throttle: 656 consumo indevido',
    severity: 'warning',
    document_type: 'nfce',
  },
  recommended_action: {
    code: 'sefaz_656',
    severity: 'warning',
    title: 'Aguarde a liberação da SEFAZ',
    description: 'O sistema tentará novamente no próximo ciclo.',
  },
  throttle: {
    paused: true,
    blocked: true,
    next_allowed_at: '2026-12-17T13:00:00+00:00',
    last_cstat: '656',
    consecutive_656: 3,
  },
}

const health: SyncHealth = {
  company_id: 'co-1',
  generated_at: '2026-12-17T12:00:00+00:00',
  can_authorize: true,
  summary: {
    enabled: true,
    status: 'warning',
    next_run_at: '2026-12-17T13:00:00+00:00',
    next_type: 'nfce',
    next_type_index: 1,
    active_type_count: 2,
    last_cycle_completed_at: '2026-12-17T06:00:00+00:00',
    manifestacao_ciencia_auto: true,
    last_attempt_at: '2026-12-17T11:40:00+00:00',
    last_success_at: '2026-12-17T11:05:00+00:00',
    last_error: blockedItem.last_error,
    recommended_action: blockedItem.recommended_action,
    certificate: {
      cadastrado: true,
      status: 'valido',
      valido_ate: '2027-02-01T12:00:00+00:00',
      dias_restantes: 46,
      label: 'Válido',
      message: 'Válido até 01/02/2027.',
    },
    counts: { ok: 1, warning: 1, error: 0, running: 0, idle: 0, disabled: 0 },
    overdue: false,
  },
  items: [okItem, blockedItem],
}

function renderPanel(overrides: Partial<ComponentProps<typeof SyncHealthPanel>> = {}) {
  const props: ComponentProps<typeof SyncHealthPanel> = {
    health,
    loading: false,
    error: null,
    onRefresh: vi.fn(),
    companyName: 'Empresa Teste',
    ...overrides,
  }
  return { props, ...render(<SyncHealthPanel {...props} />) }
}

describe('SyncHealthPanel', () => {
  it('mostra última tentativa, último sucesso, erro amigável e próxima ação por tipo', () => {
    renderPanel()

    expect(screen.getByText(/Empresa Teste/)).toBeInTheDocument()
    expect(screen.getByText('Status geral')).toBeInTheDocument()
    expect(screen.getAllByText('Válido').length).toBeGreaterThan(0)

    const nfe = screen.getByRole('article', { name: 'Saúde de NF-e recebida' })
    expect(nfe).toHaveTextContent('Última tentativa')
    expect(nfe).toHaveTextContent('Último sucesso')
    expect(nfe).toHaveTextContent('Saudável')

    const nfce = screen.getByRole('article', { name: 'Saúde de NFC-e' })
    expect(nfce).toHaveTextContent('Último erro: A SEFAZ bloqueou temporariamente a consulta (código 656).')
    expect(nfce).toHaveTextContent('Detalhe técnico: SEFAZ bloqueada por throttle')
    expect(nfce).toHaveTextContent('Próxima ação: Aguarde a liberação da SEFAZ')
    expect(nfce).toHaveTextContent('Nunca')
    expect(nfce).toHaveTextContent('3 bloqueio(s) 656 consecutivo(s)')

    expect(screen.getByText(/Próxima ação recomendada: Aguarde a liberação da SEFAZ/)).toBeInTheDocument()
    expect(screen.getByText(/2 de 2 · NFC-e/)).toBeInTheDocument()
  })

  it('exibe mensagem orientativa quando não há certificado cadastrado', () => {
    const noCertificate: SyncHealth = {
      ...health,
      summary: {
        ...health.summary,
        status: 'error',
        certificate: {
          cadastrado: false,
          status: 'ausente',
          valido_ate: null,
          dias_restantes: null,
          label: 'Não cadastrado',
          message: 'Nenhum certificado digital cadastrado para esta empresa.',
        },
        recommended_action: {
          code: 'certificado_ausente',
          severity: 'error',
          title: 'Cadastre um certificado digital',
          description: 'A busca automática precisa de um certificado A1 válido.',
        },
      },
    }
    renderPanel({ health: noCertificate })

    expect(screen.getAllByText('Não cadastrado').length).toBeGreaterThan(0)
    expect(screen.getByText(/Próxima ação recomendada: Cadastre um certificado digital/)).toBeInTheDocument()
    expect(screen.getByText('Nenhum certificado digital cadastrado para esta empresa.')).toBeInTheDocument()
  })

  it('mostra carregamento e erro de carregamento com ação de atualizar', async () => {
    const onRefresh = vi.fn()
    const { rerender, props } = renderPanel({ health: null, loading: true, onRefresh })
    expect(screen.getByText('Carregando saúde da busca automática...')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Atualizar saúde da busca automática' })).toBeDisabled()

    rerender(
      <SyncHealthPanel
        {...props}
        health={null}
        loading={false}
        error="Falha de rede"
        onRefresh={onRefresh}
      />,
    )
    expect(screen.getByRole('alert')).toHaveTextContent('Não foi possível carregar a saúde da busca automática.')
    expect(screen.getByRole('alert')).toHaveTextContent('Falha de rede')

    await userEvent.click(screen.getByRole('button', { name: 'Atualizar saúde da busca automática' }))
    expect(onRefresh).toHaveBeenCalledTimes(1)
  })

  it('permite trocar a empresa pelo seletor quando fornecido', async () => {
    const onRefresh = vi.fn()
    renderPanel({
      onRefresh,
      companySelector: (
        <select aria-label="Empresa do painel de saúde" defaultValue="co-1">
          <option value="co-1">Empresa Teste</option>
        </select>
      ),
    })

    expect(screen.getByLabelText('Empresa do painel de saúde')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Atualizar saúde da busca automática' }))
    expect(onRefresh).toHaveBeenCalledTimes(1)
  })
})
