import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, Card, useToast } from '@/design-system'
import { Upload } from 'lucide-react'
import { useCertificate } from '../certificados/CertificateProvider'
import { useAuth } from './AuthProvider'

export function CertificateSelectPage() {
  const { signOut } = useAuth()
  const {
    certificates,
    selectedCertificate,
    selectCertificate,
    hasCertificate,
    refreshCertificates,
    loading,
  } = useCertificate()
  const navigate = useNavigate()
  const { success, error: showError } = useToast()
  const [uploading, setUploading] = useState(false)

  useEffect(() => {
    void refreshCertificates()
  }, [refreshCertificates])

  const handleSelect = async (fingerprint: string) => {
    selectCertificate(fingerprint)
    success('Certificado selecionado', 'Você está logado com este certificado.')
    navigate('/', { replace: true })
  }

  const handleSignOut = async () => {
    await signOut()
    localStorage.removeItem('myxml-selected-certificate')
    navigate('/', { replace: true })
  }

  if (loading) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-5">
        <Card className="p-6">
          <div className="flex flex-col items-center gap-3">
            <Upload className="h-8 w-8 animate-spin text-primary-fg" />
            <p className="text-sm text-txt-muted">Carregando certificados…</p>
          </div>
        </Card>
      </div>
    )
  }

  return (
    <main className="min-h-screen flex flex-col items-center justify-center p-6 bg-app">
      <div className="w-full max-w-md space-y-6">
        <div className="flex flex-col items-center gap-3">
          <div className="flex h-12 w-12 items-center justify-center rounded-full bg-accent-soft text-primary-fg">
            <Upload className="h-6 w-6" />
          </div>
          <h1 className="text-2xl font-semibold text-txt-primary">Escolha o certificado</h1>
          <p className="text-sm text-txt-muted text-center">
            Selecione o certificado digital A1 que deseja usar nesta sessão.
          </p>
        </div>

        <Card className="p-5">
          {certificates.length === 0 ? (
            <div className="space-y-4">
              <p className="text-sm text-txt-muted">
                Nenhum certificado cadastrado para o seu perfil.
              </p>
              <Button
                className="w-full"
                onClick={() => navigate('/empresas')}
                disabled={uploading}
                loading={uploading}
              >
                Cadastrar primeiro certificado
              </Button>
              <p className="text-[11px] text-txt-muted">
                Você precisará cadastrar um certificado A1 antes de acessar o sistema.
              </p>
            </div>
          ) : (
            <>
              <p className="text-xs font-semibold uppercase tracking-wider text-txt-muted mb-3">
                Certificados disponíveis
              </p>
              <div className="space-y-2">
                {certificates.map((cert) => {
                  const isSelected = cert.fingerprintSha256 === selectedCertificate?.fingerprintSha256
                  return (
                    <Button
                      key={cert.fingerprintSha256}
                      type="button"
                      variant={isSelected ? 'primary' : 'ghost'}
                      className={`w-full justify-between ${isSelected ? 'bg-accent-soft border-accent' : ''}`}
                      onClick={() => handleSelect(cert.fingerprintSha256)}
                    >
                      <div className="flex-1 truncate">
                        <p className="font-medium text-txt-primary">
                          {cert.razaoSocial}
                        </p>
                        <p className="text-xs text-txt-muted">
                          CNPJ {cert.cnpj} · Válido até {cert.validoAte ?? '—'}
                        </p>
                      </div>
                      {isSelected && (
                        <span className="text-xs text-primary-fg font-medium">Selecionado</span>
                      )}
                    </Button>
                  )
                })}
              </div>
            </>
          )}
        </Card>

        <div className="flex items-center gap-2">
          <Button variant="ghost" onClick={handleSignOut} className="w-full text-danger-fg">
            Sair da conta
          </Button>
        </div>
      </div>
    </main>
  )
}
