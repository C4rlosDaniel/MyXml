# Etiquetas profissionais — MyXml (Fiscal > NFC-e e demais tipos)

> Status: **aplicado em produção** (08/12/2026). Migration `0029_tags_pro.sql`
> aplicada e verificada (colunas, `tag_jobs`, RPC `apply_document_tags`, trigger de
> contador e de `updated_at`); API e front publicados. A ausência da migration era
> a causa de não criar/excluir etiquetas.

## 1. Plano de implementação (etapas)

| Etapa | Entrega | Arquivos |
|---|---|---|
| 1. Backend/dados | `tags.status/usage_count/updated_at`, `document_tags.applied_by/applied_at`, RPC atômica `apply_document_tags`, fila `tag_jobs`, trigger de contador e rollback | `supabase/migrations/0029_tags_pro.sql`, `supabase/rollbacks/0029_tags_pro_down.sql` |
| 2. API | `GET /tags?search=&status=`, `PATCH /tags/:id` com status, `DELETE` com contagem, `POST /documents/tags/apply` (200 ou 202+jobId), `GET /jobs/:id`, filtros `tagIds`/`tagMode=and\|or`/`untagged` em `/documents` e `/documents/query` | `api/app/routers/{tags,documents,jobs}.py`, `api/app/services/{tag_service,document_refs}.py`, `api/app/workers/tag_job_worker.py`, `api/app/main.py` |
| 3. UI/estado | React Query (cache/invalidação/rollback), store de seleção pendente separada do estado persistido, `TagDropdown` tri-state, `TagCheckboxItem`, `TagChip`, `TagFormModal`, `TagManager`, toast com Desfazer/Tentar novamente, skeleton e estados vazios | `web/src/features/tags/*`, `web/src/design-system/Toast.tsx`, `web/src/features/documentos/DocumentExplorer.tsx`, `web/src/main.tsx` |
| 4. Filtros | "Etiquetadas com" com E/OU, "Sem etiqueta", chips ativos, URL (`tag_ids`, `tag_mode`, `untagged`), seleção explícita por linha (sem "selecionar todas") | `web/src/features/tags/TagFilter.tsx`, `web/src/services/documents.service.ts` |
| 5. Testes | 146 testes API, 36 testes front, specs E2E | `api/tests/test_tags_pro.py`, `web/src/features/tags/*.test.tsx`, `web/e2e/tags.spec.ts` |

### Como validar localmente

```powershell
cd api; .\.venv\Scripts\python.exe -m pytest tests -q      # 146 passed
cd web; npm run typecheck; npm test                         # 31 passed
cd web; npx tsc --noEmit                                    # E2E (opcional)
# E2E (precisa de front + API configurados):
cd web; $env:E2E_BASE_URL='http://localhost:5173'; npx playwright test
```

## 2. Contrato da API

### `GET /tags?company_id=&search=&status=`
Retorna `items[]` com `id, name, name_normalized, color, status, usage_count,
created_by, created_at, updated_at`. `status` aceita `ativa`, `inativa` ou
`""`/`todas`. Busca é case-insensitive.

### `POST /tags`, `PATCH /tags/:id`, `DELETE /tags/:id`
Criação/edição/inativação/exclusão restritas a `role=admin` (contador só aplica).
Nome obrigatório, até 30 caracteres, único por empresa ignorando maiúsculas.
`PATCH` aceita `status` (`ativa|inativa`). `DELETE` devolve `affected` (nº de
vínculos removidos) para a confirmação na UI.

### `POST /documents/tags/apply`
```json
{
  "company_id": "uuid",
  "tagIdsToAdd": ["uuid"],
  "tagIdsToRemove": [],
  "documentIds": [{"document_type": "nfce", "document_key": "44 dígitos"}],
  "filter": {"types": ["nfce"], "q": "…", "tagIds": [], "untagged": false},
  "excludeIds": [],
  "total": 350
}
```
- Idempotente: `upsert`/`delete` + RPC `apply_document_tags` em uma transação;
  auditoria (`document_tag_events`) só para mudanças efetivas.
- `200` com `{added, removed, affected, async:false}` até 100 documentos.
- `202` com `{jobId, total, async:true}` quando vem por `filter` ou passa de
  100 documentos — o filtro é resolvido no backend; o front não envia 350 ids.
- Desfazer = nova chamada com `tagIdsToAdd`/`tagIdsToRemove` invertidos.

### `GET /jobs/:id`
`{id, status, total, processed, affected, progress, error, created_at, ...}`.

### `GET /documents?tag_ids=&tag_mode=and|or&untagged=true`
`tag_mode` aceita também `any|all` (legado). `untagged=true` filtra notas sem
nenhuma etiqueta. As notas já retornam `tags[] {id,name,color}`.

## 3. Decisões tomadas

1. **Stack (confirmada com o produto):** React Query adicionado; UI com Radix +
   design-system local (padrão shadcn, sem nova lib); acesso a dados segue
   supabase-py + migrations SQL em Postgres/Supabase (sem ORM), mantendo RLS.
2. **Identidade do documento:** mantida a chave natural
   `(company_id, document_type, document_key)` já usada em `0018`, em vez de
   introduzir um `document_id` numérico. É estável entre NF-e/NFC-e/NFS-e e
   evita migrar 705 vínculos existentes. `document_type` usa os valores atuais
   (`nfce`, `nfe_recebida`, `nfe_emitida`, `nfse`), não `NFE|NFCE|NFSE`.
3. **Seleção de etiqueta:** modelo de checkbox por etiqueta substituiu
   "Aplicar etiqueta"/"Remover etiqueta". Marcar = aplicar; desmarcar = remover.
   Os itens soltos foram removidos para evitar ambiguidade de estado.
4. **Aplicação pendente:** `pending` separado do estado persistido; `Aplicar` só
   ativa com diff e o painel permanece aberto durante a operação.
5. **Lote:** apenas `documentIds` da seleção explícita por linha (checkbox). O
   banner "Selecionadas desta página / Selecionar todas" e o checkbox de
   selecionar todas foram removidos de todas as consultas, respeitando o limite
   de processamento por vez. A API mantém `filter + excludeIds` por
   compatibilidade, mas a UI não envia mais esse modo. Worker roda no mesmo loop
   do worker de sync (1 min), processa em chunks de 100 e expõe progresso via
   `/jobs/:id`.
6. **Permissões:** gerenciar = admin; aplicar/remover = admin e contador.
   A API valida o papel por `user.role`; a UI esconde ações de gestão de contadores.
7. **Contraste:** cor do texto do chip calculada por luminância WCAG (limiar
   0,179), resultando em AA mesmo em vermelho (#ef4444 → texto escuro).
8. **Migration 0029:** aplicada em produção e validada com create/list/delete de
   etiqueta e RPC `apply_document_tags` (teste com rollback).

## 4. Pontos que dependem de confirmação do produto

1. **Inativar vs excluir:** a UI prefere inativar e só exclui após confirmação
   com contagem. Confirmar se exclusão deve exigir permissão superior
   (ex.: apenas admin com senha) ou ser totalmente bloqueada.
2. **Nome único:** hoje é case-insensitive por empresa, **não** remove acentos.
   Confirmar se "Cafe"/"Café" devem colidir (normalização Unicode/NFKD).
3. **Etiquetas inativas em notas:** chips de etiquetas inativas continuam
   aparecendo em notas já vinculadas (histórico). Confirmar se devem ser
   ocultos ou exibidos com visual "inativa".
4. **Desfazer em lote grande:** o Desfazer gera novo job (não é atômico com o
   original). Confirmar se é aceitável ou se o produto quer um token de undo
   com janela de 8s no servidor.
5. **Histórico de Ações:** a auditoria está em `document_tag_events`. Confirmar
   se deve aparecer na tela `/historico` com nome amigável do emitente e filtro
   por etiqueta — hoje não há integração com essa tela.
6. **SSE:** foi escolhido polling (1,2s) em vez de SSE por ser suficiente para
   350 notas e mais simples no Render free. Confirmar se SSE é requisito fixo.
7. **Coluna "Etiquetas" reordenável:** já existe em "Colunas"; ordem das colunas
   ainda é fixa. Confirmar se é preciso drag-and-drop de colunas.
8. **Mobile:** o painel usa bottom sheet via CSS em `max-md`. Confirmar se é
   necessário um drawer Radix dedicado com foco preso.

## 5. Mudanças de arquivo (resumo)

- Novos: `api/app/routers/jobs.py`, `api/app/services/tag_service.py`,
  `api/app/services/document_refs.py`, `api/app/workers/tag_job_worker.py`,
  `supabase/migrations/0029_tags_pro.sql`, rollback correspondente,
  `web/src/features/tags/*`, `web/e2e/tags.spec.ts`, `web/playwright.config.ts`,
  `api/tests/test_tags_pro.py`.
- Alterados: `api/app/routers/{tags,documents}.py`, `api/app/main.py`,
  `web/src/features/documentos/{DocumentExplorer.tsx,DocumentExplorer.test.tsx,documentConfig.ts}`,
  `web/src/services/{tags.service.ts,documents.service.ts}`, `web/src/main.tsx`,
  `web/src/design-system/Toast.tsx`, `web/package.json`.
