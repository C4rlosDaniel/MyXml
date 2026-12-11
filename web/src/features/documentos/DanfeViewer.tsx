import { Download, ExternalLink, FileText, RefreshCw } from 'lucide-react'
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

function nomeDoc(tipo: DanfeTipo): string {
  if (tipo === 'nfse') return 'DANFSe NFS-e'
  if (tipo === 'nfce') return 'DANFE NFC-e'
  return 'DANFE NF-e'
}

function Cupom({ dados }: { dados: DanfeDados }) {
  const emit = dados.emitente
  return (
    <div className="mx-auto w-full max-w-[360px] bg-white p-4 font-mono text-[11px] leading-tight text-black">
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

function FichaNfse({ dados }: { dados: DanfeDados }) {
  const prest = dados.prestador
  const toma = dados.tomador
  const serv = dados.servico
  const valores = dados.valores
  return (
    <div className="mx-auto w-full max-w-[760px] bg-white p-5 text-[12px] leading-relaxed text-black">
      <div className="border-b-2 border-black pb-3 text-center">
        <div className="text-lg font-bold">DANFSe</div>
        <div className="text-sm">Documento Auxiliar da NFS-e</div>
        <div className="mt-1 text-[11px] text-neutral-700">Gerado pelo MyXML a partir do XML armazenado.</div>
      </div>

      <div className="mt-3 grid gap-2 sm:grid-cols-2">
        <div><span className="font-semibold">Número:</span> {dados.numero || '—'}</div>
        <div><span className="font-semibold">Série:</span> {dados.serie || '—'}</div>
        <div><span className="font-semibold">Emissão:</span> {dados.emitida_em || '—'}</div>
        <div><span className="font-semibold">Competência:</span> {dados.competencia || '—'}</div>
      </div>

      <div className="mt-3 border-t border-neutral-300 pt-3">
        <div className="font-semibold">Chave de acesso</div>
        <div className="break-all font-mono text-[11px]">{chaveFormatada(dados.chave || dados.documentKey)}</div>
      </div>

      <div className="mt-3 grid gap-3 border-t border-neutral-300 pt-3 sm:grid-cols-2">
        <div>
          <div className="font-semibold">Prestador</div>
          <div>{prest?.nome || '—'}</div>
          <div className="text-neutral-700">{prest?.cnpj_cpf || '—'}</div>
        </div>
        <div>
          <div className="font-semibold">Tomador</div>
          <div>{toma?.nome || '—'}</div>
          <div className="text-neutral-700">{toma?.cnpj_cpf || '—'}</div>
        </div>
      </div>

      {dados.intermediario?.nome || dados.intermediario?.cnpj_cpf ? (
        <div className="mt-3 border-t border-neutral-300 pt-3">
          <div className="font-semibold">Intermediário</div>
          <div>{dados.intermediario?.nome || '—'}</div>
          <div className="text-neutral-700">{dados.intermediario?.cnpj_cpf || '—'}</div>
        </div>
      ) : null}

      <div className="mt-3 border-t border-neutral-300 pt-3">
        <div className="font-semibold">Serviço</div>
        <div>{serv?.descricao || '—'}</div>
        <div className="mt-1 text-neutral-700">Código: {serv?.codigo || '—'}</div>
        <div className="text-neutral-700">Município: {[serv?.municipio, serv?.uf].filter(Boolean).join('/') || '—'}</div>
      </div>

      <div className="mt-3 border-t border-neutral-300 pt-3">
        <div className="font-semibold">Valores</div>
        <div className="mt-1 grid gap-1 sm:grid-cols-2">
          <div className="flex justify-between gap-4"><span>Valor dos serviços</span><span>{brl(valores?.servicos)}</span></div>
          <div className="flex justify-between gap-4"><span>Deduções</span><span>{brl(valores?.deducoes)}</span></div>
          <div className="flex justify-between gap-4"><span>Base de cálculo</span><span>{brl(valores?.base_calculo)}</span></div>
          <div className="flex justify-between gap-4"><span>ISS</span><span>{brl(valores?.iss)}</span></div>
          <div className="flex justify-between gap-4"><span>ISS retido</span><span>{valores?.iss_retido || '—'}</span></div>
          <div className="flex justify-between gap-4 font-semibold"><span>Valor líquido</span><span>{brl(valores?.liquido)}</span></div>
        </div>
      </div>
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
      error(`Não foi possível abrir o ${documentType === 'nfse' ? 'DANFSe' : 'DANFE'}`, e instanceof Error ? e.message : undefined)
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

  const titulo = nomeDoc(documentType)

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-slate-900/60 p-4" role="dialog" aria-modal="true" aria-label={`Visualização do ${titulo}`}>
      <Card className="flex max-h-[92vh] w-full max-w-3xl flex-col overflow-hidden">
        <header className="flex items-center justify-between gap-2 border-b border-line px-4 py-3">
          <div className="flex items-center gap-2 text-sm font-semibold text-txt-primary">
            <FileText className="h-4 w-4" /> {titulo}
          </div>
          <button type="button" aria-label="Fechar" onClick={() => onOpenChange(false)} className="focus-ring rounded-sm p-1 text-txt-muted">✕</button>
        </header>
        <div className="flex-1 overflow-y-auto bg-neutral-200 p-4">
          {loading ? (
            <div className="mx-auto max-w-[360px] animate-pulse space-y-2 bg-white p-4">
              <div className="h-4 bg-neutral-200" /><div className="h-4 bg-neutral-200" /><div className="h-24 bg-neutral-200" />
            </div>
          ) : dados ? (
            documentType === 'nfse' ? <FichaNfse dados={dados} /> : <Cupom dados={dados} />
          ) : (
            <p className="text-center text-sm text-txt-secondary">Documento auxiliar indisponível para este documento.</p>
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
          <Button
            size="sm"
            onClick={async () => {
              try {
                await danfeService.downloadPdf(selectedCompanyId!, documentType, documentKey)
              } catch (e) {
                error(`Falha ao baixar ${documentType === 'nfse' ? 'DANFSe' : 'DANFE'}`, e instanceof Error ? e.message : undefined)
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
