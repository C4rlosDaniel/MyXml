import { Download, ExternalLink, FileText, Printer, RefreshCw } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Button, Card, useToast } from '@/design-system'
import { useCompany } from '@/features/empresas/CompanyProvider'
import { danfeService, type DanfeDados, type DanfeTipo } from '@/services/danfe.service'

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
  documentType: DanfeTipo
  documentKey: string
}

function brl(valor?: string): string {
  const n = Number(String(valor ?? '').replace(',', '.'))
  if (!Number.isFinite(n)) return '—'
  return n.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' })
}

function chaveFormatada(chave?: string): string {
  const c = String(chave || '').replace(/\D/g, '')
  if (c.length !== 44) return chave || '—'
  return `${c.slice(0, 4)} ${c.slice(4, 8)} ${c.slice(8, 12)} ${c.slice(12, 16)} ${c.slice(16, 20)} ${c.slice(20, 22)} ${c.slice(22, 34)} ${c.slice(34, 36)} ${c.slice(36, 44)}`
}

function Cupom({ dados }: { dados: DanfeDados }) {
  const emit = dados.emitente
  const contingencia = String(dados.tp_emis || '') === '9'
  return (
    <div className="mx-auto w-full max-w-[360px] bg-white p-4 font-mono text-[11px] leading-tight text-black">
      {contingencia && (
        <div className="mb-2 border-2 border-black p-2 text-center text-xs font-bold">
          DANFE EM CONTINGÊNCIA
        </div>
      )}
      <div className="text-center text-sm font-bold">{emit?.fantasia || emit?.nome || '—'}</div>
      <div className="text-center">{emit?.nome}</div>
      <div className="text-center">
        {emit?.cnpj ? `${emit.cnpj.slice(0, 2)}.***.***/${emit.cnpj.slice(8, 12)}-**` : '—'} · IE {emit?.ie || '—'}
      </div>
      <div className="text-center">
        {emit?.endereco}, {emit?.numero} - {emit?.bairro}
      </div>
      <div className="text-center">
        {emit?.municipio}/{emit?.uf} - CEP {emit?.cep || '—'}
      </div>
      <div className="my-2 border-t border-dashed border-black" />
      <div className="text-center font-bold">DANFCE - NFC-e</div>
      <div className="flex justify-between">
        <span>Nº {dados.numero || '—'}</span>
        <span>SÉRIE {dados.serie || '—'}</span>
      </div>
      <div>EMISSÃO: {dados.emitida_em || '—'}</div>
      <div className="my-2 border-t border-dashed border-black" />
      {dados.consumidor?.nome && <div>CLIENTE: {dados.consumidor.nome}</div>}
      <div className="grid grid-cols-[1fr_auto_auto_auto] gap-1 border-b border-black pb-1 font-bold">
        <span>ITEM</span><span>QTD</span><span>UN</span><span>VALOR</span>
      </div>
      {(dados.itens || []).map((item, i) => (
        <div key={i} className="grid grid-cols-[1fr_auto_auto_auto] gap-1 border-b border-dashed border-neutral-400 py-0.5">
          <span className="truncate">{item.descricao}</span>
          <span>{item.quantidade}</span>
          <span>{item.unidade}</span>
          <span>{brl(item.valor_total)}</span>
        </div>
      ))}
      <div className="my-2 border-t border-dashed border-black" />
      <div className="flex justify-between"><span>SUBTOTAL</span><span>{brl(dados.totais?.produtos)}</span></div>
      {Number(dados.totais?.desconto || 0) > 0 && (
        <div className="flex justify-between"><span>DESCONTO</span><span>{brl(dados.totais?.desconto)}</span></div>
      )}
      <div className="flex justify-between font-bold"><span>TOTAL</span><span>{brl(dados.totais?.total)}</span></div>
      <div className="flex justify-between"><span>TRIBUTOS APROX.</span><span>{brl(dados.totais?.tributos)}</span></div>
      <div className="my-2 border-t border-dashed border-black" />
      {(dados.pagamentos || []).map((p, i) => (
        <div key={i} className="flex justify-between"><span>PAGAMENTO {i + 1}</span><span>{brl(p.valor)}</span></div>
      ))}
      <div className="my-2 border-t border-dashed border-black" />
      <div className="break-all">CHAVE: {chaveFormatada(dados.chave || dados.documentKey)}</div>
      <div>PROTOCOLO: {dados.documentKey ? 'autorizado' : '—'}</div>
      {dados.qr_code && (
        <div className="my-2 break-all text-center text-[9px]">QR: {dados.qr_code.slice(0, 80)}…</div>
      )}
      <div className="mt-2 text-center text-[9px]">Documento auxiliar gerado localmente. Consulte a SEFAZ pelo QR Code.</div>
    </div>
  )
}

export function DanfeViewer({ open, onOpenChange, documentType, documentKey }: Props) {
  const { selectedCompanyId } = useCompany()
  const { error } = useToast()
  const [dados, setDados] = useState<DanfeDados | null>(null)
  const [loading, setLoading] = useState(false)

  const carregar = useCallback(async () => {
    if (!selectedCompanyId || !open) return
    setLoading(true)
    try {
      setDados(await danfeService.dados(selectedCompanyId, documentType, documentKey))
    } catch (e) {
      error('Não foi possível abrir o DANFE', e instanceof Error ? e.message : undefined)
      setDados(null)
    } finally {
      setLoading(false)
    }
  }, [selectedCompanyId, documentType, documentKey, open, error])

  useEffect(() => { void carregar() }, [carregar])

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onOpenChange(false) }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onOpenChange])

  if (!open) return null

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-slate-900/60 p-4" role="dialog" aria-modal="true" aria-label="Visualização do DANFE">
      <Card className="flex max-h-[92vh] w-full max-w-3xl flex-col overflow-hidden">
        <header className="flex items-center justify-between gap-2 border-b border-line px-4 py-3">
          <div className="flex items-center gap-2 text-sm font-semibold text-txt-primary">
            <FileText className="h-4 w-4" /> DANFE {documentType === 'nfce' ? 'NFC-e' : 'NF-e'}
          </div>
          <button type="button" aria-label="Fechar" onClick={() => onOpenChange(false)} className="focus-ring rounded-sm p-1 text-txt-muted">✕</button>
        </header>
        <div className="flex-1 overflow-y-auto bg-neutral-200 p-4">
          {loading ? (
            <div className="mx-auto max-w-[360px] animate-pulse space-y-2 bg-white p-4">
              <div className="h-4 bg-neutral-200" /><div className="h-4 bg-neutral-200" /><div className="h-24 bg-neutral-200" />
            </div>
          ) : dados ? (
            <Cupom dados={dados} />
          ) : (
            <p className="text-center text-sm text-txt-secondary">DANFE indisponível para este documento.</p>
          )}
        </div>
        <footer className="flex flex-wrap justify-end gap-2 border-t border-line px-4 py-3">
          <Button size="sm" variant="ghost" onClick={() => void carregar()} disabled={loading}>
            <RefreshCw className="h-4 w-4" /> Tentar novamente
          </Button>
          {dados?.url_chave && (
            <a
              href={dados.url_chave}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex h-9 items-center gap-2 rounded-sm border border-line px-3 text-sm"
            >
              <ExternalLink className="h-4 w-4" /> Consulta oficial
            </a>
          )}
          <Button size="sm" variant="secondary" onClick={() => window.print()} disabled={!dados}>
            <Printer className="h-4 w-4" /> Imprimir
          </Button>
          <Button
            size="sm"
            onClick={async () => {
              try {
                await danfeService.downloadPdf(selectedCompanyId!, documentType, documentKey)
              } catch (e) {
                error('Falha ao baixar DANFE', e instanceof Error ? e.message : undefined)
              }
            }}
            disabled={!dados || !selectedCompanyId}
          >
            <Download className="h-4 w-4" /> Baixar PDF
          </Button>
        </footer>
      </Card>
    </div>
  )
}
