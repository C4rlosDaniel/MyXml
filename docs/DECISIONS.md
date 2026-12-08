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
