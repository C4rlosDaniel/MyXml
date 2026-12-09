import { KeyRound, Loader2, LogOut, RefreshCw, ShieldCheck } from 'lucide-react'
import { useState } from 'react'
import { Logo } from '@/components/Logo'
import { Button, Card, Input, useToast } from '@/design-system'
import { useAuth } from './AuthProvider'

export function DeviceBindingPage() {
  const {
    profile,
    deviceLoading,
    deviceError,
    bindDevice,
    refreshDevice,
    signOut,
  } = useAuth()
  const { success, error: showError } = useToast()
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState<'code' | 'refresh' | null>(null)

  const handleCode = async () => {
    if (code.trim().length < 4) {
      showError('Informe o código de licença.')
      return
    }
    setBusy('code')
    try {
      await bindDevice(code.trim())
      setCode('')
      success('Dispositivo autenticado!')
    } catch (err) {
      showError('Não foi possível validar o código', err instanceof Error ? err.message : undefined)
    } finally {
      setBusy(null)
    }
  }

  const handleRefresh = async () => {
    setBusy('refresh')
    try {
      await refreshDevice()
    } finally {
      setBusy(null)
    }
  }

  if (deviceLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <Loader2 className="h-6 w-6 animate-spin text-primary-fg" aria-label="Verificando dispositivo" />
      </div>
    )
  }

  return (
    <main className="flex min-h-screen items-center justify-center px-4 py-12">
      <Card variant="raised" className="w-full max-w-lg p-8 sm:p-10">
        <Logo className="mx-auto mb-7 h-16" />
        <div className="mx-auto mb-6 flex h-16 w-16 items-center justify-center rounded-full border border-warning-border bg-warning-soft text-warning-fg">
          <ShieldCheck className="h-7 w-7" aria-hidden="true" />
        </div>
        <h1 className="text-center text-2xl font-extrabold text-txt-primary">
          Código de licença
        </h1>
        <p className="mx-auto mt-3 max-w-md text-center text-sm leading-relaxed text-txt-secondary">
          Informe o código de licença recebido do administrador. Após a validação, este
          dispositivo ficará autenticado e o código será inutilizado.
        </p>

        {deviceError && (
          <div className="mt-5 rounded-sm border border-danger-border bg-danger-soft p-3 text-sm text-danger-fg">
            {deviceError}
            <div className="mt-3">
              <Button size="sm" variant="secondary" onClick={handleRefresh} loading={busy === 'refresh'}>
                <RefreshCw className="h-4 w-4" /> Tentar novamente
              </Button>
            </div>
          </div>
        )}

        <div className="mt-6">
          <Input
            label="Código de licença"
            placeholder="MYXML-XXXX-XXXX-XXXX-XXXX"
            value={code}
            autoComplete="one-time-code"
            onChange={(event) => setCode(event.target.value.toUpperCase())}
            onKeyDown={(event) => {
              if (event.key === 'Enter') void handleCode()
            }}
          />
          <Button
            className="mt-4 w-full"
            onClick={handleCode}
            loading={busy === 'code'}
            loadingText="Validando..."
          >
            <KeyRound className="h-4 w-4" /> Validar código
          </Button>
        </div>

        <div className="mt-6 flex items-center justify-between gap-3 border-t border-line pt-4">
          <p className="min-w-0 truncate text-xs text-txt-muted">{profile?.email}</p>
          <Button variant="ghost" size="sm" onClick={signOut}>
            <LogOut className="h-4 w-4" /> Sair
          </Button>
        </div>
      </Card>
    </main>
  )
}
