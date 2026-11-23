import { zodResolver } from '@hookform/resolvers/zod'
import { ChevronRight, Eye, EyeOff } from 'lucide-react'
import { useState, type MouseEvent } from 'react'
import { useForm } from 'react-hook-form'
import { useNavigate } from 'react-router-dom'
import { z } from 'zod'
import { useToast } from '@/design-system'
import { useAuth } from './AuthProvider'
import './login-split.css'

const schema = z.object({
  email: z.string().min(1, 'Informe seu e-mail.').email('E-mail inválido.'),
  password: z.string().min(1, 'Informe sua senha.'),
})

type FormData = z.infer<typeof schema>

const COOKIE_KEY = 'myxml-cookies-accepted'

function leuCookies(): boolean {
  try {
    return localStorage.getItem(COOKIE_KEY) === 'true'
  } catch {
    return false
  }
}

export function LoginPage() {
  const { signIn } = useAuth()
  const { success, error: showError } = useToast()
  const navigate = useNavigate()
  const [showPassword, setShowPassword] = useState(false)
  const [formError, setFormError] = useState('')
  const [cookiesAccepted, setCookiesAccepted] = useState(leuCookies)

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<FormData>({
    resolver: zodResolver(schema),
    defaultValues: { email: '', password: '' },
  })

  const onSubmit = async (data: FormData) => {
    setFormError('')
    try {
      await signIn(data.email, data.password)
      success('Bem-vindo de volta!', 'Acesso liberado ao painel MyXml.')
      navigate('/', { replace: true })
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Tente novamente.'
      setFormError(message)
      showError('Não foi possível entrar', message)
    }
  }

  const aceitarCookies = () => {
    try {
      localStorage.setItem(COOKIE_KEY, 'true')
    } catch {
      // Ambiente sem localStorage: apenas esconde o aviso nesta sessão.
    }
    setCookiesAccepted(true)
  }

  const soPlaceholder = (event: MouseEvent<HTMLAnchorElement>) => event.preventDefault()

  return (
    <main className="login-page">
      <section className="login-page__left" aria-label="Acesso à conta MyXml">
        <div className="login-card">
          <img className="login-card__logo" src="/logo.png" alt="MyXml — Notas fiscais" />

          <h1 className="login-card__title">Entre com a sua conta MyXml</h1>

          <form className="login-card__form" onSubmit={handleSubmit(onSubmit)} noValidate>
            <div className="login-card__field">
              <label className="sr-only" htmlFor="email">E-mail</label>
              <div className="login-card__control">
                <input
                  className="login-card__input"
                  id="email"
                  type="email"
                  autoComplete="email"
                  placeholder="voce@empresa.com.br"
                  aria-describedby="email-erro"
                  aria-invalid={errors.email ? 'true' : 'false'}
                  {...register('email')}
                />
              </div>
              <p className="login-card__error" id="email-erro" role="alert">
                {errors.email?.message}
              </p>
            </div>

            <div className="login-card__field">
              <label className="sr-only" htmlFor="senha">Senha</label>
              <div className="login-card__control">
                <input
                  className="login-card__input login-card__input--senha"
                  id="senha"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="current-password"
                  placeholder="Sua senha"
                  aria-describedby="senha-erro"
                  aria-invalid={errors.password ? 'true' : 'false'}
                  {...register('password')}
                />
                <button
                  className="login-card__toggle"
                  type="button"
                  aria-label={showPassword ? 'Ocultar senha' : 'Mostrar senha'}
                  onClick={() => setShowPassword((value) => !value)}
                >
                  {showPassword ? (
                    <EyeOff size={19} strokeWidth={1.8} aria-hidden="true" />
                  ) : (
                    <Eye size={19} strokeWidth={1.8} aria-hidden="true" />
                  )}
                </button>
              </div>
              <p className="login-card__error" id="senha-erro" role="alert">
                {errors.password?.message}
              </p>
            </div>

            <button
              className={`btn-primary${isSubmitting ? ' is-loading' : ''}`}
              type="submit"
              disabled={isSubmitting}
              aria-busy={isSubmitting || undefined}
            >
              <span>{isSubmitting ? 'Entrando…' : 'Continuar'}</span>
              <ChevronRight className="btn-primary__arrow" size={22} strokeWidth={2} aria-hidden="true" />
              <svg
                className="btn-primary__spinner"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.5"
                strokeLinecap="round"
                aria-hidden="true"
              >
                <circle cx="12" cy="12" r="9" strokeDasharray="42 14" />
              </svg>
            </button>

            {formError && (
              <p className="login-card__form-error" role="alert">
                {formError}
              </p>
            )}
          </form>

          <a className="login-card__forgot" href="#" onClick={soPlaceholder}>
            Esqueci minha senha
          </a>
        </div>
      </section>

      <section className="login-page__right" aria-label="Boas-vindas ao MyXml">
        <nav className="login-welcome__links" aria-label="Atalhos">
          <a href="#" onClick={soPlaceholder}>Site</a>
          <a href="#" onClick={soPlaceholder}>Painel do contador</a>
          <a href="#" onClick={soPlaceholder}>Suporte</a>
        </nav>

        <div className="login-welcome">
          <p className="login-welcome__hello">Bem-vindo ao MyXml!</p>
          <h2 className="login-welcome__headline">
            Suas notas fiscais,
            <br />
            organizadas e
            <br />
            na nuvem!
          </h2>
          <p className="login-welcome__smile">:)</p>
        </div>
      </section>

      {!cookiesAccepted && (
        <aside className="cookie-banner" role="region" aria-label="Aviso de cookies">
          <p>
            O MyXml utiliza cookies e tecnologias semelhantes para manter sua sessão, melhorar a
            experiência de uso e ajudar na segurança. Ao continuar, você concorda com o uso desses
            recursos conforme nossa{' '}
            <a href="#" onClick={soPlaceholder}>
              política de privacidade
            </a>
            .
          </p>
          <button className="cookie-banner__accept" type="button" onClick={aceitarCookies}>
            Aceitar
          </button>
          <button
            className="cookie-banner__close"
            type="button"
            aria-label="Fechar aviso de cookies"
            onClick={aceitarCookies}
          >
            ×
          </button>
        </aside>
      )}
    </main>
  )
}
