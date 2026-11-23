import { zodResolver } from '@hookform/resolvers/zod'
import { ArrowRight, Eye, EyeOff, Lock, Mail, ShieldCheck } from 'lucide-react'
import { useState } from 'react'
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

const arteAlt =
  'Arte myfly: papel rasgado revelando o logo. Seu restaurante merece uma gestão que vai além do cardápio. Mais eficiência na operação. Mais visão para crescer.'

export function LoginPage() {
  const { signIn } = useAuth()
  const { success, error: showError } = useToast()
  const navigate = useNavigate()
  const [showPassword, setShowPassword] = useState(false)

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<FormData>({
    resolver: zodResolver(schema),
    defaultValues: { email: '', password: '' },
  })

  const onSubmit = async (data: FormData) => {
    try {
      await signIn(data.email, data.password)
      success('Bem-vindo de volta!', 'Acesso liberado ao painel MyXml.')
      navigate('/', { replace: true })
    } catch (err) {
      showError('Não foi possível entrar', err instanceof Error ? err.message : 'Tente novamente.')
    }
  }

  return (
    <main className="login-split">
      <section className="login-split__form" aria-label="Acesso à conta myfly">
        <div className="login-split__mancha login-split__mancha--superior" aria-hidden="true" />
        <div className="login-split__mancha login-split__mancha--inferior" aria-hidden="true" />

        <div className="login-split__card">
          <div className="login-split__logo" role="img" aria-label="myfly">
            <span className="login-split__logo-texto">
              <span className="login-split__logo-my">my</span>
              <span className="login-split__logo-fly">fly</span>
            </span>
            <span className="login-split__logo-barra" aria-hidden="true">
              <span />
              <span />
            </span>
          </div>

          <div className="login-split__cabecalho">
            <h1 className="login-split__titulo">Bem-vindo de volta</h1>
            <p className="login-split__subtitulo">Entre para acessar suas notas fiscais.</p>
          </div>

          <form className="login-split__formulario" onSubmit={handleSubmit(onSubmit)} noValidate>
            <div className="campo-login">
              <label className="campo-login__label" htmlFor="email">E-mail</label>
              <div className="campo-login__controle">
                <Mail
                  className="campo-login__icone"
                  size={20}
                  strokeWidth={1.8}
                  aria-hidden="true"
                />
                <input
                  className="campo-login__input"
                  id="email"
                  type="email"
                  autoComplete="email"
                  placeholder="voce@empresa.com.br"
                  aria-describedby="email-erro"
                  aria-invalid={errors.email ? 'true' : 'false'}
                  {...register('email')}
                />
              </div>
              <p className="campo-login__erro" id="email-erro" role="alert">
                {errors.email?.message}
              </p>
            </div>

            <div className="campo-login">
              <label className="campo-login__label" htmlFor="senha">Senha</label>
              <div className="campo-login__controle">
                <Lock
                  className="campo-login__icone"
                  size={20}
                  strokeWidth={1.8}
                  aria-hidden="true"
                />
                <input
                  className="campo-login__input campo-login__input--senha"
                  id="senha"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="current-password"
                  placeholder="Sua senha"
                  aria-describedby="senha-erro"
                  aria-invalid={errors.password ? 'true' : 'false'}
                  {...register('password')}
                />
                <button
                  className="campo-login__olho"
                  type="button"
                  aria-label={showPassword ? 'Ocultar senha' : 'Mostrar senha'}
                  onClick={() => setShowPassword((value) => !value)}
                >
                  {showPassword ? (
                    <EyeOff size={20} strokeWidth={1.8} aria-hidden="true" />
                  ) : (
                    <Eye size={20} strokeWidth={1.8} aria-hidden="true" />
                  )}
                </button>
              </div>
              <p className="campo-login__erro" id="senha-erro" role="alert">
                {errors.password?.message}
              </p>
            </div>

            <button
              className={`btn-login${isSubmitting ? ' is-loading' : ''}`}
              type="submit"
              disabled={isSubmitting}
              aria-busy={isSubmitting || undefined}
            >
              <span className="btn-login__texto">{isSubmitting ? 'Entrando…' : 'Entrar'}</span>
              <ArrowRight
                className="btn-login__seta"
                size={20}
                strokeWidth={1.8}
                aria-hidden="true"
              />
              <svg
                className="btn-login__spinner"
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
          </form>

          <div className="login-split__aviso">
            <ShieldCheck
              className="login-split__aviso-icone"
              size={20}
              strokeWidth={1.8}
              aria-hidden="true"
            />
            <p className="login-split__aviso-texto">
              Seu acesso é liberado pelo administrador do sistema.
            </p>
          </div>
        </div>
      </section>

      <section className="login-split__arte" aria-label="Arte da marca myfly">
        <img className="arte-login" src="/myfly-arte.png" alt={arteAlt} />
      </section>
    </main>
  )
}
