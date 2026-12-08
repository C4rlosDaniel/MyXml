# Decisões técnicas — MyXml (Etiquetas + Papéis NF-e)

> Formato exigido pelo processo: decisão, alternativas, motivo, impacto, como reverter.

## D001 — Papéis NF-e (Emitidas / Recebidas / Transporte / Citadas)

**Contexto:** NF-e com CNPJ da empresa como emitente, destinatário, transportador
ou apenas citado (autXML/local de retirada/entrega/teu).

**Decisão:** modelar `document_index.papeis text[]` (array de papéis) + coluna
derivada `document_index.aba` (`recebida | emitida | transporte | citada`), com
`document_type` mantendo `nfe`/`nfce` e a identidade `(company_id, document_type,
document_key)`.

**Alternativas:**
- (A) Guardar papéis apenas no `nfe_notes`/`nfe_emitidas_notes`/storage (sem nova
  coluna no `document_index`).
- (B) Guardar `papeis` no `document_index` + `aba` derivada.

**Motivo:** Fonte única e indexada para listagem por aba; evita joins repetidos;
mantém `document_type` estável e a identidade intacta.

**Impacto:** migration 0030 aditiva (nullable; 0028/0029 já ocupados por sync/tags);
backfill via script dry-run; listagens novas por aba.

**Como reverter:** dropar colunas `papeis`/`aba` (adição reversível) e reverter
runner; dados históricos permanecem em `nfe_notes`.

## D002 — Precedência de papéis

**Decisão:** `Emitidas > Recebidas > Transporte > Citadas`.

**Motivo:** emitir > receber > transportar > citar é a ordem de relevância operacional.

## D003 — Nota em Resumo (`resNFe`)

**Decisão:** resumo não tem `tpTransp`/`autXML`; nunca classifica como
Transporte/Citada por suposição. Papéis só a partir do XML completo (`docZip`/`nfeProc`).

## D004 — Ordenação/filtros por Valor

**Decisão:** ordenação server-side com allowlist (`issue_desc`, `issue_asc`,
`valor_desc`, `valor_asc`), desempate por `id` e `valor` já indexado no
`document_index`. `valor_total` é sempre o total do conjunto filtrado — inclusive
quando o filtro é por aba, o que entrega contagem e total por aba (uma chamada
por aba no cliente).

**Alternativas:** endpoint agrupado `totais_por_aba` (mais uma query por aba no
servidor); agregação no cliente (imprecisa com paginação).

**Motivo:** menor superfície de mudança, sem consultas extras para todas as abas.

**Impacto:** `/documents/query?aba=...&sort=valor_desc` responde itens/total/
valor_total da aba.

**Como reverter:** remover os valores de `sort` do allowlist e o parâmetro `aba`
(ambos opcionais, retrocompatíveis).

## D005 — Colunas fixas

**Decisão:** checkbox, Ver nota, Etiquetar não removíveis.

## D006 — Bibliotecas de colunas

**Decisão:** TanStack Table e @dnd-kit NÃO estão instalados no projeto e a
instalação não é necessária. Alternativa leve acessível: tabela própria do
design-system (largura por coluna), popover de colunas custom (busca, seções,
mostrar/ocultar, restaurar padrões), reordenação por HTML5 drag & drop,
redimensionamento por pointer events e cabeçalhos com botões (teclado/ARIA).

**Impacto:** sem novas dependências; comportamento previsível e testável.

**Como reverter:** a lógica fica isolada em `DocumentExplorer` + `Table`
(`size`/drag opcionais), sem afetar outras telas.

## D007 — Persistência de preferências de colunas

**Decisão:** chave versionada `myxml-cols-v3-<userId>-<tipos>-<aba>` guarda a
ordem/visibilidade; `<chave>:widths` guarda larguras. Versão anterior (v2) é
ignorada de forma limpa, voltando aos padrões.

## D008 — Backfill de papéis

**Decisão:** script `scripts/backfill_document_papeis_dryrun.py` (dry-run por
padrão; `--apply` explícito), somente leitura de XML no Storage e atualização
idempotente. Papéis só são promovidos (união), nunca rebaixados; resumo não
classifica. Execução em produção depende de confirmação do usuário.

## D009 — Sem "selecionar todas" nas consultas

**Decisão:** remover o banner "Selecionadas N desta página. Selecionar todas as M?"
e o checkbox "Selecionar todas" de todas as telas de consulta (DocumentExplorer).
A seleção é sempre explícita, por linha.

**Motivo:** o usuário já tem limite definido de processamento por vez; processar o
filtro inteiro sobrecarrega o sistema e foge do fluxo aprovado.

**Impacto:** `BulkSelectionBanner` removido do front; `ApplyTagsPayload` continua
aceitando `filter + excludeIds` por compatibilidade com a API, mas a UI não envia
mais esse modo. Downloads/etiquetas usam apenas os itens marcados.

**Como reverter:** reintroduzir o componente e o estado `allFiltered` (o backend
permanece compatível).

## D010 — Ajustes no trigger da migration 0030

**Decisão:** função `document_index_set_default_aba()` com
`set search_path = public, pg_temp` (invoker, sem consultas internas).

**Impacto:** nenhum dado alterado; migration segue idempotente.

## D011 — Filtros avançados por tipo e etiquetas com diff exato

**Contexto:** NFC-e, NF-e e NFS-e precisam de filtros próprios, sem campos que
não existem no XML do tipo, e de operações de etiqueta verificáveis por nota.

**Decisão:**

- `documentConfig` define uma lista independente por `DocumentType`; `FilterDrawer`
  usa seções `Principais`, `Avançados`, `Etiquetas`, controles uniformes,
  período `Hoje`, `Ontem`, `Últimos 7 dias`, `Mês atual`, `Mês anterior`,
  `Personalizado`, chips removíveis e rodapé `Limpar filtros` / `Aplicar`.
  O período inicial de 90 dias não conta como filtro ativo. URL, chips e colunas
  usam a mesma fonte `FilterValues`. Esc fecha e devolve o foco; o drawer tem
  foco preso. `sanitizeFilterValues` remove parâmetros não permitidos para o
  tipo/taba. Capabilities e `manifestacao_enabled` vêm de `GET /documents/facets`;
  nada é habilitado só por migration local.
- **NFC-e:** `status=autorizada|cancelada|denegada`, `numero`, `serie`, `valor`,
  período `emitida_em|autorizada_em|created_at`, `chave`, `consumidor_documento`
  (CPF/CNPJ), `forma_pagamento`, `origem`. Sem CFOP e sem finalidade.
- **NF-e recebida/emitida:** `status=autorizada|cancelada|denegada`, `numero`,
  `serie`, `emitente`/`destinatario`, `valor`, período `emitida_em|created_at`,
  `chave`, `cfop`, `finalidade`, `tipo_operacao`, `natureza_operacao`, `eventos`,
  `nivel`, `modalidade_frete`, `origem`. NF-e recebida, taba Transporte:
  `transportador`. Taba Citadas: `citada_como`. `manifestacao` só aparece na
  taba Recebidas quando `manifestacao_enabled=true`; produção permanece
  `MANIFESTACAO_ENABLED=false`.
- **NFS-e:** `status=autorizada|cancelada|substituida` (`autorizada` exibe **Normal**; `normal` normaliza para `autorizada`),
  `numero`, `valor`, período `emitida_em|competencia|created_at`, `chave`
  (chave/código de verificação), `prestador`, `tomador`, `intermediario`,
  `municipio`, `codigo_servico`, `iss_retido`, `aliquota`. Sem CFOP, sem
  finalidade e sem série.
- **Servidor:** `/documents/query` valida allowlist por tipo/taba, status,
  datas, numéricos, `q_field`, `date_field`, paginação e ordenação `id`; soma
  `valor_total` e `total` sobre todo o conjunto filtrado; `GET /documents/facets`
  devolve opções dinâmicas com `value`, `label`, `count`, sempre por `company_id`.
  Filtros da migration 0031 respondem 409 até a coluna existir; capabilities
  desligam a UI. Legado `/documents`, `/notas`, RLS, `company_id`, dados existentes
  e as 705 NFC-e permanecem.
- **Migration 0031 aditiva:** `autorizada_em`, `formas_pagamento`,
  `consumidor_documento`, `tipo_operacao`, `natureza_operacao`, `modalidade_frete`,
  `transportador_cnpj`, `transportador_nome`, `citada_como`, `competencia`,
  `municipio_incidencia`, `codigo_servico`, `iss_retido`, `aliquota`,
  `prestador_nome`, `tomador_nome`, `intermediario_cnpj`, `intermediario_nome`;
  índices por empresa; `denegada`; `substituida`. Enriquecimento tolerante lê
  somente XML já armazenado; não há chamada SEFAZ/ADN, emissão, cancelamento,
  transmissão, production migration ou backfill nesta entrega. Backfill existente
  recebe `--apply` explícito e permanece dry-run por padrão; backup antes de
  aplicar. Rollback `supabase/rollbacks/0031_document_index_filtros_down.sql`.
- **Etiquetas B1/B2:** cada chip tem `x` com
  `Remover etiqueta {nome} da nota {número}`; remoção otimista com toast
  `Etiqueta removida`, `Desfazer`, reversão em erro; `+N` lista todas; detalhes
  incluem `+ Etiqueta`. Auditoria em `document_tag_events`. `POST
  /documents/tags/selection-state` retorna `count` por `tagId` + `total`;
  `checked` / `mixed` / `unchecked` é derivado (`count=0`, `0<count<total`,
  `count=total`; exibição `count de total`, ex. `2 de 3`); `POST
  /documents/tags/apply` aceita legado `tagIdsToAdd` / `tagIdsToRemove` ou
  `changes` por etiqueta `{tagId, action:add|remove, documentIds?}`;
  `documentIds` restringe refs exatas e, sem ele, usa `documentIds` global.
  `preparar_changes` calcula apenas mudanças reais, `summary` e `undo` exato;
  `apply_document_tag_changes(uuid,jsonb,uuid)` aplica e audita somente vínculos
  alterados, idempotente, até 100 refs, síncrono; sem `select all`. Botão único
  `Adicionar X a N nota(s)`, `Remover X de N nota(s)`,
  `Aplicar alterações (+A / −R)`, `Aplicar alterações` (desabilitado sem diff);
  resposta `Nenhuma alteração efetiva`. `Nova etiqueta`, `Gerenciar etiquetas`,
  busca, `Desmarcar seleção`. Resposta/summary do servidor é fonte da verdade.

**Exclusões (ADENDO, removidas do código, URL, testes, migration e filtros; não
são filtros em nenhum tipo):** PDV; operador/PDV; Contingência (`tp_emis` como
filtro); rejeitada; pendente; inutilizada; `rejeitada`/`pendente`/`inutilizada`;
cStat de rejeição; loja/filial; NFC-e CFOP; NFC-e finalidade; NFS-e CFOP;
NFS-e finalidade; NFS-e série. Situações `autorizada`, `cancelada`, `denegada`,
`substituida` e `normal`→`autorizada` são as únicas permitidas; `substituida`
só NFS-e; `denegada` não é rejeitada. Itens legados de rejeitada em telas que
não são filtros de DocumentExplorer não são reintroduzidos. Flags de produção
não mudam: `MANIFESTACAO_ENABLED=false`; sem eventos de manifestação;
`NFSE_ADN_ENV`/`NFSE_ENABLED` inalterados; sem secrets.

**Motivo:** evitar filtros sem fonte real, campos por tipo incompatíveis,
contagens aproximadas, perda de etiqueta em lote e operações não auditáveis;
manter servidor como verdade e preservar histórico.

**Pendente (não executado):** aplicar migration 0031; backfill dry-run revisado e
`--apply` autorizado; validar NF-e recebida/emitida e NFS-e reais; responsividade
1366/1024/390 claro/escuro; rotacionar service role key; remover
`token acess.txt`. Typecheck, lint (`npm run lint`, `noUnusedLocals` /
`noUnusedParameters`), Vitest 47, pytest 155, `npm run build`.

**Como reverter:** rollback 0031 sem remover dados de outras migrations; se já
houver situações novas, tratar registros por processo separado antes de restaurar
checks; restaurar código anterior. Não reverter checks/filters de forma silenciosa.

---

## D012 — Visão geral sem valores padrão + matriz/filial por CNPJ com certificado compartilhado

**Contexto / diagnóstico (Etapa 0, somente código; nenhuma query de produção):**

- `DashboardPage` iniciava `docs=[]`, `total=0`, `certInfo=null`, `autoSync=false`
  e `certCheck=null`, mas renderizava `0`, `formatCurrency(0)`, `Inativa`,
  `Nao cadastrado`, `Ative em Configuracoes`, `Cadastre em Cadastros`, `Vencido`,
  `Ativo`, `Validade nao informada`, `Vence em...` como se fossem resposta real.
  `loading` era global; não distinguia `loading`/`loaded`/`error`; troca de
  empresa não limpava `docs`, `total`, `certInfo`, `syncInfo`, `autoSync`;
  `StatCard` não suportava skeleton/erro. `certCheck` não alimenta o card
  `Certificado A1`; `certInfo` vem de `GET /companies/{id}/certificate`.
  Lista `Ultimos documentos` já usava skeleton. Card `Empresa do certificado`
  já usava `—`, permanece inalterado (fora de escopo); **nenhuma inconsistência
  de CNPJ desse card foi tocada**. Cálculo dos KPIs não foi alterado, salvo o
  filtro de pertencimento por `company_id`/CNPJ da Tarefa 2.
- `company_certificates` guarda `cnpj`, `fingerprint_sha256`, `pfx_enc`, `senha_enc`
  por `company_id`. `fingerprint` autentica certificado; não define CNPJ da nota.
- Hipótese confirmada parcialmente: **NFC-e `download_runner` não passa CNPJ na
  consulta** (`NFCeListagemChaves`/`NFCeDownloadXML` usam somente A1); em
  certificado compartilhado, notas de outros CNPJs podem vir e precisam ser
  descartadas. Também `DashboardPage` remapeava `companyId` para uma empresa
  cujo `cnpj` batia com `nfeService.certificateCheck(selectedCompanyId).cnpj`;
  removido. **Refutada a suposição de que NF-e recebida usa CNPJ do certificado:**
  `nfe_runner` lê `companies.cnpj`, normaliza e chama `DistribuicaoClient(empresa,
  cnpj)`. **Refutada para NF-e emitida:** `nfe_emitidas_runner` lê `companies.cnpj`
  e valida `emit/CNPJ`. **Refutada para NFS-e:** `nfse_runner` lê `companies.cnpj`
  e chama `AdnClient(empresa,cnpj)`. Nenhuma produção foi inspecionada; contaminação
  histórica requer `scripts/audit_document_ownership_dryrun.py`. `CNPJ` da
  empresa vem de `companies.cnpj`, nunca de `company_certificates` nem do XML
  interno do certificado. `document_index`, `nfe_notes`, `nfe_emitidas_notes`,
  `notes`, `nfse_notes`, Storage e exportações permanecem por `company_id`.
- `empresas.enviar_certificado` antes exigia `cnpj_cadastrado == cnpj_cert` e
  sobrescrevia `companies.cnpj`, `razao_social`, `cert_validade` com dados do
  certificado; isso bloqueava matriz/filial. Migration `0025` tinha
  `uq_company_certificates_fingerprint` único. `_checar_limite_certificados`
  conta `company_certificates` por `company_id`, não por fingerprint. Schedules
  já são por empresa; `sefaz_throttle` por `company_id` + tipo; NSU por empresa;
  `_empresas_mesmo_certificado` só reúne schedules. `sync_worker` era per empresa,
  não per certificado. `CompaniesPage.validateCertificate` preenchia CNPJ/razão
  da empresa com CNPJ/razão do A1; removido.
- **Frontend `CompaniesPage`:** certificado validado não sobrescreve CNPJ/razão
  social; só `certValidade`; preserva dados próprios da matriz/filial; mensagem
  diz certificado só autentica. Nenhuma production flag.

**Decisão:**

1. **Tarefa 1:** `StatCard` suporta `CardState=loading|loaded|error`, skeleton
   `Skeleton` (`aria-hidden`, dimensões próximas, `motion-reduce:animate-none`,
   tema claro/escuro, responsivo), `aria-busy`, `aria-live="polite"`, `hint`
   oculto em loading/error; `value` real inclui vazio legítimo (`0`, `R$ 0,00`,
   `Não cadastrado`, `Inativa`); `Não foi possível carregar` + `Tentar novamente`;
   skeleton por card; `Certificado A1`, `Documentos no sistema`, `Valor total`,
   `Busca automatica`, `Certificado A1` (título `Certificado A1`, label real);
   `Empresa do certificado` intocado. Estados independentes `totalState`,
   `valorState`, `autoSyncState`, `certificateState`, cada com `onRetry`
   `reloadVersion`. `loading` recent docs separado. `certCheck` separado.
   Carga parcial por card. Dados resetados em `selectedCompanyId`; `ativo`
   (cancelamento de efeito) + `empresa` + `ativo` guardas; resposta atrasada da
   empresa antiga não sobrescreve; cache, se houver, `company_id`. `formatCurrency`
   só renderiza em `loaded`; `value` padrão não vaza em `loading`.
   `prefers-reduced-motion`; skeleton shimmer disabled; `aria-live`.
   Nenhum `0`, `""`, `null`, `false`, `formatCurrency(0)` significa loading.
   `CardState`; testes `DashboardPage.test.tsx`.
2. **Tarefa 2 ownership:** `document_ownership.py`; `nfce_xml_pertence` exige
   `emit/CNPJ` = CNPJ da empresa e, se houver chave NFC-e, CNPJ na chave
   (`chave[6:20]`, posições 7 a 20) = CNPJ da empresa; `chave`/`key` 44 dígitos;
   `nfce_xml_pertence` também rejeita `emit` + chave incompatível. Chave NFC-e
   CNPJ mismatch é descartada, não reassignada só por outro CNPJ. NFC-e
   `download_runner` recebe `cnpj_empresa` de `companies.cnpj`, falha se CNPJ
   inválido, filtra chaves recebidas, verifica XML antes de Storage/banco,
   `document_index`, `notes`, conta `descartadas_pertencimento`, log `N documentos
   ignorados por não pertencer(em) ao CNPJ`, nunca grava documento incompatível.
   Consulta NFC-e `cnpj` query não vem do certificado.
3. **NF-e:** `nfe_emitidas_runner` exige `emit/CNPJ` = `companies.cnpj`, conta
   `ignoradas_pertencimento`, avança sem gravar; `nfe_runner` exige
   `nfe_recebida_pertence`: empresa emitente/destinatario/transportador/citada/
   retirada/entrega/autXML (`document_papeis`) ou resumo com CNPJ/emitente/
   destinatario provando empresa; `papel_info` classifica `recebida`,`emitida`,
   `transporte`,`citada`, precedência `emitida > recebida > transporte > citada`;
   `dest/CNPJ`, `emit/CNPJ`, `CNPJDest`, `CNPJDestinatario`, `CNPJEmit`,
   `CNPJEmitente`, `CNPJ`, `CNPJDest`, etc.; resumo só salva se verificável;
   documento de outro CNPJ não entra; NSU avança para não travar; `nfe_recebida`
   `document_index` `aba`. Cancelamento/eventos só para nota da empresa;
   `document_index` `cfops`, `finalidade`, `eventos`, etc. só após check.
   NF-e emitida `document_index`, Storage `company_id`. Mesma chave entre
   matriz/filial permitida só se ambas são partes legítimas com `company_id`,
   `document_type`, `document_key`, papel correto; `document_index` unique
   `(company_id,document_type,document_key)`, não cross-company. NF-e query
   `distDFeInt` CNPJ empresa; `nfe_consulta` `chNFe` consulta por chave só após
   check de retorno; `nfe_emitidas` chave pertence verificando `emit/CNPJ`.
4. **NFS-e:** `nfse_pertence` aceita `prestador_cnpj` ou `tomador_cnpj` =
   empresa (`documento` `prestador_cnpj`, `tomador_cnpj`); conforme aba quando
   informada, não assume `intermediario`; documento sem prova/outro CNPJ não é
   gravado; `ignoradas_pertencimento`; `nfse_notes`, `document_index`, Storage
   por `company_id`; `nfse_documento` `prestador`/`tomador`. `AdnClient` `cnpj`
   = `companies.cnpj`; `cnpjConsulta` = CNPJ empresa; `nfse` `chave` +
   `document_key`; `document_index` `emitente_cnpj`, `destinatario_cnpj` etc.
   **Nota sobre `document_papeis`:** `_sub_raiz(raiz,{"transp"})`, `_sub_raiz`,
   `_cnpj_de`, `_cnpj_aparece_citado`; não se aceita `PDV`, `loja/filial`.
5. **Certificado compartilhado / matriz-filial:** certificado pode ser registrado
   em mais de uma empresa se `mesma_raiz_cnpj` (primeiros 8 dígitos iguais) ou
   certificado autorizado para uso compartilhado; mesma `fingerprint_sha256`
   permitida. **Migration 0032** `drop uq_company_certificates_fingerprint`;
   `create idx_company_certificates_fingerprint` não unico; rollback recria
   unicidade só se não houver duplicados, nunca remove dados. Upload não
   sobrescreve CNPJ da empresa; `cnpj_cert` só compara raiz com `cnpj_cadastrado`;
   `certificate_vault.save` recebe `dados.cnpj` do certificado, mas query CNPJ
   continua `companies.cnpj`. `razaoSocial` da empresa não é sobrescrita.
   CNPJ do certificado inválido rejeita; CNPJ cadastrado inexistente rejeita;
   `cnpj_cert == cnpj_cadastrado` não é mais exigido; mesma raiz não avisa;
   raiz diferente avisa/rejeita. `cnpj_service.valido`. `certificate_check`
   diagnóstico NF-e usa `companies.cnpj`, não `dados.cnpj`.
6. **Cota:** `_checar_limite_certificados`; `max_certificados_empresas`; quota
   conta empresas com certificado (`company_id`) em `company_members`, não
   certificados/fingerprints únicos. **Mesmo certificado em duas empresas conta
   duas empresas.** Re-upload mesma empresa não consome nova cota. Admin
   (`role=admin`) bypass; `ja_tem` re-upload. Registra decisão.
7. **Automático / throttle:** jobs por empresa; `document_sync_schedules`,
   `document_sync_jobs`, `document_sync_state`, `nfe_sync_state`, `nfse_sync_state`,
   `sefaz_throttle_state`, `download_runs`, `nfe_download_runs`, `nfse_download_runs`,
   `nfe_emitidas_runs`, `document_index`, `notes`, `nfe_notes`, `nfse_notes`,
   `nfe_emitidas_notes`, `document_tags`, `document_tag_events` `company_id`.
   `sefaz_throttle` key `company_id + document_type`, estado por CNPJ + empresa
   + tipo; **nenhuma chave somente por `fingerprint_sha256`.** Mesmo certificado
   não compartilha `NSU`, `max_nsu`, `ultimo_nsu`, `next_allowed_at`,
   `last_attempt_at`, `last_cstat`, `consecutive_656`, `paused`, `pause_reason`,
   `fingerprint_sha256` throttle, schedule state ou job lock. `claim_job`
   `_certificados_por_empresa`, `_jobs_em_andamento`,
   `_bloqueado_por_certificado_compartilhado` serializa empresas com fingerprint
   compartilhado + mesmo `document_type`; `em_andamento`; não executa
   simultaneamente. Repetidas não burlam `check/reserve/registrar_resposta`;
   656 backoff/jitter; schedules scalonados; schedules permitidos por empresa;
   `_empresas_mesmo_certificado` não significa state sharing. Jobs de
   certificado compartilhado podem coexistir em schedules; `claim_job` ordena.
   `fingerprint` fallback `company_id` em legado de schedules não libera queries;
   ownership filter protege dados. Sem novas chamadas SEFAZ/ADN.
8. **Storage / exports / correction:** `storage_path` `company_id`; XML não é
   servido cross-company; `documentsService`, `documents.list`, `listar_documentos`,
   `listar_documentos_query`, `GET /documents`, `/documents/query`, `/documents/xml/zip`,
   `/documents/export/xlsx`, `/documents/danfe/*`, `/notas`, `danfe_service`,
   `document_index` etc `company_id`. XML não é removido. Registros
   incompatíveis não são escritos; histórico contaminado só por script.
   **`scripts/audit_document_ownership_dryrun.py`** read-only + dry-run + `--demo`;
   saída `counts_by_company_type`, `counts_by_company_type_reason`,
   `affected_storage_paths`, `affected`, `document_type`, `reason`, `company_id`,
   `document_key`, `storage_path`, `suggested_reassign_company_id`, `action`;
   verifica NFC-e `emit`, `chave`, `document_index`; NF-e `document_papeis`;
   NFS-e; XML no Storage; conta `xml_unavailable`, `xml_invalid`, `xml_empty`,
   `xml_path_missing`, `company_cnpj_missing`, `emit_cnpj_missing`,
   `emit_cnpj_mismatch`, `key_cnpj_mismatch`, `nfce_not_owned`, `no_company_role`,
   `no_prestador_tomador`, etc. Sem expor `pfx_enc`, `senha_enc`, secrets.
   **`scripts/correct_document_ownership_dryrun.py`** dry-run por padrão;
   `plan_from_report`, `operations`; `reassign` se `suggested_reassign_company_id`
   e conflito verificado; `remove` (`delete`) só remove vínculo indevido, não XML;
   `--apply` + `--backup-confirmed`; backup JSON + XML local original;
   reatribuir `company_id`, `storage_path` copiando XML; `document_index` triggers;
   `document_tags`, `document_tag_events`, `applied_by`, `applied_at` auditados;
   backup `originals`, `applied_changes`, `original_row`, `original_storage_path`,
   `xml_original_preserved`; `rollback`; `rollback_from_backup`; `audit`;
   backup externo exigido; **não executado em produção**.

**Alternativas:** filtrar só no Dashboard/frontend (não protege outras empresas);
usar CNPJ do certificado (mata matriz/filial); manter `fingerprint` único (bloqueia
certificado compartilhado); throttle por certificado (não permite empresa+CNPJ);
reassign sem backup (não reversível); apagar rejeitados/pendentes (não relevante).

**Motivo:** Certificado autentica; CNPJ da empresa define pertencimento; proteger
empresa e documentos, matriz/filial, histórico, auditoria, exports, quota e
SEFAZ contra duplicidade/656; não exibir `0`/estado real antes de resposta;
não perder valores de outra empresa; não corrigir card CNPJ certificado.

**Impacto:** `DashboardPage`, `StatCard`, `CardState`, testes; `download_runner`,
`nfe_runner`, `nfe_emitidas_runner`, `nfse_runner`, `document_ownership`,
`empresas`, `nfe`, `certificate`, `CompaniesPage`, `sync_worker`, `certificate_vault`;
migration **0032** aditiva reversível; scripts `audit_document_ownership_dryrun.py`,
`correct_document_ownership_dryrun.py`; docs `FUNCIONALIDADES_SISTEMA.txt`
2,3,7,8,14,15 + 20; tests sintéticos matrix/filial mesma raiz, mesmo certificado,
CNPJ matriz `12345678000190`, filial `12345678000271`, outro CNPJ, discards,
NSU/throttle/jobs; nenhum secret.

**Dry-run sintético executado localmente:** `audit_document_ownership_dryrun.py
--demo`, `correct_document_ownership_dryrun.py --demo`, ambos `dry_run=true`,
`writes=false`; contagens por empresa+tipo; exemplo `empresa-a`/`nfce` `1`
`invalid=1` reason `emit_cnpj_mismatch`; `suggested_reassign_company_id`
`empresa-b`; `affected_storage_paths`; `a/x.xml`. **Dry-run em produção não
executado; correção em produção não executada.** Para produção pendente:
rodar auditoria read-only, revisar contagens por empresa+tipo, backup DB+Storage,
aplicar migration 0032, re-rodar; `correct...` dry-run, revisar `operations`,
backup, `--apply --backup-confirmed`, `rollback`, re-auditar; validar notas
reais matriz/filial.

**Como reverter:** reverter código; rollback migration 0032 se não houver
fingerprint repetido; restaurar certificado não é automático; correção só por
backup; não apagar XML original; `rollback_from_backup`. Não executar reverso
sem tratar duplicados ou situações novas.

---


## Achados do Diagnóstico (Etapa 0)

1. `/documents/query` (api/app/routers/documents.py:715) aceita `q_field`
   (`conteudo` padrão, `chave`, `numero`, `nome_cnpj`), filtros por `valor`
   (`valor_min`/`valor_max`), `sort` (`issue_desc`/`issue_asc`, agora também
   `valor_desc`/`valor_asc`) e `date_field`.
2. `valor` existe nas tabelas `nfe_notes`, `nfe_emitidas_notes`, `nfse_notes`,
   `notes`; `valor_total` não é coluna dedicada — valor consolidado a partir de `valor`.
3. Runners: `nfe_runner` (download recebida via SEFAZ, `nfe_notes`), `nfe_emitidas_runner`
   (`nfe_emitidas_notes`), `nfe_distribuicao` (resNFe/docZip), `danfe_service` (`TIPOS_COM_XML`).
4. Frontend: `DocumentExplorer.tsx` mantém visibilidade de colunas em `localStorage`
   (`colStorageKey` v3 por usuário+tipo+aba), sort em URL (`sort`), columns memo e
   popover de colunas com busca/seções/restauração.
5. Design-system `Table` com `columns`, `data`, `rowKey`, `isLoading`, `empty`;
   agora aceita `size` (largura) e handlers opcionais de drag & drop por coluna.

---

### Decisões resolvidas
- Persistência por aba: `myxml-cols-v3-<userId>-<tipos>-<aba>` (D007).
- Ordenação por Valor: `valor_desc`/`valor_asc` no allowlist (D004).
- Bibliotecas: sem TanStack/dnd-kit; alternativa leve acessível (D006).
- Backfill: script dry-run com `--apply` explícito, sem execução automática (D008).
