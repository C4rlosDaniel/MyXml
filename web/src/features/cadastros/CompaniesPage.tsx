import { Building2, CheckCircle2, FileKey2, Loader2, Pencil, Trash2, Upload } from 'lucide-react'
import { useCallback, useEffect, useRef, useState, type ChangeEvent } from 'react'
import { Button, Card, Input, Modal, Table, useToast, type Column } from '@/design-system'
import { useAuth } from '@/features/auth/AuthProvider'
import { useCompany } from '@/features/empresas/CompanyProvider'
import { formatDate, maskCnpj, onlyDigits } from '@/lib/masks'
import { ApiError } from '@/services/api.client'
import { isApiConfigured } from '@/services/config'
import { cadastrosService, type CompanyRecord } from '@/services/cadastros.service'

const emptyForm = { cnpj: '', razaoSocial: '', nomeExibicao: '', certValidade: '' }

export function CompaniesPage() {
  const { success, error: showError, info } = useToast()
  const { profile } = useAuth()
  const { refreshCompanies } = useCompany()
  // ADM/GESTOR gerenciam; CONTADOR legado (sem permissões granulares) mantém o
  // comportamento anterior; CONTADOR novo apenas consulta as empresas vinculadas.
  const canManage =
    profile?.role === 'admin' ||
    profile?.role === 'gestor' ||
    (profile?.role === 'contador' && profile.permissions == null)
  const [companies, setCompanies] = useState<CompanyRecord[]>([])
  const [loading, setLoading] = useState(true)
  const [modalOpen, setModalOpen] = useState(false)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [form, setForm] = useState(emptyForm)
  const [fileName, setFileName] = useState('')
  const [certFile, setCertFile] = useState<File | null>(null)
  const [password, setPassword] = useState('')
  const [validating, setValidating] = useState(false)
  const [validated, setValidated] = useState(false)
  const [deleting, setDeleting] = useState<CompanyRecord | null>(null)
  const [deletingCertificate, setDeletingCertificate] = useState<CompanyRecord | null>(null)
  const [deletingBusy, setDeletingBusy] = useState(false)
  const [deletingCertificateBusy, setDeletingCertificateBusy] = useState(false)
  const [saving, setSaving] = useState(false)
  const [savingStep, setSavingStep] = useState<'empresa' | 'certificado' | null>(null)
  const savingRef = useRef(false)

  const refresh = useCallback(async () => {
    setLoading(true)
    setCompanies(await cadastrosService.listAccessibleCompanies())
    setLoading(false)
  }, [])

  useEffect(() => { void refresh() }, [refresh])

  const openNew = () => {
    setEditingId(null)
    setForm(emptyForm)
    setFileName('')
    setCertFile(null)
    setPassword('')
    setValidated(false)
    setModalOpen(true)
  }

  const openEdit = (company: CompanyRecord) => {
    setEditingId(company.id)
    setForm({
      cnpj: company.cnpj,
      razaoSocial: company.razaoSocial,
      nomeExibicao: company.nomeExibicao,
      certValidade: company.certValidade,
    })
    setFileName('certificado.pfx')
    setValidated(true)
    setModalOpen(true)
  }

  const onFile = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    if (!file) return
    setFileName(file.name)
    setCertFile(file)
    setValidated(false)
  }

  const validateCertificate = async () => {
    if (!fileName) {
      showError('Selecione o certificado', 'Escolha o arquivo .pfx antes de validar.')
      return
    }
    if (!password.trim()) {
      showError('Senha obrigatória', 'Digite a senha do certificado.')
      return
    }
    setValidating(true)
    try {
      let dados = {
        cnpj: '',
        razaoSocial: '',
        validade: '2027-04-18T00:00:00Z',
      }
      if (isApiConfigured && certFile) {
        // A API lê o .pfx com cryptography; CNPJ/razão da empresa não vêm do A1.
        dados = await cadastrosService.previewCertificate(certFile, password)
      } else {
        await new Promise((resolve) => setTimeout(resolve, 800))
      }
      // Preenche automaticamente CNPJ/Razão Social pelo certificado; Nome de exibição fica manual.
      setForm((atual) => ({
        ...atual,
        cnpj: dados.cnpj || atual.cnpj,
        razaoSocial: dados.razaoSocial || atual.razaoSocial,
        certValidade: dados.validade ? dados.validade.slice(0, 10) : atual.certValidade,
      }))
      setValidated(true)
      success('Certificado validado!', 'CNPJ e Razão Social foram preenchidos pelo certificado. Confira e informe o Nome de exibição.')
    } catch (err) {
      showError('Não foi possível validar', err instanceof Error ? err.message : undefined)
    } finally {
      setValidating(false)
    }
  }

  const save = async () => {
    if (savingRef.current) return
    if (!form.cnpj.trim() || !form.razaoSocial.trim()) {
      showError('Dados incompletos', 'Valide o certificado ou preencha o CNPJ e a razão social.')
      return
    }

    const cnpjDigits = onlyDigits(form.cnpj)
    if (editingId === null) {
      const existente = companies.find((company) => company.cnpj === cnpjDigits)
      if (existente) {
        setEditingId(existente.id)
        setForm({
          cnpj: existente.cnpj,
          razaoSocial: existente.razaoSocial,
          nomeExibicao: existente.nomeExibicao,
          certValidade: existente.certValidade,
        })
        info(
          'CNPJ já cadastrado',
          certFile && password.trim()
            ? 'Vamos editar a empresa existente. Clique em Salvar empresa novamente para atualizar o certificado.'
            : 'Vamos editar a empresa existente. Clique em Salvar empresa novamente para confirmar.',
        )
        return
      }
    }

    savingRef.current = true
    setSaving(true)
    setSavingStep('empresa')

    try {
      let saved: CompanyRecord
      try {
        saved = await cadastrosService.saveCompany({
          id: editingId ?? crypto.randomUUID(),
          cnpj: cnpjDigits,
          razaoSocial: form.razaoSocial,
          nomeExibicao: form.nomeExibicao || form.razaoSocial,
          certValidade: form.certValidade,
        }, editingId === null)
      } catch (err) {
        showError('Não foi possível salvar a empresa', err instanceof Error ? err.message : undefined)
        return
      }

      if (isApiConfigured && certFile && password.trim()) {
        setSavingStep('certificado')
        try {
          await cadastrosService.uploadCertificate(saved.id, certFile, password)
          success('Empresa e certificado salvos!', 'O certificado está no cofre criptografado.')
        } catch (err) {
          showError('Empresa salva, mas o certificado falhou', err instanceof Error ? err.message : undefined)
        }
      } else {
        success('Empresa salva com sucesso!')
      }

      setModalOpen(false)
      await refresh()
      await refreshCompanies()
    } finally {
      savingRef.current = false
      setSaving(false)
      setSavingStep(null)
    }
  }

  const confirmDelete = async () => {
    if (!deleting || deletingBusy) return
    setDeletingBusy(true)
    try {
      await cadastrosService.deleteCompany(deleting.id)
      success('Empresa removida.')
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        info('Empresa já havia sido removida.')
      } else {
        showError('Não foi possível remover a empresa', err instanceof Error ? err.message : undefined)
        setDeletingBusy(false)
        return
      }
    }
    setDeleting(null)
    setDeletingBusy(false)
    await refresh()
    await refreshCompanies()
  }

  const confirmDeleteCertificate = async () => {
    if (!deletingCertificate || deletingCertificateBusy) return
    setDeletingCertificateBusy(true)
    try {
      await cadastrosService.deleteCertificate(deletingCertificate.id)
      success('Certificado removido.', 'A empresa e seus documentos foram mantidos.')
      setDeletingCertificate(null)
      await refresh()
      await refreshCompanies()
    } catch (err) {
      showError('Não foi possível remover o certificado', err instanceof Error ? err.message : undefined)
    } finally {
      setDeletingCertificateBusy(false)
    }
  }

  const columns: Column<CompanyRecord>[] = [
    {
      key: 'company',
      header: 'Empresa',
      render: (row) => (
        <div>
          <p className="font-medium text-txt-primary">{row.nomeExibicao || row.razaoSocial}</p>
          <p className="text-xs text-txt-muted">{row.razaoSocial}</p>
        </div>
      ),
    },
    { key: 'cnpj', header: 'CNPJ', render: (row) => <span className="tabular">{maskCnpj(row.cnpj)}</span> },
    {
      key: 'validade',
      header: 'Validade',
      render: (row) => (
        <div>
          <span>{row.certValidade ? formatDate(row.certValidade) : '—'}</span>
          {row.certificadoCompartilhado && !row.certificadoCadastrado && (
            <span className="block text-[11px] text-txt-muted">
              Usa o certificado de {row.certificadoOrigemNome || 'outra empresa da mesma raiz'}
            </span>
          )}
        </div>
      ),
    },
    {
      key: 'actions',
      header: 'Ações',
      render: (row) =>
        canManage ? (
            <div className="flex gap-1">
            <Button variant="ghost" size="icon" aria-label={`Editar ${row.nomeExibicao}`} onClick={() => openEdit(row)}>
              <Pencil className="h-4 w-4" />
              </Button>
              {row.certificadoCadastrado && (
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={`Remover certificado de ${row.nomeExibicao}`}
                  title="Remover certificado"
                  className="text-warning-fg"
                  onClick={() => setDeletingCertificate(row)}
                >
                  <FileKey2 className="h-4 w-4" />
                </Button>
              )}
              <Button variant="ghost" size="icon" aria-label={`Excluir ${row.nomeExibicao}`} title="Excluir empresa" className="text-danger-fg" onClick={() => setDeleting(row)}>
                <Trash2 className="h-4 w-4" />
              </Button>
          </div>
        ) : (
          <span className="text-xs text-txt-muted">—</span>
        ),
    },
  ]

  return (
    <div>
      <header className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div className="flex items-center gap-3">
          <span className="flex h-9 w-9 items-center justify-center rounded-sm bg-accent-soft text-primary-fg">
            <Building2 className="h-4 w-4" />
          </span>
          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-txt-primary">Empresas</h1>
            <p className="mt-1 text-sm text-txt-secondary">
              Cadastre a empresa já com o certificado digital — os dados são preenchidos automaticamente.
            </p>
          </div>
        </div>
        {canManage && (
          <Button onClick={openNew}><Upload className="h-4 w-4" /> Nova empresa com certificado</Button>
        )}
      </header>

      <Card className="p-4">
       <Table columns={columns} data={companies} isLoading={loading} rowKey={(row) => row.id} empty={<p className="py-10 text-center text-sm text-txt-muted">Nenhuma empresa acessível ao seu perfil.</p>} />
      </Card>

      <Modal
        open={modalOpen}
        onOpenChange={(open) => { if (!saving) setModalOpen(open) }}
        title={editingId ? 'Editar empresa' : 'Nova empresa com certificado'}
        size="lg"
        dismissable={!saving}
        footer={
          <>
            <Button variant="secondary" onClick={() => setModalOpen(false)} disabled={saving}>Cancelar</Button>
            <Button
              onClick={save}
              loading={saving}
              loadingText={savingStep === 'certificado' ? 'Enviando certificado...' : 'Salvando empresa...'}
            >
              Salvar empresa
            </Button>
          </>
        }
      >
        {saving && (
          <p className="mb-4 flex items-center gap-2 text-sm text-txt-secondary" role="status" aria-live="polite">
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            {savingStep === 'certificado'
              ? 'Enviando o certificado para o cofre criptografado...'
              : 'Salvando os dados da empresa...'}
          </p>
        )}
        <div className="grid gap-5 sm:grid-cols-2">
          <div className="rounded-sm border border-line bg-subtle p-4 sm:col-span-2">
            <div className="flex flex-wrap items-center gap-3">
              <label className="cursor-pointer">
                <input type="file" accept=".pfx,.p12" className="sr-only" onChange={onFile} disabled={saving} />
                <span className="inline-flex h-10 items-center gap-2 rounded-sm border border-line-strong bg-surface px-4 text-sm font-medium text-txt-primary hover:bg-hover">
                  <Upload className="h-4 w-4" /> Selecionar .pfx
                </span>
              </label>
              <span className="text-sm text-txt-secondary">{fileName || 'Nenhum arquivo selecionado'}</span>
              <Button variant="secondary" size="sm" loading={validating} loadingText="Validando..." onClick={validateCertificate} disabled={saving}>
                <CheckCircle2 className="h-4 w-4" /> Validar certificado
              </Button>
            </div>
            <div className="mt-3">
              <Input label="Senha do certificado" type="password" value={password} disabled={saving} onChange={(event) => setPassword(event.target.value)} />
            </div>
            {validated && (
              <p className="mt-3 flex items-center gap-1.5 text-xs text-success-fg">
                <CheckCircle2 className="h-3.5 w-3.5" /> Dados extraídos do certificado e preenchidos abaixo.
              </p>
            )}
          </div>

          <Input label="CNPJ" value={maskCnpj(form.cnpj)} disabled={saving} onChange={(event) => setForm({ ...form, cnpj: onlyDigits(event.target.value) })} />
          <Input label="Validade do certificado" placeholder="AAAA-MM-DD" value={form.certValidade} disabled={saving} onChange={(event) => setForm({ ...form, certValidade: event.target.value })} />
          <Input label="Razão social" containerClassName="sm:col-span-2" value={form.razaoSocial} disabled={saving} onChange={(event) => setForm({ ...form, razaoSocial: event.target.value })} />
          <Input label="Nome de exibição" containerClassName="sm:col-span-2" value={form.nomeExibicao} disabled={saving} onChange={(event) => setForm({ ...form, nomeExibicao: event.target.value })} />
        </div>
      </Modal>

      <Modal
        open={deletingCertificate !== null}
        onOpenChange={(open) => !open && !deletingCertificateBusy && setDeletingCertificate(null)}
        title="Remover certificado"
        description={`Remover o certificado de "${deletingCertificate?.nomeExibicao ?? ''}"?`}
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setDeletingCertificate(null)} disabled={deletingCertificateBusy}>
              Cancelar
            </Button>
            <Button variant="danger" onClick={confirmDeleteCertificate} disabled={deletingCertificateBusy}>
              {deletingCertificateBusy ? 'Removendo...' : 'Remover certificado'}
            </Button>
          </>
        }
      >
        <p className="text-sm text-txt-secondary">
          Somente o certificado será removido do cofre. A empresa, os documentos e o histórico serão mantidos.
          {profile?.role === 'gestor' && ' Os perfis vinculados perderão o acesso e as sincronizações futuras serão pausadas.'}
        </p>
      </Modal>

      <Modal
        open={deleting !== null}
        onOpenChange={(open) => !open && !deletingBusy && setDeleting(null)}
        title="Confirmar exclusão"
        description={`Excluir a empresa "${deleting?.nomeExibicao ?? ''}"?`}
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setDeleting(null)} disabled={deletingBusy}>
              Cancelar
            </Button>
            <Button variant="danger" onClick={confirmDelete} disabled={deletingBusy}>
              {deletingBusy ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Excluindo...
                </>
              ) : (
                'Excluir'
              )}
            </Button>
          </>
        }
      >
        <p className="text-sm text-txt-secondary">A empresa, o certificado, os vínculos e os documentos relacionados serão removidos. Esta ação não pode ser desfeita.</p>
      </Modal>
    </div>
  )
}
