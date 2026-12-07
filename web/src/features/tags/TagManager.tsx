import { Loader2, Pencil, Plus, Search, Trash2 } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Button, Input, Modal, useToast } from '@/design-system'
import { formatDateTime, fmtDate } from './tagFormat'
import type { Tag } from '@/services/tags.service'
import { TagChip } from './TagChip'
import { useTagCrud } from './useTags'

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
  companyId: string
  tags: Tag[]
  onCreate: () => void
  onEdit: (tag: Tag) => void
}

type Ordem = 'nome' | 'uso'

/** Gerenciamento completo: busca, ordenação, status e exclusão com confirmação. */
export function TagManager({ open, onOpenChange, companyId, tags, onCreate, onEdit }: Props) {
  const toast = useToast()
  const CRUD = useTagCrud(companyId)
  const [busca, setBusca] = useState('')
  const [ordem, setOrdem] = useState<Ordem>('nome')
  const [confirmar, setConfirmar] = useState<string | null>(null)

  const linhas = useMemo(() => {
    const termo = busca.trim().toLocaleLowerCase()
    return tags
      .filter((t) => !termo || t.name.toLocaleLowerCase().includes(termo))
      .sort((a, b) => ordem === 'nome'
        ? a.name.localeCompare(b.name, 'pt-BR')
        : b.usageCount - a.usageCount || a.name.localeCompare(b.name, 'pt-BR'))
  }, [tags, busca, ordem])

  async function alternarStatus(tag: Tag) {
    try {
      await CRUD.alterarStatus.mutateAsync({ id: tag.id, status: tag.status === 'ativa' ? 'inativa' : 'ativa' })
      toast.success(tag.status === 'ativa' ? 'Etiqueta inativada' : 'Etiqueta reativada')
    } catch (e: unknown) {
      toast.error('Falha ao alterar status', e instanceof Error ? e.message : undefined)
    }
  }

  async function excluir(tag: Tag) {
    try {
      await CRUD.excluir.mutateAsync(tag.id)
      setConfirmar(null)
      toast.success('Etiqueta excluída', `${tag.usageCount} vínculo(s) removido(s).`)
    } catch (e: unknown) {
      toast.error('Falha ao excluir etiqueta', e instanceof Error ? e.message : undefined)
    }
  }

  return (
    <Modal open={open} onOpenChange={onOpenChange} title="Gerenciar etiquetas" size="lg"
      description="Inativar preserva os vínculos e impede novas aplicações. Excluir remove os vínculos das notas.">
      <div className="space-y-4">
        <div className="flex flex-wrap items-end gap-2">
          <div className="min-w-[180px] flex-1">
            <Input label="Buscar etiqueta" labelHidden icon={<Search className="h-4 w-4" />}
              value={busca} onChange={(e) => setBusca(e.target.value)} placeholder="Buscar por nome..." />
          </div>
          <select aria-label="Ordenar por" className="field h-10 rounded-sm px-2 text-sm"
            value={ordem} onChange={(e) => setOrdem(e.target.value as Ordem)}>
            <option value="nome">Ordenar: nome</option>
            <option value="uso">Ordenar: uso</option>
          </select>
          <Button onClick={onCreate}><Plus className="mr-2 h-4 w-4" />Nova etiqueta</Button>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b text-xs uppercase text-[var(--ink-muted)]">
              <tr>
                <th scope="col" className="py-2 pr-3">Etiqueta</th>
                <th scope="col" className="py-2 pr-3">Notas</th>
                <th scope="col" className="py-2 pr-3">Criada por / em</th>
                <th scope="col" className="py-2 pr-3">Status</th>
                <th scope="col" className="py-2 pr-3 text-right">Ações</th>
              </tr>
            </thead>
            <tbody>
              {linhas.map((tag) => (
                <tr key={tag.id} className="border-b last:border-0">
                  <td className="py-2 pr-3"><TagChip tag={tag} /></td>
                  <td className="py-2 pr-3 tabular-nums">{tag.usageCount}</td>
                  <td className="py-2 pr-3 text-xs text-[var(--ink-muted)]">
                    {tag.createdBy ? `${tag.createdBy.slice(0, 8)} · ` : ''}{fmtDate(tag.createdAt)}
                    {tag.updatedAt && tag.updatedAt !== tag.createdAt ? ` · alt. ${formatDateTime(tag.updatedAt)}` : ''}
                  </td>
                  <td className="py-2 pr-3">
                    <span className={`rounded-full px-2 py-0.5 text-[11px] ${tag.status === 'ativa' ? 'bg-success-soft text-success-fg' : 'bg-hover text-[var(--ink-muted)]'}`}>
                      {tag.status === 'ativa' ? 'Ativa' : 'Inativa'}
                    </span>
                  </td>
                  <td className="py-2 text-right">
                    <div className="flex flex-wrap justify-end gap-1">
                      <Button variant="ghost" size="sm" aria-label={`Editar ${tag.name}`} onClick={() => onEdit(tag)}>
                        <Pencil className="h-3.5 w-3.5" /><span className="sr-only">Editar</span>
                      </Button>
                      <Button variant="ghost" size="sm" disabled={CRUD.alterarStatus.isPending}
                        aria-label={`${tag.status === 'ativa' ? 'Inativar' : 'Reativar'} ${tag.name}`}
                        onClick={() => void alternarStatus(tag)}>
                        {CRUD.alterarStatus.isPending ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : tag.status === 'ativa' ? 'Inativar' : 'Reativar'}
                      </Button>
                      <Button variant="ghost" size="sm" aria-label={`Excluir ${tag.name}`} onClick={() => setConfirmar(tag.id)}>
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </div>
                    {confirmar === tag.id && (
                      <div role="alertdialog" aria-label={`Confirmar exclusão de ${tag.name}`}
                        className="mt-2 rounded-sm border border-danger p-2 text-left text-xs">
                        <p>Excluir <strong>{tag.name}</strong>? {tag.usageCount} nota(s) serão afetadas.</p>
                        <div className="mt-2 flex gap-2">
                          <Button size="sm" variant="ghost" onClick={() => setConfirmar(null)}>Cancelar</Button>
                          <Button size="sm" disabled={CRUD.excluir.isPending} onClick={() => void excluir(tag)}>
                            {CRUD.excluir.isPending && <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" />}
                            Excluir
                          </Button>
                        </div>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {linhas.length === 0 && <p className="py-6 text-center text-xs text-[var(--ink-muted)]">Nenhuma etiqueta encontrada.</p>}
        </div>
      </div>
    </Modal>
  )
}
