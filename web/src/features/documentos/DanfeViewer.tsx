import * as Dialog from '@radix-ui/react-dialog'
import {
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Copy,
  Download,
  ExternalLink,
  FileText,
  Minus,
  Plus,
  Printer,
  RefreshCw,
  X,
  XCircle,
} from 'lucide-react'
import { useCallback, useEffect, useMemo, useState, type CSSProperties, type ReactNode } from 'react'
import { Button, useToast } from '@/design-system'
import { useCompany } from '@/features/empresas/CompanyProvider'
import { danfeService, type DanfeDados, type DanfeTipo } from '@/services/danfe.service'

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
  documentType: DanfeTipo
  documentKey: string
}

const money = (value?: string): string => {
  if (value === undefined || value === null || String(value).trim() === '') return '—'
  const number = Number(String(value).replace(',', '.'))
  return Number.isFinite(number) ? number.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' }) : '—'
}

const number = (value?: string): string => {
  if (value === undefined || value === null || String(value).trim() === '') return '—'
  const parsed = Number(String(value).replace(',', '.'))
  return Number.isFinite(parsed) ? parsed.toLocaleString('pt-BR', { maximumFractionDigits: 4 }) : String(value)
}

const dateTime = (value?: string | null): string => {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat('pt-BR', {
    timeZone: 'America/Sao_Paulo',
    dateStyle: 'short',
    timeStyle: 'medium',
  }).format(date)
}

const dateOnly = (value?: string): string => value ? dateTime(value).slice(0, 10) : '—'

const keyFormat = (value?: string): string => {
  const key = String(value || '').replace(/\D/g, '')
  return key ? key.match(/.{1,4}/g)?.join(' ') || key : '—'
}

const docFormat = (value?: string): string => {
  const digits = String(value || '').replace(/\D/g, '')
  if (digits.length === 14) return `${digits.slice(0, 2)}.${digits.slice(2, 5)}.${digits.slice(5, 8)}/${digits.slice(8, 12)}-${digits.slice(12)}`
  if (digits.length === 11) return `${digits.slice(0, 3)}.${digits.slice(3, 6)}.${digits.slice(6, 9)}-${digits.slice(9)}`
  return value || '—'
}

function valueOf(value: unknown): string {
  if (typeof value === 'string') return value
  if (!value || typeof value !== 'object') return ''
  const record = value as Record<string, unknown>
  return [record.logradouro, record.numero, record.complemento, record.bairro, record.municipio, record.uf, record.cep]
    .filter(Boolean).join(', ')
}

function statusOf(dados: DanfeDados): { label: string; tone: string; icon: typeof CheckCircle2 } {
  const cstat = dados.protocolo?.cstat || dados.status
  if (dados.ambiente === '2') return { label: 'Homologação', tone: 'border-line bg-subtle text-txt-secondary', icon: FileText }
  if (['101', '151'].includes(String(cstat))) return { label: 'Cancelada', tone: 'border-danger-border bg-danger-soft text-danger-fg', icon: XCircle }
  if (['110', '301', '302'].includes(String(cstat))) return { label: 'Denegada', tone: 'border-danger-border bg-danger-soft text-danger-fg', icon: XCircle }
  return { label: 'Autorizada', tone: 'border-success-border bg-success-soft text-success-fg', icon: CheckCircle2 }
}

function LabelValue({ label, value, className = '' }: { label: string; value?: ReactNode; className?: string }) {
  return <div className={className}><div className="text-[9px] uppercase tracking-wide text-neutral-500">{label}</div><div className="mt-0.5 break-words text-[11px]">{value || '—'}</div></div>
}

function DanfeHeader({ dados, page, totalPages }: { dados: DanfeDados; page: number; totalPages: number }) {
  const emit = dados.emitente
  const dest = dados.destinatario
  return (
    <>
      <div className="grid grid-cols-[1fr_1.6fr_1fr] gap-2 border-2 border-black p-2">
        <div className="flex min-h-20 items-center justify-center border-r border-black text-center text-[11px] font-bold">{emit?.fantasia || emit?.nome || '—'}</div>
        <div className="px-2 text-center">
          <div className="text-[13px] font-bold">DANFE</div>
          <div className="text-[10px] font-semibold">Documento Auxiliar da Nota Fiscal Eletrônica</div>
          <div className="mt-2 text-[9px]">0 - ENTRADA &nbsp;&nbsp; 1 - SAÍDA: <strong>{dados.tipo_operacao || '—'}</strong></div>
        </div>
        <div className="border-l border-black pl-2 text-[10px]">
          <div><strong>Nº:</strong> {dados.numero ? Number(dados.numero).toLocaleString('pt-BR', { minimumIntegerDigits: 3, useGrouping: true }) : '—'}</div>
          <div><strong>Série:</strong> {dados.serie || '—'}</div>
          <div className="mt-2"><strong>Folha:</strong> {page}/{totalPages}</div>
        </div>
      </div>
      <div className="mt-2 grid grid-cols-[1fr_1fr] gap-2 border border-black p-2">
        <div>
          <div className="font-bold">{emit?.nome || '—'}</div>
          <div>{valueOf(emit?.endereco)}</div>
          <div>{emit?.endereco?.uf || '—'} {emit?.endereco?.cep ? `- CEP ${emit.endereco.cep}` : ''}</div>
          <div>CNPJ: {docFormat(emit?.cnpj)} &nbsp; IE: {emit?.ie || '—'}</div>
        </div>
        <div className="border-l border-black pl-2">
          <div className="font-bold">DESTINATÁRIO / REMETENTE</div>
          <div>{dest?.nome || '—'}</div>
          <div>{valueOf(dest?.endereco)}</div>
          <div>CNPJ/CPF: {docFormat(dest?.cnpj || dest?.cpf)} &nbsp; IE: {dest?.ie || '—'}</div>
          <div>Emissão: {dateTime(dados.emitida_em)} {dados.saida_entrada_em ? ` · Saída: ${dateTime(dados.saida_entrada_em)}` : ''}</div>
        </div>
      </div>
      <div className="mt-2 border border-black p-2">
        <div className="text-[9px] font-bold">CHAVE DE ACESSO</div>
        <div className="font-mono text-[11px] tracking-wide">{keyFormat(dados.chave || dados.documentKey)}</div>
        <div className="mt-1 text-[9px]">Consulta de autenticidade no portal nacional da NF-e: www.nfe.fazenda.gov.br/portal</div>
        <div className="mt-1 text-[10px]"><strong>Protocolo de autorização:</strong> {dados.protocolo?.numero || '—'} {dados.protocolo?.recebido_em ? `· ${dateTime(dados.protocolo.recebido_em)}` : ''}</div>
        {dados.protocolo?.motivo && <div className="mt-1 text-[9px]">{dados.protocolo.motivo}</div>}
        {dados.barcode_image && <div className="mt-2 flex justify-center"><img src={dados.barcode_image} alt="Código de barras da chave de acesso" className="h-10 max-w-full" /></div>}
      </div>
    </>
  )
}

function DanfePage({ dados, items, page, totalPages }: { dados: DanfeDados; items: NonNullable<DanfeDados['itens']>; page: number; totalPages: number }) {
  const totals = dados.totais || {}
  const transp = dados.transportador
  const cstat = dados.protocolo?.cstat || dados.status
  const watermark = dados.ambiente === '2' ? 'SEM VALOR FISCAL' : ['101', '151'].includes(String(cstat)) ? 'CANCELADA' : ['110', '301', '302'].includes(String(cstat)) ? 'DENEGADA' : ''
  return (
    <article className="danfe-sheet relative mx-auto min-h-[1123px] w-[794px] max-w-full bg-white p-6 text-[10px] leading-tight text-black shadow-lg">
      {watermark && <div className="pointer-events-none absolute inset-0 z-10 flex items-center justify-center -rotate-45 text-6xl font-black text-neutral-300/60">{watermark}</div>}
      <DanfeHeader dados={dados} page={page} totalPages={totalPages} />
      <section className="mt-2">
        <div className="border border-black bg-neutral-100 px-2 py-1 font-bold">DADOS DOS PRODUTOS / SERVIÇOS</div>
        <div className="grid grid-cols-[28px_70px_1fr_42px_44px_58px_58px] border-x border-b border-black text-[8px] font-bold">
          <div className="border-r border-black p-1">ITEM</div><div className="border-r border-black p-1">CÓDIGO</div><div className="border-r border-black p-1">DESCRIÇÃO</div><div className="border-r border-black p-1">NCM</div><div className="border-r border-black p-1">CFOP</div><div className="border-r border-black p-1">QTD / UN</div><div className="p-1">VALOR</div>
        </div>
        {items.map((item, index) => (
          <div key={`${item.numero}-${index}`} className="grid grid-cols-[28px_70px_1fr_42px_44px_58px_58px] border-x border-b border-black">
            <div className="border-r border-black p-1">{item.numero || index + 1}</div><div className="border-r border-black p-1 break-all">{item.codigo || '—'}</div><div className="border-r border-black p-1">{item.descricao || '—'}{item.informacao_adicional && <div className="text-[8px] italic">{item.informacao_adicional}</div>}</div><div className="border-r border-black p-1">{item.ncm || '—'}</div><div className="border-r border-black p-1">{item.cfop || '—'}</div><div className="border-r border-black p-1">{number(item.quantidade)} {item.unidade || ''}</div><div className="p-1 text-right">{money(item.valor_total)}</div>
          </div>
        ))}
      </section>
      <section className="mt-2 grid grid-cols-4 gap-1 border border-black p-2">
        {[
          ['BC ICMS', money(totals.base_icms)], ['ICMS', money(totals.icms)], ['BC ICMS-ST', money(totals.base_st)], ['ICMS-ST', money(totals.st)],
          ['Produtos', money(totals.produtos)], ['Frete', money(totals.frete)], ['Seguro', money(totals.seguro)], ['Desconto', money(totals.desconto)],
          ['IPI', money(totals.ipi)], ['Outros', money(totals.outros)], ['Tributos aprox.', money(totals.tributos)], ['TOTAL NF', money(totals.total)],
        ].map(([label, value]) => <LabelValue key={label} label={label} value={value} className={label === 'TOTAL NF' ? 'font-bold' : ''} />)}
      </section>
      <section className="mt-2 grid grid-cols-2 gap-2 border border-black p-2">
        <div><div className="font-bold">TRANSPORTADOR / VOLUMES</div><div>Frete: {dados.frete || '—'} · {transp?.nome || '—'}</div><div>CNPJ/CPF: {docFormat(transp?.cnpj || transp?.cpf)} · IE: {transp?.ie || '—'}</div><div>{transp?.endereco || ''} {transp?.municipio || ''}/{transp?.uf || ''}</div>{dados.veiculo && <div>Veículo: {dados.veiculo.placa || '—'} / {dados.veiculo.uf || '—'}</div>}</div>
        <div><div className="font-bold">VOLUMES</div>{(dados.volumes || []).length ? dados.volumes?.map((volume, index) => <div key={index}>{volume.quantidade || '—'} {volume.especie || ''} · Peso bruto {volume.peso_bruto || '—'}</div>) : '—'}</div>
      </section>
      {(dados.fatura || (dados.duplicatas || []).length > 0) && <section className="mt-2 border border-black p-2"><div className="font-bold">FATURA / DUPLICATAS</div>{dados.fatura && <div>Fatura {dados.fatura.numero || '—'} · Original {money(dados.fatura.original)} · Líquido {money(dados.fatura.liquido)}</div>}{dados.duplicatas?.map((dup, index) => <span key={index} className="mr-4">Dup. {dup.numero || '—'} · {dateOnly(dup.vencimento)} · {money(dup.valor)}</span>)}</section>}
      <section className="mt-2 min-h-16 border border-black p-2"><div className="font-bold">DADOS ADICIONAIS</div><div className="whitespace-pre-wrap">{dados.informacoes_complementares || '—'}</div>{dados.informacoes_fisco && <div className="mt-1 whitespace-pre-wrap">{dados.informacoes_fisco}</div>}</section>
      <div className="mt-2 text-[8px] text-neutral-600">Documento auxiliar gerado pelo MyXml a partir do XML da nota. Não substitui o XML nem a consulta de autenticidade no portal da SEFAZ.</div>
    </article>
  )
}

function Cupom({ dados }: { dados: DanfeDados }) {
  const emit = dados.emitente
  const totals = dados.totais || {}
  return (
    <article className="mx-auto min-h-[900px] w-[302px] max-w-full bg-white p-4 font-mono text-[10px] leading-tight text-black shadow-lg">
      <div className="text-center text-sm font-bold">{emit?.fantasia || emit?.nome || '—'}</div>
      <div className="text-center">{emit?.nome || '—'}</div>
      <div className="text-center">CNPJ {docFormat(emit?.cnpj)} · IE {emit?.ie || '—'}</div>
      <div className="text-center">{valueOf(emit?.endereco) || '—'}</div>
      <div className="my-2 border-t border-dashed border-black" />
      <div className="text-center font-bold">DANFE NFC-e</div>
      <div className="flex justify-between"><span>Nº {dados.numero || '—'}</span><span>SÉRIE {dados.serie || '—'}</span></div>
      <div>EMISSÃO: {dateTime(dados.emitida_em)}</div>
      <div className="my-2 border-t border-dashed border-black" />
      <div>CONSUMIDOR: {dados.consumidor?.nome || 'NÃO IDENTIFICADO'}</div>
      {dados.consumidor?.cnpj_cpf && <div>DOC: {docFormat(dados.consumidor.cnpj_cpf)}</div>}
      <div className="mt-2 grid grid-cols-[1fr_auto_auto_auto] gap-1 border-b border-black pb-1 font-bold"><span>ITEM</span><span>QTD</span><span>UN</span><span>VALOR</span></div>
      {(dados.itens || []).map((item, index) => <div key={index} className="grid grid-cols-[1fr_auto_auto_auto] gap-1 border-b border-dashed border-neutral-400 py-1"><span>{item.codigo} {item.descricao}</span><span>{number(item.quantidade)}</span><span>{item.unidade}</span><span>{money(item.valor_total)}</span></div>)}
      <div className="my-2 border-t border-dashed border-black" />
      <div className="flex justify-between"><span>SUBTOTAL</span><span>{money(totals.produtos)}</span></div>
      <div className="flex justify-between"><span>DESCONTO</span><span>{money(totals.desconto)}</span></div>
      <div className="flex justify-between font-bold"><span>TOTAL</span><span>{money(totals.total)}</span></div>
      <div className="flex justify-between"><span>TRIBUTOS TOTAIS INCIDENTES</span><span>{money(totals.tributos)}</span></div>
      {(dados.pagamentos || []).map((payment, index) => <div key={index} className="flex justify-between"><span>{payment.forma || 'PAGAMENTO'}</span><span>{money(payment.valor)}</span></div>)}
      {dados.qr_code_image && <div className="my-3 flex justify-center"><img src={dados.qr_code_image} alt="QR Code de consulta da NFC-e" className="h-36 w-36" /></div>}
      <div className="break-all text-center">CHAVE: {keyFormat(dados.chave || dados.documentKey)}</div>
      <div className="mt-1 text-center">PROTOCOLO: {dados.protocolo?.numero || '—'} {dados.protocolo?.recebido_em ? `· ${dateTime(dados.protocolo.recebido_em)}` : ''}</div>
      <div className="mt-2 text-center text-[9px]">Consulte a autenticidade pela chave de acesso no portal da SEFAZ ou pelo QR Code.</div>
    </article>
  )
}

function FichaNfse({ dados }: { dados: DanfeDados }) {
  return <article className="mx-auto min-h-[900px] w-[794px] max-w-full bg-white p-6 text-[12px] leading-relaxed text-black shadow-lg"><div className="border-b-2 border-black pb-3 text-center"><div className="text-lg font-bold">DANFSe</div><div>Documento Auxiliar da NFS-e</div></div><div className="mt-4 grid grid-cols-2 gap-3"><LabelValue label="Número" value={dados.numero} /><LabelValue label="Série" value={dados.serie} /><LabelValue label="Emissão" value={dateTime(dados.emitida_em)} /><LabelValue label="Competência" value={dados.competencia} /></div><div className="mt-4 grid grid-cols-2 gap-4 border-t border-black pt-3"><LabelValue label="Prestador" value={`${dados.prestador?.nome || '—'} · ${dados.prestador?.cnpj_cpf || '—'}`} /><LabelValue label="Tomador" value={`${dados.tomador?.nome || '—'} · ${dados.tomador?.cnpj_cpf || '—'}`} /></div><div className="mt-4 border-t border-black pt-3"><LabelValue label="Serviço" value={dados.servico?.descricao} /><LabelValue label="Código" value={dados.servico?.codigo} /></div><div className="mt-4 grid grid-cols-2 gap-2 border-t border-black pt-3">{Object.entries(dados.valores || {}).map(([key, value]) => <LabelValue key={key} label={key.replaceAll('_', ' ')} value={money(value)} />)}</div></article>
}

export function DanfeViewer({ open, onOpenChange, documentType, documentKey }: Props) {
  const { selectedCompanyId } = useCompany()
  const { error } = useToast()
  const [dados, setDados] = useState<DanfeDados | null>(null)
  const [loading, setLoading] = useState(false)
  const [page, setPage] = useState(1)
  const [zoom, setZoom] = useState(100)
  const [copied, setCopied] = useState(false)

  const carregar = useCallback(async () => {
    if (!selectedCompanyId || !open) return
    setLoading(true)
    setDados(null)
    try {
      setDados(await danfeService.dados(selectedCompanyId, documentType, documentKey))
      setPage(1)
    } catch (e) {
      error(`Não foi possível abrir o documento`, e instanceof Error ? e.message : undefined)
      setDados(null)
    } finally {
      setLoading(false)
    }
  }, [selectedCompanyId, documentType, documentKey, open, error])

  useEffect(() => { void carregar() }, [carregar])
  useEffect(() => {
    if (!open) return
    const previous = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => { document.body.style.overflow = previous }
  }, [open])

  const items = dados?.itens || []
  const pages = useMemo(() => {
    if (!dados || dados.modelo !== '55') return [items]
    const result: typeof items[] = []
    for (let i = 0; i < items.length; i += 18) result.push(items.slice(i, i + 18))
    return result.length ? result : [[]]
  }, [dados, items])
  const status = dados ? statusOf(dados) : null
  const StatusIcon = status?.icon || FileText
  const full = Boolean(dados?.disponivel !== false && dados?.estado === 'disponivel')

  const copiar = async () => {
    await navigator.clipboard?.writeText(dados?.chave || documentKey)
    setCopied(true)
    window.setTimeout(() => setCopied(false), 1800)
  }

  const abrirNovaAba = async () => {
    if (!selectedCompanyId) return
    try {
      const { url, revoke } = await danfeService.getPdfBlobUrl(selectedCompanyId, documentType, documentKey)
      window.open(url, '_blank', 'noopener,noreferrer')
      window.setTimeout(revoke, 60_000)
    } catch (e) { error('Não foi possível abrir o PDF', e instanceof Error ? e.message : undefined) }
  }

  if (!open) return null
  const title = documentType === 'nfse' ? 'DANFSe' : dados?.modelo === '65' ? 'DANFCE' : 'DANFE'
  const subtitle = dados?.emitente?.nome || dados?.prestador?.nome || ''
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-[60] bg-slate-900/60" />
        <Dialog.Content className="surface-raised fixed inset-2 z-[61] flex flex-col overflow-hidden shadow-xl focus:outline-none md:inset-[5vh_auto_5vh_50%] md:w-[min(1000px,calc(100vw-2rem))] md:-translate-x-1/2" aria-describedby="danfe-description">
          <header className="flex shrink-0 items-start justify-between gap-3 border-b border-line px-4 py-3">
            <div className="min-w-0"><Dialog.Title className="flex items-center gap-2 text-base font-semibold text-txt-primary"><FileText className="h-4 w-4 shrink-0" />{title}{dados?.numero ? ` NF-e nº ${Number(dados.numero).toLocaleString('pt-BR')} - Série ${dados.serie || '—'}` : ''}{status && <span className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] ${status.tone}`}><StatusIcon className="h-3 w-3" />{status.label}</span>}</Dialog.Title><Dialog.Description id="danfe-description" className="mt-1 truncate text-xs text-txt-secondary">{subtitle}{dados?.totais?.total ? ` · ${money(dados.totais.total)}` : ''}</Dialog.Description></div><Dialog.Close asChild><button type="button" aria-label="Fechar" className="rounded-sm p-2 text-txt-muted hover:bg-subtle"><X className="h-4 w-4" /></button></Dialog.Close>
          </header>
          {full && <div className="flex shrink-0 flex-wrap items-center gap-1 border-b border-line bg-subtle px-3 py-2 text-xs"><Button size="sm" variant="secondary" onClick={() => setZoom(100)}>Ajustar largura</Button><Button size="sm" variant="ghost" onClick={() => setZoom(85)}>Página inteira</Button><button type="button" title="Diminuir zoom" aria-label="Diminuir zoom" onClick={() => setZoom((value) => Math.max(50, value - 10))} className="rounded p-2 hover:bg-surface"><Minus className="h-4 w-4" /></button><span className="min-w-12 text-center">{zoom}%</span><button type="button" title="Aumentar zoom" aria-label="Aumentar zoom" onClick={() => setZoom((value) => Math.min(180, value + 10))} className="rounded p-2 hover:bg-surface"><Plus className="h-4 w-4" /></button>{pages.length > 1 && <><button type="button" aria-label="Página anterior" onClick={() => setPage((value) => Math.max(1, value - 1))} disabled={page === 1} className="ml-auto rounded p-2 hover:bg-surface disabled:opacity-40"><ChevronLeft className="h-4 w-4" /></button><span>Página {page}/{pages.length}</span><button type="button" aria-label="Próxima página" onClick={() => setPage((value) => Math.min(pages.length, value + 1))} disabled={page === pages.length} className="rounded p-2 hover:bg-surface disabled:opacity-40"><ChevronRight className="h-4 w-4" /></button></>}<div className="ml-auto flex items-center gap-1"><Button size="sm" variant="ghost" onClick={() => void copiar()}><Copy className="h-3.5 w-3.5" />{copied ? 'Copiado!' : 'Copiar chave'}</Button><Button size="sm" variant="ghost" onClick={() => window.print()}><Printer className="h-3.5 w-3.5" /> Imprimir</Button><Button size="sm" variant="ghost" onClick={() => void abrirNovaAba()}><ExternalLink className="h-3.5 w-3.5" /> Abrir</Button></div></div>}
          <main className="min-h-0 flex-1 overflow-auto bg-neutral-200 p-3 dark:bg-neutral-800">
            {loading ? <div className="mx-auto min-h-[70vh] w-[794px] max-w-full animate-pulse bg-white p-6"><div className="h-20 bg-neutral-200" /><div className="mt-4 h-8 bg-neutral-200" /><div className="mt-4 h-64 bg-neutral-200" /></div> : !dados ? <div className="flex min-h-[50vh] items-center justify-center text-sm text-txt-secondary">Documento auxiliar indisponível.</div> : !full ? <div className="mx-auto max-w-xl rounded-sm border border-warning-border bg-warning-soft p-6 text-sm text-warning-fg"><h2 className="font-semibold">{dados.titulo_estado}</h2><p className="mt-2">{dados.mensagem_estado}</p><div className="mt-4 space-y-1 text-xs"><div>Emitente: {dados.emitente?.nome || '—'}</div><div>Valor: {money(dados.totais?.total)}</div><div>Emissão: {dateTime(dados.emitida_em)}</div><div>Chave: {keyFormat(dados.chave || documentKey)}</div></div><div className="mt-4 flex flex-wrap gap-2"><Button size="sm" variant="secondary" onClick={() => void copiar()}><Copy className="h-4 w-4" /> Copiar chave</Button><Button size="sm" variant="secondary" onClick={() => void carregar()}><RefreshCw className="h-4 w-4" /> Atualizar</Button>{dados.pode_baixar_xml && selectedCompanyId && <Button size="sm" onClick={() => void danfeService.downloadXml(selectedCompanyId, documentType, documentKey)}><Download className="h-4 w-4" /> Baixar XML</Button>}</div></div> : <div style={{ zoom: zoom / 100 } as CSSProperties}>{dados.modelo === '55' ? <DanfePage dados={dados} items={pages[page - 1]} page={page} totalPages={pages.length} /> : dados.modelo === '65' ? <Cupom dados={dados} /> : <FichaNfse dados={dados} />}</div>}
          </main>
          <footer className="flex shrink-0 flex-wrap justify-end gap-2 border-t border-line bg-surface px-4 py-3"><span className="mr-auto self-center text-[10px] text-txt-muted">Documento auxiliar gerado pelo MyXml a partir do XML da nota. Não substitui o XML.</span>{full && selectedCompanyId && <><Button size="sm" variant="secondary" onClick={() => void danfeService.downloadXml(selectedCompanyId, documentType, documentKey)}><Download className="h-4 w-4" /> Baixar XML</Button><Button size="sm" onClick={() => void danfeService.downloadPdf(selectedCompanyId, documentType, documentKey)}><Download className="h-4 w-4" /> Baixar PDF</Button></>}</footer>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
