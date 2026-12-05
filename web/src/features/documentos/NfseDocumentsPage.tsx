import { DocumentExplorer } from './DocumentExplorer'
export function NfseDocumentsPage() {
  return <DocumentExplorer title="NFS-e" subtitle="Consulta e organização de NFS-e. Use “Consulta completa” para executar a busca/atualização." types={['nfse'] as any} consultaHref="/nfse" />
}
