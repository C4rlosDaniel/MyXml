# CONTEXTO - MyXML (infraestrutura e estado atual)

> Atualizado em 2026-12-10. Não contém segredos/tokens/certificados.

## Produto
- MyXML: consulta/organização de documentos fiscais (NF-e recebida DistDFe, NF-e emitida, NFC-e SEFAZ-SP, NFS-e). Sem emissão/cancelamento/transmissão SEFAZ.
- Stack: FastAPI (Python) + React/Vite + Supabase/Postgres/Storage + Render (API) + Vercel (front). VM Oracle Always Free disponível como alternativa.
- DANFE/DANFCE: representação gráfica **local** gerada a partir do XML autorizado armazenado (`brazilfiscalreport 1.5.0`, LGPL-3.0, sem nova dependência). Nenhum PDF é gravado no banco nem no Storage.

## Produção (estado atual)
- Front: https://myxml.myfly.store (Vercel, projeto `myfly`, branch `main`, deploy de produção READY mais recente: `dpl_3ZzT8JfEj4kRq4xTqCBaQTXxPER4`).
- Backend: Render web service `myxml-api` (srv-dc85ni68bjmc73cgotug), auto-deploy por push em `main`, deploy live atual: `dep-dcda9meifb1s73flf46g` (commit `d9228be`).
- Banco: Supabase projeto MyXml (sa-east-1, ref `ecauinnvvhkxavlgnwvl`). Migrations aplicadas até `0034_gestor_perfis_licencas_maquinas.sql` (aplicada em produção). `0028`/`0029_tags_pro.sql` permanecem como histórico local conforme docs/tags.
- Commit de referência em produção (API): `d9228be` (validação de código de licença para ativar acesso, sem vínculo de máquina).
- Dados reais (referência anterior): `document_index` com 705 documentos, todos `nfce`, 705 com XML, 0 em Resumo. NF-e recebida/emitida e NFS-e sem documentos no índice.

## Flags (produção)
- `DOCUMENT_INDEX_ENABLED=true` (consulta unificada ativa).
- `SEFAZ_THROTTLE_ENABLED=true` (throttle por CNPJ/empresa/tipo; camada única).
- `AUTO_SYNC_ENABLED=true` (worker/automação ativo; agendamentos por perfil ligados).
- `MANIFESTACAO_ENABLED=false` (sem transmissão; sem Ciência automática).
- `NFE_ENABLED=true` (`NFE_ENV=producao`), `NFSE_ENABLED=true` (`NFSE_ADN_ENV=homologacao`), `SPED_ENABLED=true`, `SPED_CAPTURE_ENABLED=false`.
- `system_settings` (key `automation`): `{"auto_sync_enabled":true,"manifestacao_enabled":false,"sefaz_throttle_enabled":true}`.
- Atenção: a regra original de "flags desligadas por padrão" foi alterada por pedido explícito do usuário para tornar o sistema funcional; manifestação continua desligada.

## Banco/migrations relevantes
- 0020 `document_index` (tabela física, triggers, backfill, RLS). Identidade `(company_id, document_type, document_key)`.
- 0021 `document_sync_state`.
- 0022 `nfe_notes.documento_nivel`.
- 0023 `document_sync_schedules` + `document_sync_jobs`.
- 0024 `document_manifest_events` (auditoria; sem transmissão).
- 0025 `sefaz_throttle_state` + `company_certificates.fingerprint_sha256` + `document_sync_schedules.pause_reason`.
- 0026 correção DT-003: revoga grants excessivos `anon/authenticated` em `sped_*`; `authenticated` só SELECT; `service_role` CRUD.
- 0027 `system_settings` para automação autorizável pela UI.
- RLS ativa nas tabelas novas; API usa `service_role`; endpoints filtram por `company_id`.
- CNPJs corrigidos via cadastro: Vila `30720420000103` (DV válido); Empório `30720420000294`; Lanchonete `07.053.106/0001-00`. Certificado A1 da Vila está na filial `0002` (divergência autorizada para teste letra B).

## Backend (API)
- Routers principais: `api/app/routers/{documents,notes,nfe,nfe_emitidas,nfse,download,sync,tags,empresas,auth,...}.py`.
- Consulta: `/documents` (legado, page_size máx. 50) e `/documents/query` (index). `/documents/query` aceita `q_field`, filtros e `valor_total`.
- DANFE local: `api/app/services/danfe_service.py` + `GET /documents/danfe/dados`, `GET /documents/danfe/pdf`, `POST /documents/danfe/zip` (limite 50). Bloqueios classificados: resumo, xml_ausente (retenção 100 dias), nao_autorizado, xml_invalido. QR Code e URL de consulta lidos de `infNFeSupl` do XML.
- Sync: `/sync/config`, `/sync/schedules`, `/sync/schedules/group`, `/sync/schedules/bulk` (POST/DELETE), `/sync/jobs`, `/sync/authorize` (POST/DELETE), `/sync/authorized-certificates`.
- NF-e recebida: `/nfe/*` com throttle/check; `GET /nfe/throttle`; `GET /nfe/certificate-check` (diagnóstico do A1: validade, emissor, ambiente detectado e teste de comunicação).
- Validação de CNPJ: `api/app/services/cnpj.py` (normalizar/validar DV/mascarar); usada no cadastro, upload de certificado e antes da consulta SEFAZ, sem avançar NSU em erro.
- Encoding: textos UTF-8 corrigidos na origem (`até`, `não`, `conclusão`); não há `verify=False`.
- SSL SEFAZ: `api/app/services/sefaz_ssl.py` carrega `certifi` + CAs do sistema + raiz ICP-Brasil v10, inclusive em contextos `truststore`.
- Throttle: `api/app/services/sefaz_throttle.py` (137/ultNSU==maxNSU => espera mínima; 656 => backoff+jitter; pausa após repetições; estado persistido).
- Worker: `api/app/workers/sync_worker.py` consome `document_sync_jobs` (4 tipos) e reenfileira agendamentos a cada 12h.
- Certificado: `api/app/services/certificate_vault.py` salva PFX cifrado + `fingerprint_sha256`.

## Front (web)
- Páginas: `/documentos/nfe` (abas Recebidas/Emitidas), `/documentos/nfce`, `/documentos/nfse`, `/notas` (Busca global), `/nfe`, `/nfe/emitidas`, `/configuracoes`, `/historico`, `/sped`, `/empresas`.
- Componente principal: `web/src/features/documentos/DocumentExplorer.tsx` (busca, filtros, drawer, chips, tags, Ver nota, colunas, export) — busca automática removida das consultas, centralizada em Configurações.
- `DanfeViewer.tsx`: cupom web por tipo, Baixar PDF, Consulta oficial (`urlChave` do XML); abre por cima do modal de detalhes (`z-[60]`).
- Busca automática: **somente em Configurações**; aceite dos termos uma vez (`myxml-automation-accepted`), múltipla escolha de certificados, desativação granular via `/sync/authorized-certificates`, mensagem `BUSCA AUTOMATICA ATIVADA`.
- Login: e-mail/senha + empresa selecionada no topo. Sem login por certificado.
- Topo: sininho de notificações e badge "Produção" removidos.
- Dashboard: KPIs reais, status do certificado A1, contagem por tipo, última consulta completa, situação dos documentos; páginas de 50 para carregar todos os documentos.
- Serviços: `web/src/services/{documents,documents,danfe,nfe,nfeEmitidas,sync,tags,cadastros}.service.ts`.

## Testes e validação
- API: 122 testes pytest (inclui CNPJ, DANFE, rejeição sem avanço de NSU, SSL, worker).
- Front: 19 testes Vitest; `tsc --noEmit` e `vite build` verdes.
- Deploy comprovado por commit no Render/Vercel e texto novo no bundle (não apenas `/health`).

## Perfis, permissões e código de licença (0034)

- Migration aditiva `0034_gestor_perfis_licencas_maquinas.sql` aplicada em produção (papel `gestor`, limites, `created_by`, permissões granulares, vínculos perfil-certificado, códigos de licença, máquinas/WebAuthn/auditoria).
- **Cadastros > Perfis** (ADM/GESTOR): ADM cria Gestor (define limite de Contadores) e também pode criar Contador; Gestor cria Contadores dentro do limite, vincula certificados/empresas e define permissões granulares.
- **Acesso por código (regra atual):** perfis Gestor/Contador novos nascem com licença **pendente**. Mesmo com e-mail e senha, o usuário só acessa após validar o **código de acesso** (uso único) gerado pelo ADM/Gestor. A validação ativa a licença. Perfis já ativos não são bloqueados.
- **Sem vínculo de máquina/cookie (por ora):** o gate de device binding/passkey está desativado no backend e no front (acesso por login + status da licença). A infraestrutura de máquina/WebAuthn permanece no banco/código para reativação futura.
- **UI de ações em Perfis:** menu de engrenagem (dropdown) por perfil com Editar, Bloquear/Ativar, Senha, Ver senha (admin), Novo código e Excluir (com confirmação).
- **Segurança:** backend valida role/permissões/escopo/ownership; Gestor não acessa dados de outro Gestor; CONTADOR sem permissão recebe 403.
- **Compatibilidade:** perfis antigos (ADM/CONTADOR) preservados (`permissions=null` = acesso legado).

## Pendências seguras
- Não enviar Ciência da Operação: depende de `MANIFESTACAO_ENABLED`, consentimento formal e homologação.
- Rotacionar segredos/tokens expostos fora do cofre; remover `token acess.txt` local. O service role key do Supabase foi exibido acidentalmente em log de diagnóstico — rotacionar.
- Política de retenção: não guardar XML/PDF com mais de 100 dias; PDF nunca persistido.
- Backfill de fingerprint é necessary apenas se houver certificado sem o campo; não expor segredos.
- Conferir na interface: DANFE de NF-e recebida com XML de terceiros e lote ZIP até 50.
