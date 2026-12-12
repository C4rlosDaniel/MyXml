import { Clock3, KeyRound, LogOut, RefreshCw, ShieldAlert, TimerOff } from 'lucide-react'
import { useState } from 'react'
import { Logo } from '@/components/Logo'
import { Button, Card, Input, useToast } from '@/design-system'
import type { LicenseStatus } from '@/types'
import { useAuth } from './AuthProvider'

const content: Record<
  Exclude<LicenseStatus, 'ativo'>,
  { title: string; description: string; icon: typeof Clock3 }
> = {
  pendente: {
    title: 'Validar código de acesso',
    description:
      'Seu cadastro foi criado. Para acessar o sistema, informe o código de acesso gerado pelo administrador.',
    icon: Clock3,
  },
  bloqueado: {
    title: 'Acesso bloqueado',
    description:
      'Seu acesso foi suspenso pelo administrador. Entre em contato com o suporte para regularizar a situação.',
    icon: ShieldAlert,
  },
  expirado: {
    title: 'Período de uso encerrado',
    description:
      'Sua licença venceu. Solicite ao administrador uma renovação para voltar a utilizar o sistema.',
    icon: TimerOff,
  },
}

export function LicensePendingPage() {
  const { profile, license, refreshLicense, signOut, bindDevice } = useAuth()
  const { success, error: showError } = useToast()
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const status = (license?.status ?? 'pendente') as Exclude<LicenseStatus, 'ativo'>
  const config = content[status]
  const Icon = config.icon

  const handleRefresh = async () => {
    await refreshLicense()
    success('Status atualizado.')
  }

  const handleRedeem = async () => {
    if (code.trim().length < 4) {
      showError('Informe o código de acesso.')
      return
    }
    setBusy(true)
    try {
      await bindDevice(code.trim())
      await refreshLicense()
      try {
        sessionStorage.removeItem('myxml-welcome-pending')
      } catch {
        // Sem sessionStorage: ignora.
      }
      success('Código validado! Acesso liberado.')
    } catch (err) {
      showError('Código inválido', err instanceof Error ? err.message : undefined)
    } finally {
      setBusy(false)
    }
  }

  const handleSignOut = async () => {
    await signOut()
  }

  return (
    <div className="flex min-h-screen items-center justify-center px-4 py-12">
      <Card variant="raised" className="w-full max-w-lg p-8 text-center sm:p-10">
        <Logo className="mx-auto mb-7 h-16" />

        <div className="mx-auto mb-6 flex h-16 w-16 items-center justify-center rounded-full border border-warning-border bg-warning-soft text-warning-fg">
          <Icon className="h-7 w-7" aria-hidden="true" />
        </div>

        <h1 className="text-2xl font-extrabold text-txt-primary">{config.title}</h1>
        <p className="mx-auto mt-3 max-w-md text-sm leading-relaxed text-txt-secondary">
          {config.description}
        </p>

        <div className="mt-6 rounded-sm surface p-4 text-left text-sm">
          <p className="text-xs uppercase tracking-wider text-txt-muted">Conta</p>
          <p className="mt-1 font-semibold text-txt-primary">{profile?.email}</p>
          {license?.validUntil && (
            <p className="mt-3 text-xs text-txt-muted">
              Validade: {new Date(license.validUntil).toLocaleDateString('pt-BR')}
            </p>
          )}
        </div>

        {status === 'pendente' && (
          <div className="mt-6 text-left">
            <Input
              label="Código de acesso"
              placeholder="MYXML-XXXX-XXXX-XXXX-XXXX"
              value={code}
              autoComplete="one-time-code"
              onChange={(event) => setCode(event.target.value.toUpperCase())}
              onKeyDown={(event) => {
                if (event.key === 'Enter') void handleRedeem()
              }}
            />
            <Button
              className="mt-4 w-full"
              onClick={handleRedeem}
              loading={busy}
              loadingText="Validando..."
            >
              <KeyRound className="h-4 w-4" /> Validar código
            </Button>
          </div>
        )}

        <div className="mt-7 flex flex-col gap-3 sm:flex-row sm:justify-center">
          <Button variant="secondary" onClick={handleRefresh}>
            <RefreshCw className="h-4 w-4" /> Atualizar status
          </Button>
          <Button variant="secondary" onClick={handleSignOut}>
            <LogOut className="h-4 w-4" /> Sair
          </Button>
        </div>
      </Card>
    </div>
  )
}