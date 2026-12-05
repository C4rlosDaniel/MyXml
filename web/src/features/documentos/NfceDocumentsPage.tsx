import { DocumentExplorer } from './DocumentExplorer'
export function NfceDocumentsPage() {
  return <DocumentExplorer title="NFC-e" subtitle="Consulta e organização de NFC-e. Use “Consulta completa” para executar a busca/atualização na SEFAZ." types={['nfce'] as any} consultaHref="/baixar" />
}
