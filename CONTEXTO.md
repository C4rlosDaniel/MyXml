# CONTEXTO - MyXML (infraestrutura e estado atual)

> Atualizado em 2026-12-11 (varredura perfis/empresas/fechamento/etiquetas/consultas; correções de UTF-8, busca automática e retenção). Não contém segredos/tokens/certificados.

## Regra de texto/UTF-8 (obrigat?ria)
- Sempre usar acentuação correta em português (ex.: retenção, automática, disponíveis, após, mínimo, histórico).
- Garantir que os textos fiquem limpos, sem erros de UTF-8 e sem símbolos quebrados no meio da frase (ex.: caracteres corrompidos).
- Antes de concluir alterações de interface/texto, revisar ortografia e acentuação dos textos alterados.

## Retenção e responsabilidade (regra de produto)
- Os arquivos XML ficam disponíveis no sistema por 100 dias. Baixe e guarde suas notas antes desse prazo. Após 100 dias, o XML pode ser removido automaticamente; o registro mínimo pode ser mantido para histórico.
- Contagem da retenção: a partir do primeiro registro/baixamento no sistema (`created_at`). O worker executa limpeza/avisos de retenção em rotina diária best-effort (1x/dia).

## Produto
- MyXML: consulta/organização de documentos fiscais (NF-e recebida DistDFe, NF-e emitida, NFC-e SEFAZ-SP, NFS-e). Sem emissão/cancelamento/transmissão SEFAZ.
- Stack: FastAPI (Python) + React/Vite + Supabase/Postgres/Storage + Render (API) + Vercel (front). VM Oracle Always Free disponível como alternativa.
- DANFE/DANFCE: representação gráfica **local** gerada a partir do XML autorizado armazenado (`brazilfiscalreport 1.5.0`, LGPL-3.0, sem nova dependência). Nenhum PDF é gravado no banco nem no Storage.

## Produção (estado atual)
- Front: https://myxml.myfly.store (Vercel, projeto `myfly`, branch `main`, deploy de produção READY: `dpl_UKM64hm6ChvvDnVJaDRRJL5samWn`, commit `c1941d8`).
- Backend: Render web service `myxml-api` (srv-dc85ni68bjmc73cgotug), auto-deploy por push em `main`, deploy live atual: `dep-dcdbsot9fdbs73f68qm0` (commit `40f9cb8`, status `live`, health OK).
- Banco: Supabase projeto MyXml (sa-east-1, ref `ecauinnvvhkxavlgnwvl`). Migrations aplicadas até `0035_action_history.sql` (0035 aplicada em produção). `0028`/`0029_tags_pro.sql` permanecem como histórico local conforme docs/tags.
- Commits de referência: front `c1941d8` (histórico de ações); API `40f9cb8` (fix de import do histórico). Migration 0035 aplicada.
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
- 0034 perfis/licenças/máquinas (gestor/contador, código de acesso, pendente/ativo; device binding desativado por ora).
- 0035 `action_history` (histórico de ações): ator, ação, alvo, empresa, resultado, origem, detalhes JSON, IP; RLS sem acesso direto anon/authenticated (somente service_role/API).
- RLS ativa nas tabelas novas; API usa `service_role`; endpoints filtram por `company_id`.
- CNPJs corrigidos via cadastro: Vila `30720420000103` (DV válido); Empório `30720420000294`; Lanchonete `07.053.106/0001-00`. Certificado A1 da Vila está na filial `0002` (divergência autorizada para teste letra B).

## Atualizações recentes (2026-12-11)
- Busca automática: ordem de prioridade salva automaticamente ao subir/descer; textos/acentuação corrigidos em Configurações.
- NF-e/NFC-e/NFS-e: títulos das abas padronizados (`NF-e: Nota Fiscal Eletrônica`, `NFC-e: Nota Fiscal de Consumidor Eletrônica`, `NFS-e: Nota Fiscal de Serviço Eletrônica`).
- Consultas: colunas CNPJ/CPF emitente/destinatário mostram o número (CNPJ/CPF) como valor principal; nome fica como linha secundária.
- Perfis: correção no backend ao editar perfil (leitura correta dos vínculos empresa/certificado).
- Sync/worker: reforço para não executar `auto_cycle` sem config ativa; retenção integrada ao worker (1x/dia).
- Etiquetas/Fechamento: correções de textos quebrados (UTF-8/acentuação) em mensagens.
- Sem chamadas à SEFAZ produção nesta varredura.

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
- Histórico de ações (`/historico`): feed de cartões por dia, filtros (período/busca/categoria/resultado/empresa), painel de detalhes (Quem/O que/Quando/Resultado/De onde/IP com copiar), exportação CSV, deep link `?id=...`. IP visível só no detalhe e conforme papel (ADM todos; Gestor dele+contadores; Contador próprio).
- Serviços: `web/src/services/{documents,danfe,nfe,nfeEmitidas,sync,tags,cadastros,history}.service.ts`.

## Testes e validação
- API: 122+ testes pytest (inclui CNPJ, DANFE, rejeição sem avanço de NSU, SSL, worker, perfis/licenças). Histórico: import/boot validado; endpoints novos.
- Front: 19 testes Vitest; `tsc --noEmit` e `vite build` verdes.
- Deploy comprovado por commit no Render/Vercel e `/health` OK; último deploy API live após correção de import (`40f9cb8`).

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

## Atualização 2026-12-11 (NF-e blocos 1-8 base)

- **Bloco 1 (integridade):** migration 0041 aplicada (UNIQUE `(company_id,chave)` em `nfe_notes`; PK `nfe_sync_state` por `(company_id,ambiente)`). Relatório DB: 0 duplicatas. NSU por ambiente no runner.
- **Bloco 2 (validação):** `nfe_validation_service.py` (chave/DV/coerência, protocolo/cStat, assinatura; XSD quando houver schema local). Quarentena `nfe_xml_quarentena` (0042 aplicada) sem derrubar lote. Pasta `api/app/schemas_nfe/` para XSDs oficiais (pendente colocar arquivos).
- **Bloco 3 (manifestação/pendências):** `POST /nfe/manifestacao` (210200/210/220/240; 210240 exige justificativa). Ciência 210210 agenda pendência `xml_completo_pos_ciencia` para reconsulta; `nfe_reconciliacao_service` roda no worker (~30min).
- **Bloco 4 (eventos):** `_processar_evento` popula `nfe_eventos` (upsert idempotente por company+chave+tpEvento+nSeqEvento).
- **Bloco R (100 dias):** aviso UI de retenção 100 dias em Configurações; `retention_service.avisos_expurgo()` registra avisos 80/90/95 no `action_history`; expurgo XML 100 dias já existente.
- **Bloco 5/6 base:** `GET /sync/status`; alertas worker (certificado vencimento, retenção, pendências acumuladas, bloqueio 656). `POST /nfe/import-xml` (upload manual XML com validação/quarentena).
- **Bloco 8:** `docs/CHECKLIST_LIBERACAO_NFE.md` criado.
- **Validação:** `py_compile` OK nos módulos alterados. `pytest -q` não rodou no ambiente local (deps não instaladas).
- **SEFAZ real (autorizado):** tentativa de enfileirar job manual nfe_recebida para MF REPRES (***0101) via `document_sync_jobs` falhou por constraint `document_sync_jobs_mode_check` (não enfileirado). Jobs anteriores ainda registrados no contexto: recebida `69284eb2...`, emitida `285fbdee...` (status não reconsultado nesta rodada).
- **Pendências:** XSD oficial local; UI/painel de alertas completo; promoção resumo→completo pós-ciência ponta-a-ponta; ZIP/e-mail/ERP/SFTP; divergência ERPxSEFAZ; suíte/E2E homologação; não commitar `SpedPage.tsx`.
