import { useMemo, useState } from 'react'
import { FileText, ShieldCheck } from 'lucide-react'
import { Logo } from '@/components/Logo'
import { CnpjInput } from '@/components/CnpjInput'
import { Button, Card, Input, useToast } from '@/design-system'
import { useAuth } from './AuthProvider'
import { termsService } from '@/services/terms.service'
import { TERM_HASH, TERM_TEXT, TERM_TITLE, TERM_VERSION } from '@/content/terms'
import { isValidCnpj, isValidPersonName, onlyDigits } from '@/lib/masks'

interface Props {
  onAccepted: () => void | Promise<void>
}

export function TermsAcceptancePage({ onAccepted }: Props) {
  const { profile, signOut } = useAuth()
  const { success, error: showError } = useToast()
  const [accepted, setAccepted] = useState(false)
  const [name, setName] = useState('')
  const [cnpj, setCnpj] = useState(profile?.cnpjResponsavel ?? '')
  const [busy, setBusy] = useState(false)

  const profileCnpj = onlyDigits(profile?.cnpjResponsavel ?? '')
  const cnpjDigits = onlyDigits(cnpj)
  const cnpjValid = isValidCnpj(cnpjDigits)
  const cnpjMatchesProfile = profileCnpj.length === 14 ? cnpjDigits === profileCnpj : cnpjValid
  const nameValid = isValidPersonName(name)
  const canConfirm = accepted && nameValid && cnpjValid && cnpjMatchesProfile && !busy

  const cnpjError = useMemo(() => {
    if (!cnpjDigits) return undefined
    if (!cnpjValid) return 'CNPJ inválido.'
    if (profileCnpj.length === 14 && cnpjDigits !== profileCnpj) return 'O CNPJ deve ser o mesmo cadastrado no seu perfil.'
    return undefined
  }, [cnpjDigits, cnpjValid, cnpjMatchesProfile, profileCnpj])

  const nameError = useMemo(() => {
    if (!name.trim()) return undefined
    if (!nameValid) return 'Use apenas letras e espaços (mínimo 3 letras).'
    return undefined
  }, [name, nameValid])

  const handleConfirm = async () => {
    if (!canConfirm) return
    if (!profileCnpj) {
      showError('CNPJ do perfil não cadastrado', 'Peça ao administrador/gestor para cadastrar o CNPJ no seu perfil.')
      return
    }
    setBusy(true)
    try {
      await termsService.accept({
        accepted_name: name.trim(),
        accepted_cnpj: cnpjDigits,
        accepted: true,
        term_version: TERM_VERSION,
        term_hash: TERM_HASH,
      })
      try {
        sessionStorage.removeItem('myxml-welcome-pending')
      } catch {
        // Sem sessionStorage: ignora.
      }
      success('Termo aceito com sucesso.')
      await onAccepted()
    } catch (err) {
      showError('Não foi possível registrar o aceite', err instanceof Error ? err.message : undefined)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center px-4 py-8">
      <Card variant="raised" className="w-full max-w-5xl p-6 sm:p-8">
        <div className="flex flex-col gap-4 border-b border-line pb-5 sm:flex-row sm:items-start sm:justify-between">
          <div className="flex items-start gap-4">
            <Logo className="h-12 w-auto" />
            <div>
              <p className="text-xs font-semibold uppercase tracking-wider text-txt-muted">Primeiro acesso / atualização de termo</p>
              <h1 className="mt-1 text-2xl font-extrabold text-txt-primary">{TERM_TITLE}</h1>
              <p className="mt-2 max-w-3xl text-sm text-txt-secondary">
                Leia o documento abaixo. Para continuar, confirme o aceite, valide o CNPJ da empresa que você responde e informe seu nome.
              </p>
            </div>
          </div>
          <div className="rounded-sm border border-line bg-surface-alt px-3 py-2 text-xs text-txt-muted">
            <div><span className="font-semibold text-txt-secondary">Versão:</span> {TERM_VERSION}</div>
            <div className="mt-1"><span className="font-semibold text-txt-secondary">Conta:</span> {profile?.email}</div>
          </div>
        </div>

        <div className="mt-5 rounded-md border border-line bg-surface-alt p-4">
          <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-txt-primary">
            <FileText className="h-4 w-4 text-primary-fg" />
            Documento para leitura
          </div>
          <div className="max-h-[42vh] overflow-y-auto rounded-sm border border-line bg-surface p-4 text-sm leading-relaxed text-txt-secondary">
            {TERM_TEXT.split('\n').map((line, idx) => {
              const trimmed = line.trim()
              if (!trimmed) return <div key={idx} className="h-3" />
              const isPart = /^PARTE\s+\d+/i.test(trimmed)
              const isSection = /^\d+(\.\d+)*\.\s+/.test(trimmed)
              const isVersion = /^Vers[ãa]o\s+/i.test(trimmed)
              const isTitle = idx === 0
              if (isTitle || isPart) {
                return <p key={idx} className="mb-2 mt-2 text-sm font-extrabold text-txt-primary">{trimmed}</p>
              }
              if (isVersion) {
                return <p key={idx} className="mb-3 text-xs font-semibold text-txt-muted">{trimmed}</p>
              }
              if (isSection) {
                return <p key={idx} className="mb-2 mt-3 font-semibold text-txt-primary">{trimmed}</p>
              }
              return <p key={idx} className="mb-2 whitespace-pre-wrap">{trimmed}</p>
            })}
          </div>
        </div>

        <div className="mt-6 grid gap-5 lg:grid-cols-[1fr_auto]">
          <div className="space-y-4">
            <label className="flex items-start gap-3 rounded-sm border border-line p-3 text-sm text-txt-primary">
              <input
                type="checkbox"
                className="mt-1 h-4 w-4"
                checked={accepted}
                onChange={(e) => setAccepted(e.target.checked)}
              />
              <span>eu li e concordo com os termos aplicados a este documento</span>
            </label>

            <div className="grid gap-4 sm:grid-cols-2">
              <CnpjInput
                label="CNPJ da empresa que você responde"
                required
                placeholder="00.000.000/0000-00"
                value={cnpj}
                onValueChange={setCnpj}
                error={cnpjError}
                hint={profileCnpj ? 'CNPJ cadastrado no seu perfil (confirme para prosseguir).' : 'Nenhum CNPJ cadastrado no perfil. Peça ao administrador para cadastrar.'}
              />
              <Input
                label="Nome de quem está aceitando"
                placeholder="Nome completo"
                value={name}
                onChange={(e) => setName(e.target.value.replace(/[^\p{L} ]/gu, ''))}
                error={nameError}
                hint="Somente letras e espaços, mínimo 3 letras."
              />
            </div>
          </div>

          <div className="flex flex-col justify-end gap-3 lg:min-w-[260px]">
            <Button onClick={handleConfirm} disabled={!canConfirm} loading={busy} loadingText="Registrando..." className="w-full">
              <ShieldCheck className="h-4 w-4" /> Confirmar e prosseguir
            </Button>
            <Button variant="secondary" onClick={() => void signOut()} className="w-full">
              Sair
            </Button>
          </div>
        </div>
      </Card>
    </div>
  )
}
