import { useEffect, useState } from 'react'
import { FileText, Shield, Trash2 } from 'lucide-react'
import { Button, Card, Input, Modal, Skeleton, useToast } from '@/design-system'
import { termsService, type TermsAcceptance } from '@/services/terms.service'
import { maskCnpj } from '@/lib/masks'

function fmtDate(v: string | null) {
  if (!v) return '-'
  const d = new Date(v)
  if (Number.isNaN(d.getTime())) return v
  return d.toLocaleString('pt-BR')
}

export function TermsLicensesPage() {
  const { success, error: showError } = useToast()
  const [items, setItems] = useState<TermsAcceptance[]>([])
  const [loading, setLoading] = useState(true)
  const [deleteTarget, setDeleteTarget] = useState<TermsAcceptance | null>(null)
  const [adminPassword, setAdminPassword] = useState('')
  const [busy, setBusy] = useState(false)

  const load = async () => {
    setLoading(true)
    try {
      setItems(await termsService.list())
    } catch (err) {
      showError('Não foi possível carregar os termos assinados', err instanceof Error ? err.message : undefined)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { void load() }, [])

  const confirmDelete = async () => {
    if (!deleteTarget) return
    if (!adminPassword.trim()) {
      showError('Senha obrigatória', 'Informe a senha do ADM para excluir o registro.')
      return
    }
    setBusy(true)
    try {
      await termsService.remove(deleteTarget.id, adminPassword)
      success('Registro excluído.')
      setDeleteTarget(null)
      setAdminPassword('')
      await load()
    } catch (err) {
      showError('Não foi possível excluir', err instanceof Error ? err.message : undefined)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <div className="flex items-center gap-2">
          <Shield className="h-5 w-5 text-primary-fg" />
          <h1 className="text-2xl font-extrabold text-txt-primary">Termos e Licen?as</h1>
        </div>
        <p className="mt-2 text-sm text-txt-secondary">Registros de aceite dos termos. Somente o ADM pode visualizar esta ?rea.</p>
      </div>

      <Card className="p-4 sm:p-5">
        {loading ? (
          <div className="space-y-3">
            {Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-14 w-full" />)}
          </div>
        ) : items.length === 0 ? (
          <div className="flex flex-col items-center gap-3 rounded-sm surface p-10 text-center">
            <FileText className="h-8 w-8 text-txt-muted" />
            <p className="text-sm font-semibold text-txt-primary">Nenhum termo assinado</p>
            <p className="text-xs text-txt-muted">Quando um usuário aceitar o termo, o registro aparecerá aqui.</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[900px] text-sm">
              <thead>
                <tr className="border-b border-line text-left text-xs uppercase tracking-wider text-txt-muted">
                  <th className="px-3 py-3">Data/Hora</th>
                  <th className="px-3 py-3">Usuário</th>
                  <th className="px-3 py-3">E-mail</th>
                  <th className="px-3 py-3">Nome (assinatura)</th>
                  <th className="px-3 py-3">CNPJ</th>
                  <th className="px-3 py-3">Termo / Versão</th>
                  <th className="px-3 py-3">Ação</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => (
                  <tr key={item.id} className="border-b border-line/60 align-top">
                    <td className="px-3 py-3 whitespace-nowrap">{fmtDate(item.created_at)}</td>
                    <td className="px-3 py-3">{item.user_name || '-'}</td>
                    <td className="px-3 py-3">{item.user_email}</td>
                    <td className="px-3 py-3 font-medium text-txt-primary">{item.accepted_name}</td>
                    <td className="px-3 py-3 tabular-nums">{maskCnpj(item.accepted_cnpj)}</td>
                    <td className="px-3 py-3">
                      <div className="font-medium text-txt-primary">{item.term_title}</div>
                      <div className="text-xs text-txt-muted">{item.term_version}</div>
                    </td>
                    <td className="px-3 py-3">
                      <Button variant="ghost" size="sm" onClick={() => { setDeleteTarget(item); setAdminPassword('') }}>
                        <Trash2 className="h-4 w-4" /> Excluir
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Modal
        open={!!deleteTarget}
        onOpenChange={(open) => { if (!open) { setDeleteTarget(null); setAdminPassword('') } }}
        title="Excluir registro de aceite"
        description="Somente ADM pode excluir. Esta ação remove o registro do banco. Informe a senha do ADM para confirmar."
        footer={
          <>
            <Button variant="secondary" onClick={() => { setDeleteTarget(null); setAdminPassword('') }}>Cancelar</Button>
            <Button variant="danger" loading={busy} loadingText="Excluindo..." onClick={confirmDelete}>
              Excluir registro
            </Button>
          </>
        }
      >
        {deleteTarget && (
          <div className="space-y-4">
            <div className="rounded-sm border border-line bg-surface-alt p-3 text-sm">
              <div><span className="text-txt-muted">Usuário:</span> {deleteTarget.user_name || deleteTarget.user_email}</div>
              <div><span className="text-txt-muted">Assinatura:</span> {deleteTarget.accepted_name}</div>
              <div><span className="text-txt-muted">CNPJ:</span> {maskCnpj(deleteTarget.accepted_cnpj)}</div>
              <div><span className="text-txt-muted">Versão:</span> {deleteTarget.term_version}</div>
            </div>
            <Input
              label="Senha do ADM"
              type="password"
              value={adminPassword}
              onChange={(e) => setAdminPassword(e.target.value)}
              placeholder="Digite sua senha de administrador"
            />
          </div>
        )}
      </Modal>
    </div>
  )
}
