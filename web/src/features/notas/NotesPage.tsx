import { Download, FileSearch, Search, Tag as TagIcon, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Button, Card, Modal, StatusBadge, Table, useToast, type Column } from '@/design-system'
import { useAuth } from '@/features/auth/AuthProvider'
import { useCompany } from '@/features/empresas/CompanyProvider'
import { formatChaveNfe, formatCurrency, formatDate } from '@/lib/masks'
import { documentsService, type DocumentItem } from '@/services/documents.service'
import { nfeEmitidasService } from '@/services/nfeEmitidas.service'
import { nfeService } from '@/services/nfe.service'
import { notesService } from '@/services/notes.service'
import { tagsService, type DocumentType, type Tag } from '@/services/tags.service'

const typeOptions: { value: '' | DocumentType; label: string }[] = [
  { value: '', label: 'Todos os tipos' },
  { value: 'nfce', label: 'NFC-e' },
  { value: 'nfe_recebida', label: 'NF-e recebida' },
  { value: 'nfe_emitida', label: 'NF-e emitida' },
  { value: 'nfse', label: 'NFS-e' },
]

const statusOptions = [
  { value: '', label: 'Todos os status' },
  { value: 'autorizada', label: 'Autorizada' },
  { value: 'cancelada', label: 'Cancelada' },
  { value: 'denegada', label: 'Denegada' },
  { value: 'substituida', label: 'Substituída' },
]

const sortOptions = [
  { value: 'issue_desc', label: 'Mais recentes' },
  { value: 'issue_asc', label: 'Mais antigas' },
]

const PAGE_SIZE_OPTIONS = [15, 30, 50] as const
const selectClass = 'field h-10 rounded-sm px-3 text-sm text-txt-primary focus:border-accent focus:ring-2 focus:ring-accent focus:outline-none'

function tagStyle(color: string | null) {
  return color ? { borderColor: color, color } : undefined
}

export function NotesPage() {
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const { success, error: showError, info } = useToast()
  const { profile } = useAuth()
  const { selectedCompany, selectedCompanyId } = useCompany()
  const canManageTags = profile?.role === 'admin' || profile?.role === 'gestor'

  const [items, setItems] = useState<DocumentItem[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(false)
  const [q, setQ] = useState(searchParams.get('q') ?? '')
  const [tipo, setTipo] = useState<'' | DocumentType>((searchParams.get('tipo') as DocumentType | '') ?? '')
  const [status, setStatus] = useState(searchParams.get('status') ?? '')
  const [issueFrom, setIssueFrom] = useState(searchParams.get('from') ?? '')
  const [issueTo, setIssueTo] = useState(searchParams.get('to') ?? '')
  const [sort, setSort] = useState<'issue_desc' | 'issue_asc'>((searchParams.get('sort') as any) === 'issue_asc' ? 'issue_asc' : 'issue_desc')
  const [page, setPage] = useState(Number(searchParams.get('page') || '1') || 1)
  const [pageSize, setPageSize] = useState<number>(Number(searchParams.get('page_size') || '15') || 15)
  const [dateField, setDateField] = useState<'emitida_em' | 'created_at'>((searchParams.get('date_field') as any) === 'created_at' ? 'created_at' : 'emitida_em')
  const [tagFilter, setTagFilter] = useState(searchParams.get('tag') ?? '')

  const [tags, setTags] = useState<Tag[]>([])
  const [selectedRows, setSelectedRows] = useState<Set<string>>(new Set())

  const [tagModalDoc, setTagModalDoc] = useState<DocumentItem | null>(null)
  const [docTags, setDocTags] = useState<Tag[]>([])
  const [tagManagerOpen, setTagManagerOpen] = useState(false)
  const [newTagName, setNewTagName] = useState('')
  const [newTagColor, setNewTagColor] = useState('#F26522')
  const [bulkTagId, setBulkTagId] = useState('')
  const [zipping, setZipping] = useState(false)
  const [tagBusy, setTagBusy] = useState(false)
  const [downloadingId, setDownloadingId] = useState<string | null>(null)
  const [danfeLoadingId, setDanfeLoadingId] = useState<string | null>(null)

  const carregarTags = () => {
    if (!selectedCompanyId) { setTags([]); return }
    tagsService.list(selectedCompanyId).then(setTags).catch(() => setTags([]))
  }

  useEffect(() => { carregarTags() }, [selectedCompanyId])
  useEffect(() => {
    const p = new URLSearchParams()
    if (q) p.set('q', q)
    if (tipo) p.set('tipo', tipo)
    if (status) p.set('status', status)
    if (tagFilter) p.set('tag', tagFilter)
    if (dateField !== 'emitida_em') p.set('date_field', dateField)
    if (issueFrom) p.set('from', issueFrom)
    if (issueTo) p.set('to', issueTo)
    if (sort !== 'issue_desc') p.set('sort', sort)
    if (page !== 1) p.set('page', String(page))
    if (pageSize !== 15) p.set('page_size', String(pageSize))
    setSearchParams(p, { replace: true })
  }, [q, tipo, status, tagFilter, issueFrom, issueTo, sort, page, pageSize, setSearchParams])


  const carregar = async () => {
    if (!selectedCompanyId) { setItems([]); setTotal(0); return }
    setLoading(true)
    try {
      const res = await documentsService.list({
        companyId: selectedCompanyId,
        types: tipo ? [tipo] : undefined,
        tagIds: tagFilter ? [tagFilter] : undefined,
        issueFrom: issueFrom || undefined,
        issueTo: issueTo || undefined,
        status: status ? [status] : undefined,
        q: q.trim() || undefined,
        dateField,
        page,
        pageSize,
        sort,
      })
      setItems(res.items)
      setTotal(res.total)
    } catch (err) {
      showError('Não foi possível carregar o histórico', err instanceof Error ? err.message : undefined)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { void carregar() }, [selectedCompanyId, tipo, status, issueFrom, issueTo, sort, page, pageSize, tagFilter, q, dateField])

  useEffect(() => {
    if (!tagModalDoc || !selectedCompanyId) { setDocTags([]); return }
    tagsService.listForDocument(selectedCompanyId, tagModalDoc.documentType, tagModalDoc.chave)
      .then(setDocTags).catch(() => setDocTags([]))
  }, [tagModalDoc, selectedCompanyId])

  const pageCount = Math.max(1, Math.ceil(total / pageSize))
  const currentPage = Math.min(page, pageCount)

  const clearFilters = () => {
    setQ(''); setTipo(''); setStatus(''); setIssueFrom(''); setIssueTo(''); setSort('issue_desc')
    setTagFilter(''); setDateField('emitida_em'); setPageSize(15); setPage(1)
  }

  const toggleRow = (key: string) => {
    setSelectedRows((cur) => {
      const next = new Set(cur)
      if (next.has(key)) next.delete(key); else next.add(key)
      return next
    })
  }

  const rowKey = (row: DocumentItem) => `${row.documentType}:${row.chave || row.id}`

  const togglePage = () => {
    const all = items.length > 0 && items.every((r) => selectedRows.has(rowKey(r)))
    setSelectedRows((cur) => {
      const next = new Set(cur)
      for (const r of items) { const k = rowKey(r); if (all) next.delete(k); else next.add(k) }
      return next
    })
  }

  const baixarXml = async (row: DocumentItem) => {
    setDownloadingId(row.id)
    try {
      if (row.documentType === 'nfce') await notesService.downloadXml(row.id)
      else if (row.documentType === 'nfe_emitida') await nfeEmitidasService.downloadXml(row.id)
      else if (row.documentType === 'nfe_recebida') await nfeService.downloadXml(row.id)
      else { info('Download de XML para NFS-e estará disponível em breve.'); return }
      success('XML baixado!', 'Enviado para a pasta Downloads.')
    } catch (err) {
      showError('Não foi possível baixar o XML', err instanceof Error ? err.message : undefined)
    } finally { setDownloadingId(null) }
  }

  const abrirDanfe = async (row: DocumentItem) => {
    if (row.documentType !== 'nfe_emitida') { info('DANFE disponível apenas para NF-e emitida nesta fase.'); return }
    setDanfeLoadingId(row.id)
    try {
      await nfeEmitidasService.openDanfe(row.id)
    } catch (err) {
      showError('Não foi possível abrir o DANFE', err instanceof Error ? err.message : undefined)
    } finally { setDanfeLoadingId(null) }
  }

  const criarTag = async () => {
    if (!selectedCompanyId || !newTagName.trim()) return
    try {
      await tagsService.create(selectedCompanyId, newTagName.trim(), newTagColor)
      setNewTagName('')
      carregarTags()
      success('Etiqueta criada!')
    } catch (err) { showError('Não foi possível criar a etiqueta', err instanceof Error ? err.message : undefined) }
  }

  const excluirTag = async (id: string) => {
    try { await tagsService.remove(id); carregarTags(); setDocTags((p) => p.filter((t) => t.id !== id)); success('Etiqueta excluída.') }
    catch (err) { showError('Não foi possível excluir a etiqueta', err instanceof Error ? err.message : undefined) }
  }

  const alternarTagDoc = async (tagId: string) => {
    if (!selectedCompanyId || !tagModalDoc) return
    const aplicada = docTags.some((t) => t.id === tagId)
    try {
      if (aplicada) {
        await tagsService.unapply(selectedCompanyId, tagModalDoc.documentType, tagModalDoc.chave, [tagId])
        setDocTags((p) => p.filter((t) => t.id !== tagId))
      } else {
        await tagsService.apply(selectedCompanyId, tagModalDoc.documentType, tagModalDoc.chave, [tagId])
        const tag = tags.find((t) => t.id === tagId)
        if (tag) setDocTags((p) => [...p, tag])
      }
      void carregar()
    } catch (err) { showError('Não foi possível atualizar a etiqueta', err instanceof Error ? err.message : undefined) }
  }

  const baixarZipSelecionados = async () => {
    if (!selectedCompanyId) { showError('Selecione uma empresa.'); return }
    if (selectedRows.size === 0) { info('Selecione ao menos uma nota para baixar o ZIP.'); return }
    const selectedItems = items.filter((it) => selectedRows.has(rowKey(it)))
    if (selectedItems.length > 250) { showError('Limite excedido', 'Selecione no máximo 250 notas por ZIP.'); return }
    setZipping(true)
    try {
      await documentsService.downloadZip(selectedCompanyId, selectedItems.map((it) => ({ document_type: it.documentType, document_key: it.chave })))
      success('ZIP gerado!', 'Os XMLs disponíveis foram enviados para a pasta Downloads.')
    } catch (err) { showError('Não foi possível gerar o ZIP', err instanceof Error ? err.message : undefined) }
    finally { setZipping(false) }
  }

  const aplicarLote = async (action: 'apply' | 'remove') => {
    if (!selectedCompanyId) { showError('Selecione uma empresa.'); return }
    if (selectedRows.size === 0) { info('Selecione ao menos uma nota.'); return }
    if (!bulkTagId) { info('Escolha uma etiqueta para aplicar/remover.'); return }
    const selectedItems = items.filter((it) => selectedRows.has(rowKey(it)))
    setTagBusy(true)
    try {
      await tagsService.bulk(
        selectedCompanyId,
        selectedItems.map((it) => ({ document_type: it.documentType, document_key: it.chave })),
        [bulkTagId],
        action,
      )
      success(action === 'apply' ? 'Etiqueta aplicada em lote.' : 'Etiqueta removida em lote.')
      setSelectedRows(new Set())
      void carregar()
    } catch (err) { showError('Falha na ação em lote', err instanceof Error ? err.message : undefined) }
    finally { setTagBusy(false) }
  }

  const columns: Column<DocumentItem>[] = [
    {
      key: 'sel',
      header: 'Selecionar',
      headerRender: () => (
        <input type="checkbox" aria-label="Selecionar página" checked={items.length > 0 && items.every((r) => selectedRows.has(rowKey(r)))} onChange={togglePage} className="h-4 w-4 accent-[var(--primary)]" />
      ),
      render: (row) => (
        <input type="checkbox" aria-label={`Selecionar ${row.numero || row.chave}`} checked={selectedRows.has(rowKey(row))} onChange={() => toggleRow(rowKey(row))} className="h-4 w-4 accent-[var(--primary)]" />
      ),
      headerClassName: 'w-10', cellClassName: 'w-10',
    },
    { key: 'tipo', header: 'Tipo', render: (row) => <span className="text-xs font-medium text-txt-secondary">{row.tipoLabel}</span> },
    {
      key: 'numero', header: 'Número / Série', render: (row) => (
        <div>
          <p className="tabular font-medium text-txt-primary">Nº {row.numero || '—'}</p>
          <p className="font-mono text-xs text-txt-muted">Série {row.serie || '—'}</p>
        </div>
      )
    },
    { key: 'chave', header: 'Chave', render: (row) => <span className="font-mono text-xs tabular text-txt-muted">{formatChaveNfe(row.chave)}</span> },
    { key: 'emissao', header: 'Emissão', render: (row) => <span className="tabular">{row.emitidaEm ? formatDate(row.emitidaEm, true) : '—'}</span> },
    { key: 'valor', header: 'Valor', render: (row) => <span className="tabular text-right font-medium">{formatCurrency(row.valor)}</span>, headerClassName: 'text-right', cellClassName: 'text-right' },
    { key: 'status', header: 'Situação', render: (row) => <StatusBadge status={row.situacao as any} /> },
    {
      key: 'tags', header: 'Etiquetas', render: (row) => (
        <div className="flex flex-wrap gap-1">
          {(row.tags || []).slice(0, 3).map((t) => (
            <span key={t.id} className="rounded-full border px-2 py-0.5 text-[11px]" style={tagStyle(t.color)}>{t.name}</span>
          ))}
          {(row.tags || []).length > 3 && <span className="text-[11px] text-txt-muted">+{row.tags.length - 3}</span>}
        </div>
      )
    },
    {
      key: 'acoes', header: '', render: (row) => (
        <div className="flex flex-wrap gap-1">
          <Button variant="ghost" size="sm" onClick={() => setTagModalDoc(row)} aria-label="Etiquetas" title="Etiquetas"><TagIcon className="h-4 w-4" /></Button>
          {row.documentType === 'nfe_emitida' && (
            <Button variant="ghost" size="sm" loading={danfeLoadingId === row.id} onClick={() => void abrirDanfe(row)} aria-label="Abrir DANFE">DANFE</Button>
          )}
          <Button variant="ghost" size="sm" loading={downloadingId === row.id} onClick={() => void baixarXml(row)} aria-label="Baixar XML" title="Baixar XML"><Download className="h-4 w-4" /></Button>
        </div>
      )
    },
  ]

  return (
    <div>
      <header className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-txt-primary">Histórico das Notas</h1>
          <p className="mt-1 text-sm text-txt-secondary">
            Notas de {selectedCompany?.nomeExibicao || selectedCompany?.razaoSocial || '—'} — {total} resultado(s).
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="secondary" onClick={() => setTagManagerOpen(true)}><TagIcon className="h-4 w-4" /> Etiquetas</Button>
          <Button onClick={() => navigate('/baixar')}><Download className="h-4 w-4" /> Baixar notas</Button>
        </div>
      </header>

      <Card className="mb-4 p-4">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative min-w-[220px] flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-txt-muted" />
            <input type="search" value={q} onChange={(e) => { setQ(e.target.value); setPage(1) }} placeholder="Buscar por chave, número, emitente ou destinatário" aria-label="Buscar" className="field h-10 w-full pl-9 pr-3 text-sm focus:border-accent focus:ring-2 focus:ring-accent focus:outline-none" />
          </div>
          <select aria-label="Tipo" className={selectClass} value={tipo} onChange={(e) => { setTipo(e.target.value as '' | DocumentType); setPage(1) }}>
            {typeOptions.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
          <select aria-label="Status" className={selectClass} value={status} onChange={(e) => { setStatus(e.target.value); setPage(1) }}>
            {statusOptions.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
          <select aria-label="Etiqueta" className={selectClass} value={tagFilter} onChange={(e) => { setTagFilter(e.target.value); setPage(1) }}>
            <option value="">Etiqueta (todas)</option>
            {tags.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
          </select>
          <select aria-label="Tipo de data" className={selectClass} value={dateField} onChange={(e) => { setDateField(e.target.value as 'emitida_em' | 'created_at'); setPage(1) }}>
            <option value="emitida_em">Data de emissão</option>
            <option value="created_at">Data de download (sistema)</option>
          </select>
          <input type="date" aria-label="Data inicial" className={selectClass} value={issueFrom} onChange={(e) => { setIssueFrom(e.target.value); setPage(1) }} />
          <input type="date" aria-label="Data final" className={selectClass} value={issueTo} onChange={(e) => { setIssueTo(e.target.value); setPage(1) }} />
          <select aria-label="Ordenar" className={selectClass} value={sort} onChange={(e) => setSort(e.target.value as 'issue_desc' | 'issue_asc')}>
            {sortOptions.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
          <select aria-label="Itens por página" className={selectClass} value={pageSize} onChange={(e) => { setPageSize(Number(e.target.value)); setPage(1) }}>
            {PAGE_SIZE_OPTIONS.map((s) => <option key={s} value={s}>{s} por página</option>)}
          </select>
          {(q || tipo || status || issueFrom || issueTo || tagFilter || sort !== 'issue_desc' || pageSize !== 15 || dateField !== 'emitida_em') && (
            <Button variant="ghost" size="sm" onClick={clearFilters}><X className="h-4 w-4" /> Limpar</Button>
          )}
        </div>

        {selectedRows.size > 0 && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-sm border border-accent-border bg-accent-soft px-3 py-2">
            <span className="text-sm font-medium text-primary-fg">{selectedRows.size} nota(s) selecionada(s)</span>
            <div className="flex flex-wrap items-center gap-2">
              <select aria-label="Etiqueta para lote" className={selectClass} value={bulkTagId} onChange={(e) => setBulkTagId(e.target.value)}>
                <option value="">Escolha a etiqueta</option>
                {tags.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
              </select>
              <Button size="sm" variant="secondary" loading={tagBusy} disabled={!bulkTagId || selectedRows.size===0} onClick={() => void aplicarLote('apply')}>Aplicar etiqueta</Button>
              <Button size="sm" variant="ghost" loading={tagBusy} disabled={!bulkTagId || selectedRows.size===0} onClick={() => void aplicarLote('remove')}>Remover etiqueta</Button>
              <Button size="sm" variant="secondary" loading={zipping} loadingText="Gerando ZIP..." disabled={selectedRows.size===0} onClick={() => void baixarZipSelecionados()}>Baixar XMLs (ZIP)</Button>
              <Button size="sm" variant="ghost" disabled={zipping || tagBusy} onClick={() => setSelectedRows(new Set())}>Limpar seleção</Button>
            </div>
          </div>
        )}
      </Card>

      <Table
        columns={columns}
        data={items}
        isLoading={loading}
        rowKey={(row) => rowKey(row)}
        empty={
          <Card className="flex flex-col items-center px-6 py-14 text-center">
            <div className="flex h-14 w-14 items-center justify-center rounded-full bg-subtle text-txt-muted"><FileSearch className="h-6 w-6" /></div>
            <p className="mt-4 text-sm font-semibold text-txt-primary">Nenhuma nota encontrada</p>
            <p className="mt-1 max-w-sm text-sm text-txt-secondary">Ajuste os filtros ou o período para ver resultados.</p>
            <Button variant="secondary" size="sm" className="mt-5" onClick={clearFilters}>Limpar filtros</Button>
          </Card>
        }
      />

      <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
        <p className="text-xs text-txt-muted">{total === 0 ? 'Nenhum resultado' : `Exibindo ${(currentPage - 1) * pageSize + 1}–${Math.min(currentPage * pageSize, total)} de ${total}`}</p>
        <div className="flex items-center gap-2">
          <Button variant="secondary" size="sm" disabled={currentPage === 1} onClick={() => setPage((v) => Math.max(1, v - 1))}>Anterior</Button>
          <span className="tabular text-sm text-txt-secondary">{currentPage} / {pageCount}</span>
          <Button variant="secondary" size="sm" disabled={currentPage === pageCount} onClick={() => setPage((v) => Math.min(pageCount, v + 1))}>Próxima</Button>
        </div>
      </div>

      <Modal
        open={tagManagerOpen}
        onOpenChange={setTagManagerOpen}
        title="Etiquetas"
        description={
          canManageTags
            ? 'Crie etiquetas por empresa e use no histórico das notas.'
            : 'Selecione as etiquetas que deseja aplicar às notas.'
        }
        size="md"
        footer={<Button variant="secondary" onClick={() => setTagManagerOpen(false)}>Fechar</Button>}
      >
        <div className="space-y-4">
          {canManageTags && (
            <div className="flex flex-wrap gap-2">
              <input aria-label="Nome da etiqueta" className="field h-10 min-w-[180px] flex-1 px-3 text-sm" placeholder="Nome da etiqueta (ex.: Bar)" value={newTagName} onChange={(e) => setNewTagName(e.target.value)} />
              <input aria-label="Cor da etiqueta" type="color" value={newTagColor} onChange={(e) => setNewTagColor(e.target.value)} className="h-10 w-12 rounded-sm border border-line bg-transparent p-1" />
              <Button onClick={() => void criarTag()} disabled={!selectedCompanyId || !newTagName.trim()}>Criar</Button>
            </div>
          )}
          <div className="space-y-2">
            {tags.length === 0 ? <p className="text-sm text-txt-muted">Nenhuma etiqueta criada.</p> : tags.map((tag) => (
              <div key={tag.id} className="flex items-center justify-between gap-3 rounded-sm border border-line px-3 py-2">
                <div className="flex items-center gap-2"><span className="h-3 w-3 rounded-full" style={{ backgroundColor: tag.color ?? 'var(--accent)' }} /><span className="text-sm text-txt-primary">{tag.name}</span></div>
                {canManageTags && (
                  <Button variant="ghost" size="sm" onClick={() => void excluirTag(tag.id)}>Excluir</Button>
                )}
              </div>
            ))}
          </div>
        </div>
      </Modal>

      <Modal open={tagModalDoc !== null} onOpenChange={(open) => !open && setTagModalDoc(null)} title="Etiquetas da nota" description={tagModalDoc ? `${tagModalDoc.tipoLabel} • ${tagModalDoc.numero || tagModalDoc.chave}` : ''} size="md" footer={<Button variant="secondary" onClick={() => setTagModalDoc(null)}>Fechar</Button>}>
        {tagModalDoc && (
          <div className="space-y-3">
            <p className="font-mono text-xs text-txt-muted break-all">{formatChaveNfe(tagModalDoc.chave)}</p>
            <div className="flex flex-wrap gap-2">
              {tags.length === 0 ? <p className="text-sm text-txt-muted">Crie etiquetas primeiro.</p> : tags.map((tag) => {
                const aplicada = docTags.some((t) => t.id === tag.id)
                return (
                  <button key={tag.id} type="button" onClick={() => void alternarTagDoc(tag.id)} className={`rounded-full border px-3 py-1 text-xs ${aplicada ? 'bg-accent-soft border-accent-border text-primary-fg' : 'border-line text-txt-secondary hover:bg-hover'}`}>
                    {aplicada ? '✓ ' : '+ '}{tag.name}
                  </button>
                )
              })}
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}
