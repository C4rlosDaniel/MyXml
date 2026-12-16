import { ChevronDown, ChevronUp, Copy, ExternalLink } from 'lucide-react'
import { useState, type CSSProperties } from 'react'
import { Button } from '@/design-system'
import type { DanfeDados } from '@/services/danfe.service'

interface Props {
  dados: DanfeDados
  zoom: number
  onCopy: () => void
  copied: boolean
}

function money(value?: string): string {
  if (value === undefined || value === null || String(value).trim() === '') return '—'
  const parsed = Number(String(value).replace(',', '.'))
  return Number.isFinite(parsed) ? parsed.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' }) : '—'
}

function quantity(value?: string): string {
  if (!value) return '—'
  const parsed = Number(String(value).replace(',', '.'))
  return Number.isFinite(parsed) ? parsed.toLocaleString('pt-BR', { maximumFractionDigits: 4 }) : value
}

function dateTime(value?: string | null): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  const parts = new Intl.DateTimeFormat('pt-BR', {
    timeZone: 'America/Sao_Paulo',
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  }).formatToParts(date)
  const get = (type: string) => parts.find((part) => part.type === type)?.value || ''
  return `${get('day')}/${get('month')}/${get('year')} ${get('hour')}:${get('minute')}:${get('second')}`
}

function documentNumber(value?: string): string {
  const digits = String(value || '').replace(/\D/g, '')
  if (digits.length === 14) return `${digits.slice(0, 2)}.${digits.slice(2, 5)}.${digits.slice(5, 8)}/${digits.slice(8, 12)}-${digits.slice(12)}`
  if (digits.length === 11) return `${digits.slice(0, 3)}.${digits.slice(3, 6)}.${digits.slice(6, 9)}-${digits.slice(9)}`
  return value || '—'
}

function accessKey(value?: string): string {
  const digits = String(value || '').replace(/\D/g, '')
  return digits.match(/.{1,4}/g)?.join(' ') || '—'
}

function address(dados: DanfeDados): string {
  const emit = dados.emitente
  if (emit?.endereco_completo) return emit.endereco_completo
  const endereco = emit?.endereco
  if (typeof endereco === 'object' && endereco) {
    return [endereco.logradouro, endereco.numero, endereco.complemento, endereco.bairro, [endereco.municipio, endereco.uf].filter(Boolean).join('/'), endereco.cep ? `CEP ${endereco.cep}` : ''].filter(Boolean).join(', ')
  }
  return [emit?.endereco, emit?.numero, emit?.bairro, [emit?.municipio, emit?.uf].filter(Boolean).join('/'), emit?.cep ? `CEP ${emit.cep}` : ''].filter(Boolean).join(', ')
}

function statusLabel(dados: DanfeDados): string {
  const cstat = String(dados.protocolo?.cstat || dados.status || '')
  if (dados.ambiente === '2') return 'SEM VALOR FISCAL'
  if (['101', '151'].includes(cstat)) return 'CANCELADA'
  if (['110', '301', '302'].includes(cstat)) return 'DENEGADA'
  return ''
}

function Cupom({ dados, zoom }: { dados: DanfeDados; zoom: number }) {
  const emit = dados.emitente
  const totals = dados.totais || {}
  const fantasia = emit?.fantasia && emit.fantasia !== emit.nome ? emit.fantasia : ''
  const watermark = statusLabel(dados)
  return (
    <article className="nfce-cupom relative" style={{ '--z': zoom } as CSSProperties}>
      {watermark && <div className="pointer-events-none absolute inset-0 z-10 flex items-center justify-center -rotate-45 text-4xl font-black text-neutral-300/70">{watermark}</div>}
      <header className="nfce-section text-center">
        <div className="text-[1.15em] font-bold">{emit?.nome || '—'}</div>
        {fantasia && <div>{fantasia}</div>}
        <div className="mt-[.25em]">CNPJ {documentNumber(emit?.cnpj)} · IE {emit?.ie || '—'}</div>
        <div>{address(dados) || '—'}</div>
      </header>
      <section className="nfce-section text-center">
        <div className="font-bold">DANFE NFC-e</div>
        <div>Documento Auxiliar da Nota Fiscal de Consumidor Eletrônica</div>
        <div className="text-[.85em]">Não permite aproveitamento de crédito de ICMS</div>
        {dados.tipo_emissao === '9' && <div className="mt-[.45em] font-bold">EMITIDA EM CONTINGÊNCIA - Pendente de autorização</div>}
      </section>
      <section className="nfce-section">
        <div className="nfce-meta"><span>NFC-e nº {dados.numero || '—'}</span><span>Série {dados.serie || '—'}</span></div>
        <div>Emissão: {dateTime(dados.emitida_em)}</div>
      </section>
      <section className="nfce-section">
        <div className="item-head"><span>ITEM / DESCRIÇÃO</span><span className="num">QTDE</span><span className="num">UN</span><span className="num">VL UNIT</span><span className="num">VL TOTAL</span></div>
        {(dados.itens || []).map((item, index) => (
          <div key={`${item.codigo}-${index}`} className="item-row">
            <div className="desc"><span>{item.codigo ? `${item.codigo} - ` : ''}{item.descricao || '—'}</span>{item.informacao_adicional && <small>{item.informacao_adicional}</small>}{Number(String(item.desconto || '').replace(',', '.')) > 0 && <small>Desconto -{money(item.desconto)}</small>}</div>
            <span className="num">{quantity(item.quantidade)}</span><span className="num">{item.unidade || '—'}</span><span className="num">{money(item.valor_unitario)}</span><span className="num">{money(item.valor_total)}</span>
          </div>
        ))}
      </section>
      <section className="nfce-section nfce-totals">
        <div className="nfce-line"><span>QTD. TOTAL DE ITENS</span><strong>{dados.itens?.length || 0}</strong></div>
        <div className="nfce-line nfce-total"><span>VALOR TOTAL R$</span><strong>{money(totals.total)}</strong></div>
        {totals.desconto && Number(String(totals.desconto).replace(',', '.')) > 0 && <div className="nfce-line"><span>DESCONTO</span><span>{money(totals.desconto)}</span></div>}
        <div className="nfce-line"><span>VALOR A PAGAR R$</span><strong>{money(totals.total)}</strong></div>
        {totals.tributos && <div className="mt-[.45em] text-[.85em]">Tributos Totais Incidentes (Lei Federal 12.741/2012) {money(totals.tributos)}</div>}
      </section>
      <section className="nfce-section">
        <div className="font-bold">PAGAMENTO</div>
        {(dados.pagamentos || []).map((payment, index) => <div key={index} className="nfce-line"><span>{payment.forma || 'Outros'}</span><span>{money(payment.valor)}</span></div>)}
        {dados.troco && Number(String(dados.troco).replace(',', '.')) > 0 && <div className="nfce-line"><span>TROCO</span><span>{money(dados.troco)}</span></div>}
      </section>
      {(dados.consumidor?.nome || dados.consumidor?.cnpj_cpf) && <section className="nfce-section"><div className="font-bold">CONSUMIDOR</div><div>{dados.consumidor.nome || '—'}{dados.consumidor.cnpj_cpf ? ` · ${documentNumber(dados.consumidor.cnpj_cpf)}` : ''}</div></section>}
      {dados.informacoes_complementares && <section className="nfce-section whitespace-pre-wrap"><div className="font-bold">INFORMAÇÕES AO CONTRIBUINTE</div>{dados.informacoes_complementares}</section>}
      <section className="nfce-section text-center">
        <div className="font-bold">NFC-e nº {dados.numero || '—'} Série {dados.serie || '—'}</div>
        <div>Protocolo de autorização: {dados.protocolo?.numero || '—'}{dados.protocolo?.recebido_em ? ` - ${dateTime(dados.protocolo.recebido_em)}` : ''}</div>
        <div className="mt-1 break-all text-[.88em]">{accessKey(dados.chave || dados.documentKey)}</div>
        {dados.qr_code_image && <img src={dados.qr_code_image} alt="QR Code de consulta da NFC-e" className="mx-auto mt-[.7em] h-[9em] w-[9em] bg-white p-[.35em]" />}
        <div className="mt-[.5em] text-[.85em]">Consulte pela chave de acesso no portal da SEFAZ ou pelo QR Code.</div>
        {dados.url_chave && <a href={dados.url_chave} target="_blank" rel="noreferrer" className="mt-[.3em] block break-all text-[.8em] underline">Consultar na SEFAZ</a>}
      </section>
    </article>
  )
}

export function NfceViewer({ dados, zoom, onCopy, copied }: Props) {
  const [summaryOpen, setSummaryOpen] = useState(true)
  const total = dados.totais?.total
  return (
    <div className="nfce-layout">
      <div className="nfce-paper-scroll"><Cupom dados={dados} zoom={zoom} /></div>
      <aside className={`nfce-summary ${summaryOpen ? 'nfce-summary-open' : ''}`}>
        <button type="button" className="nfce-summary-toggle" onClick={() => setSummaryOpen((value) => !value)} aria-expanded={summaryOpen}><span>RESUMO DA COMPRA</span>{summaryOpen ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}</button>
        <div className="nfce-summary-body">
          <div className="nfce-summary-total">{money(total)}</div>
          <div className="text-xs text-txt-secondary">{dados.itens?.length || 0} itens</div>
          <div className="nfce-summary-section"><strong>Pagamento</strong>{(dados.pagamentos || []).map((payment, index) => <div key={index} className="flex justify-between gap-2 text-xs"><span>{payment.forma || 'Outros'}</span><span>{money(payment.valor)}</span></div>)}{dados.troco && Number(String(dados.troco).replace(',', '.')) > 0 && <div className="flex justify-between text-xs"><span>Troco</span><span>{money(dados.troco)}</span></div>}</div>
          <div className="nfce-summary-section"><strong>Consumidor</strong><div className="text-xs">{dados.consumidor?.nome || 'Não identificado'}</div>{dados.consumidor?.cnpj_cpf && <div className="text-xs">{documentNumber(dados.consumidor.cnpj_cpf)}</div>}</div>
          <div className="nfce-summary-section"><strong>Emissão</strong><div className="text-xs">{dateTime(dados.emitida_em)}</div></div>
          <div className="nfce-summary-section"><strong>Protocolo</strong><div className="break-all text-xs">{dados.protocolo?.numero || '—'}</div><div className="text-xs">{dateTime(dados.protocolo?.recebido_em)}</div></div>
          <div className="nfce-summary-section"><strong>Chave de acesso</strong><div className="break-all font-mono text-[11px]">{accessKey(dados.chave || dados.documentKey)}</div><Button size="sm" variant="ghost" className="mt-2" onClick={onCopy}><Copy className="h-3.5 w-3.5" />{copied ? 'Copiado!' : 'Copiar chave'}</Button></div>
          <div className="nfce-summary-section"><strong>Ambiente</strong><div className="text-xs">{dados.ambiente === '2' ? 'Homologação' : 'Produção'} · {dados.tipo_emissao === '9' ? 'Contingência offline' : 'Emissão normal'}</div></div>
          {dados.url_chave && <a href={dados.url_chave} target="_blank" rel="noreferrer" className="mt-4 inline-flex items-center gap-1 text-xs text-accent underline"><ExternalLink className="h-3.5 w-3.5" /> Consultar na SEFAZ</a>}
        </div>
      </aside>
      <div className="nfce-mobile-total">Total {money(total)} · {dados.itens?.length || 0} itens</div>
    </div>
  )
}

