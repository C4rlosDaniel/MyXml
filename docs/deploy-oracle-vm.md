# Deploy da API no Oracle Cloud Always Free (VM)

Este guia publica a API FastAPI (`api/`) em uma VM Always Free da Oracle Cloud, usando Docker + Caddy (HTTPS automático).

## Por que essa opção

- **Grátis** (dentro dos limites Always Free).
- **Sempre ligada**, adequada aos jobs em background (`BackgroundTasks`) usados por downloads/NF-e/NFS-e.
- Reaproveita o `api/Dockerfile` atual.

## Pré-requisitos

- Conta Oracle Cloud com VM Always Free criada (Ubuntu 22.04/24.04 recomendado).
- IP público da VM.
- Domínio apontando para o IP da VM (recomendado para HTTPS). Ex.: `api.seudominio.com`.
- Projeto Supabase configurado e migrations aplicadas.
- Front na Vercel (ou outro domínio) para configurar `CORS_ORIGINS`.

## 1) Criar a VM no Oracle Cloud

1. Compute > Instances > Create instance.
2. Imagem: **Ubuntu**.
3. Shape: **Always Free eligible** (Ampere/VM.Standard.A1.Flex, conforme disponibilidade).
4. Baixe/salve a chave SSH privada.
5. Garanta IP público.
6. Em Networking/Security List/NSG, libere entrada:
   - `22/tcp` (SSH)
   - `80/tcp` (HTTP)
   - `443/tcp` (HTTPS)

> Se `80/443` não abrirem, o Caddy não conseguirá emitir certificado.

## 2) Conectar por SSH

No PowerShell local:

```powershell
ssh -i C:\caminho\sua-chave.key ubuntu@SEU_IP_PUBLICO
```

## 3) Instalar Docker e Git na VM

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl git
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER
newgrp docker
docker --version
docker compose version
```

## 4) Clonar o projeto

```bash
git clone https://github.com/C4rlosDaniel/MyXml.git
cd MyXml
```

Para atualizar depois:

```bash
git pull
docker compose -f docker-compose.vm.yml up -d --build
```

## 5) Configurar `api/.env`

Crie o arquivo a partir do exemplo:

```bash
cp api/.env.example api/.env
nano api/.env
```

Configure pelo menos:

```env
SUPABASE_URL=https://SEU_PROJETO.supabase.co
SUPABASE_SERVICE_ROLE_KEY=...           # só no servidor
DATABASE_URL=...                         # se usado pelo seu fluxo
CORS_ORIGINS=https://myxml-app.vercel.app,https://seu-dominio-vercel.app
STORAGE_BUCKET=documentos

CERT_ENCRYPTION_KEY=UMA_CHAVE_FORTE_AQUI
MOCK_MODE=false
```

Importante:

- **Não** coloque `SUPABASE_SERVICE_ROLE_KEY` no front.
- `CERT_ENCRYPTION_KEY` é obrigatória quando `MOCK_MODE=false`.
- `CORS_ORIGINS` deve incluir exatamente o domínio do front.
- Se usar NFS-e/NF-e, configure também `NFSE_*`/`NFE_*` conforme `api/.env.example`.

## 6) Definir domínio da API

O `docker-compose.vm.yml` usa a variável `DOMAIN` para o Caddy.

Com domínio (recomendado, HTTPS automático):

```bash
export DOMAIN=api.seudominio.com
docker compose -f docker-compose.vm.yml up -d --build
```

Sem domínio (somente teste, HTTP):

```bash
export DOMAIN=:80
docker compose -f docker-compose.vm.yml up -d --build
```

Para persistir o domínio, você pode criar um `.env` na raiz do projeto:

```env
DOMAIN=api.seudominio.com
```

## 7) Verificar

```bash
docker compose -f docker-compose.vm.yml ps
docker compose -f docker-compose.vm.yml logs -f api
curl -i http://localhost:8000/health
```

Por fora da VM:

```powershell
curl.exe -i https://api.seudominio.com/health
```

Resposta esperada:

```json
{"status":"ok","mode":"live"}
```

## 8) Atualizar o front (Vercel)

No projeto Vercel do front, defina:

```env
VITE_API_URL=https://api.seudominio.com
VITE_FORCE_MOCK=false
```

Depois faça redeploy do front. O front usa `VITE_API_URL` em build time (`web/src/services/config.ts`).

## 9) Firewall da VM (Ubuntu)

Se usar UFW:

```bash
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
sudo ufw status
```

Também confira a Security List/NSG da Oracle Cloud.

## 10) Operação

Logs:

```bash
docker compose -f docker-compose.vm.yml logs -f --tail=200
```

Reiniciar:

```bash
docker compose -f docker-compose.vm.yml restart
```

Atualizar após `git pull`:

```bash
docker compose -f docker-compose.vm.yml up -d --build
```

Backup: faça backup do Supabase e de segredos/chaves (`CERT_ENCRYPTION_KEY`). A chave do cofre não pode ser perdida; sem ela, certificados salvos não podem ser descriptografados.

## Checklist de troubleshooting

- `curl /health` falha: `docker compose ... logs api`.
- `502` no Caddy: API não subiu ou falhou healthcheck.
- Erro de CORS no navegador: incluir domínio exato do front em `CORS_ORIGINS`.
- `CERT_ENCRYPTION_KEY é obrigatório`: definir chave em `api/.env` e `MOCK_MODE=false`.
- Certificado não envia: conferir `/health`, `company_members`, migration `0003_certificates_jobs.sql`, e logs da API.
- HTTPS não emite: DNS do domínio deve apontar para IP público da VM; portas 80/443 abertas.
