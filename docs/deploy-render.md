# Deploy da API no Render

Este guia publica a API FastAPI (`api/`) no Render usando o `Dockerfile` existente.

## Importante (plano grátis)

- O plano **free** do Render pode **dormir após inatividade**.
- Esta API usa `BackgroundTasks` para downloads/NF-e/NFS-e; se o serviço dormir/reiniciar durante um job, o job pode ser interrompido.
- Para jobs longos e confiáveis, prefira um serviço sempre ligado (VM/pago).

## Opção A — Blueprint (`render.yaml`)

1. Acesse https://dashboard.render.com/
2. **New +** > **Blueprint**.
3. Conecte o repositório GitHub `C4rlosDaniel/MyXml`.
4. O Render detectará `render.yaml` na raiz.
5. Preencha as variáveis marcadas como `sync: false` (segredos/configs).
6. Crie o serviço.

## Opção B — Web Service manual (Docker)

1. Acesse https://dashboard.render.com/
2. **New +** > **Web Service**.
3. Conecte o repositório GitHub.
4. Configure:
   - **Name**: `myxml-api` (ou outro)
   - **Root Directory**: `api`
   - **Runtime**: `Docker`
   - **Instance Type**: `Free` (ou pago, se quiser sempre ligado)
   - **Health Check Path**: `/health`
5. Adicione variáveis de ambiente (Environment).

## Variáveis de ambiente necessárias

```env
MOCK_MODE=false
SUPABASE_URL=https://SEU_PROJETO.supabase.co
SUPABASE_SERVICE_ROLE_KEY=...          # só no servidor
DATABASE_URL=...                        # se aplicável
CORS_ORIGINS=https://seu-front.vercel.app
STORAGE_BUCKET=documentos
CERT_ENCRYPTION_KEY=UMA_CHAVE_FORTE
```

Opcionais (conforme uso):

```env
ALERT_WEBHOOK_URL=
NFSE_ENABLED=false
NFSE_ADN_ENV=homologacao
NFE_ENABLED=false
NFE_ENV=homologacao
```

## Verificação

Após o deploy, teste:

```powershell
curl.exe -i https://SEU-SERVICO.onrender.com/health
```

Resposta esperada: `{"status":"ok","mode":"live"}`.

## Atualizar o front (Vercel)

No Vercel, configure:

```env
VITE_API_URL=https://SEU-SERVICO.onrender.com
VITE_FORCE_MOCK=false
```

Faça redeploy do front. O `VITE_API_URL` é usado em build time.

## Troubleshooting

- **Build falha**: veja logs do Render; confirme que `api/Dockerfile` builda localmente.
- **App crasha ao iniciar**: `CERT_ENCRYPTION_KEY` é obrigatório com `MOCK_MODE=false`.
- **CORS no navegador**: inclua o domínio exato do front em `CORS_ORIGINS`.
- **Certificado não envia**: confira `/health`, `company_members`, migration `0003_certificates_jobs.sql`, e logs.
- **Job/download interrompido**: serviço free pode ter dormido/reiniciado; considere plano pago/sempre ligado.