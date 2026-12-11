import { DocumentExplorer } from './DocumentExplorer'

export function NfseDocumentsPage() {
  return <DocumentExplorer title="NFS-e - Nota Fiscal de Serviço Eletrônica" types={['nfse']} consultaHref="/nfse" />
}
