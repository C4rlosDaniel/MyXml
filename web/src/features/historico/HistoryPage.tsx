import { History } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Card, StatusBadge, Table, type Column } from '@/design-system'
import { useCompany } from '@/features/empresas/CompanyProvider'
import { formatDate } from '@/lib/masks'
import { cadastrosService, type RunRecord } from '@/services/cadastros.service'
import { tagsService, type TagEvent } from '@/services/tags.service'
import { formatDateTime } from '@/features/tags/tagFormat'
import type { NoteStatus } from '@/types'

const columns: Column<RunRecord>[] = [
  { key: 'period', header: 'Período', render: (row) => <span className="font-medium text-txt-primary">{row.period}</span> },
  { key: 'company', header: 'Empresa', render: (row) => row.company },
  { key: 'started', header: 'Início', render: (row) => <span className="tabular">{formatDate(row.startedAt, true)}</span> },
  { key: 'downloaded', header: 'Baixadas', render: (row) => <span className="tabular text-right">{row.downloaded}</span>, headerClassName: 'text-right', cellClassName: 'text-right' },
  { key: 'errors', header: 'Erros', render: (row) => <span className="tabular text-right">{row.errors}</span>, headerClassName: 'text-right', cellClassName: 'text-right' },
  {
    key: 'status',
    header: 'Situação',
    render: (row) => {
      const map: Record<string, NoteStatus> = {
        concluido: 'autorizada',
        com_erros: 'rejeitada',
        executando: 'enviada',
        falhou: 'rejeitada',
        interrompido: 'cancelada',
      }
      return <StatusBadge status={map[row.status] ?? 'rascunho'} />
    },
  },
  { key: 'user', header: 'Usuário', render: (row) => <span className="text-xs">{row.user}</span> },
]

const tagColumns: Column<TagEvent>[] = [
  { key: 'quando', header: 'Quando', render: (row) => <span className="tabular">{formatDateTime(row.created_at)}</span> },
  { key: 'acao', header: 'Ação', render: (row) => (
    <span className={row.action === 'aplicada' ? 'text-success-fg' : 'text-danger-fg'}>
      {row.action === 'aplicada' ? 'Aplicada' : 'Removida'}
    </span>
  ) },
  { key: 'etiqueta', header: 'Etiqueta', render: (row) => <span className="font-medium">{row.tag_name}</span> },
  { key: 'nota', header: 'Nota', render: (row) => <span className="font-mono text-xs" title={row.document_key}>{row.document_key.slice(0, 14)}…</span> },
  { key: 'ator', header: 'Usuário', render: (row) => <span className="text-xs">{row.actor_user_id?.slice(0, 8) ?? '—'}</span> },
]

export function HistoryPage() {
  const { selectedCompany, selectedCompanyId } = useCompany()
  const [runs, setRuns] = useState<RunRecord[]>([])
  const [loading, setLoading] = useState(true)
  const [eventos, setEventos] = useState<TagEvent[]>([])
  const [loadingEventos, setLoadingEventos] = useState(true)

  useEffect(() => {
    cadastrosService.listRuns().then((data) => {
      setRuns(data)
      setLoading(false)
    })
  }, [])

  useEffect(() => {
    if (!selectedCompanyId) { setEventos([]); setLoadingEventos(false); return }
    let ativo = true
    setLoadingEventos(true)
    tagsService.listEvents(selectedCompanyId).then((data) => {
      if (ativo) setEventos(data)
    }).catch(() => { if (ativo) setEventos([]) }).finally(() => { if (ativo) setLoadingEventos(false) })
    return () => { ativo = false }
  }, [selectedCompanyId])

  return (
    <div>
      <header className="mb-6 flex items-center gap-3">
        <span className="flex h-9 w-9 items-center justify-center rounded-sm bg-accent-soft text-primary-fg">
          <History className="h-4 w-4" />
        </span>
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-txt-primary">Histórico de Ações</h1>
          <p className="mt-1 text-sm text-txt-secondary">
            Ações e execuções de {selectedCompany?.nomeExibicao || selectedCompany?.razaoSocial || '—'}.
          </p>
        </div>
      </header>

      <Card className="p-4">
        <Table
          columns={columns}
          data={runs.filter((run) => run.companyId === selectedCompanyId)}
          isLoading={loading}
          rowKey={(row) => row.id}
          empty={<p className="py-10 text-center text-sm text-txt-muted">Nenhuma execução registrada para esta empresa.</p>}
        />
      </Card>

      <Card className="p-4">
        <h2 className="mb-3 text-lg font-semibold text-txt-primary">Etiquetas aplicadas/removidas</h2>
        <Table
          columns={tagColumns}
          data={eventos}
          isLoading={loadingEventos}
          rowKey={(row) => row.id}
          empty={<p className="py-6 text-center text-sm text-txt-muted">Nenhuma alteração de etiqueta registrada.</p>}
        />
      </Card>
    </div>
  )
}
