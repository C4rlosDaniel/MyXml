import { DocumentExplorer } from './DocumentExplorer'

export function NfceDocumentsPage() {
  return <DocumentExplorer title="NFC-e - Nota Fiscal de Consumidor Eletrônica" types={['nfce']} consultaHref="/baixar" />
}
