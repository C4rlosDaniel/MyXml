# SPED Fiscal (EFD ICMS/IPI)

Módulo isolado para capturar/normalizar XMLs, auditar e gerar o arquivo EFD
ICMS/IPI. A primeira versão **não transmite automaticamente**: o arquivo é um
rascunho para validação e envio manual no PVA oficial.

## Situação desta versão

- Feature flag `SPED_ENABLED=false` por padrão.
- Captura SEFAZ dedicada: `SPED_CAPTURE_ENABLED=false`; use as abas NFC-e/NF-e
  existentes e depois normalize os XMLs no SPED.
- Blocos gerados: **0, C, E e 9**.
- Blocos D, H, K e 1 permanecem para uma próxima etapa.
- Nenhum XML original é alterado. O arquivo gerado é versionado.
- Geração bloqueada por achados bloqueantes e por alertas ainda não
  confirmados pelo responsável.

## Fluxo operacional

1. Capturar os XMLs nas abas existentes (NFC-e, NF-e recebida, NF-e emitida).
2. Em **SPED Fiscal → Captura**, clicar em **Normalizar agora**.
3. Em **Auditoria**, executar a auditoria e confirmar/ignorar os alertas.
4. Em **Geração**, gerar o arquivo do período.
5. Baixar o arquivo e validar/transmitir no PVA oficial.
6. Em **Transmissão**, registrar o status, recibo e mensagem do PVA.

A normalização é idempotente por `company_id + chave`: reexecutar atualiza o
registro normalizado, mas não altera o XML no Storage.

## Estrutura

- `api/app/sped/parser.py`: leitura de NF-e/NFC-e e eventos.
- `api/app/sped/audit.py`: regras de auditoria.
- `api/app/sped/generator.py`: geração modular dos blocos 0/C/E/9.
- `api/app/sped/service.py`: normalização, auditoria, geração e versionamento.
- `api/app/sped/router.py`: API `/sped`.
- `api/app/sped/scheduler.py`: ponto de entrada para cron externo.
- `web/src/features/sped/SpedPage.tsx`: UI com as abas Painel, Captura,
  Auditoria, Geração, Transmissão e Configurações.
- `supabase/migrations/0017_sped_fiscal.sql`: schema e RLS.
- `supabase/rollbacks/0017_sped_fiscal_down.sql`: rollback.

## Tabelas

- `sped_profiles`: parâmetros por empresa (UF, IE, município, perfil, regime).
- `sped_periods`: período de apuração e status.
- `sped_documents`: documento normalizado + payload do XML.
- `sped_document_items`: itens do documento.
- `sped_events`: eventos (ex.: cancelamento `110111`).
- `sped_normalization_runs`: execuções de normalização.
- `sped_audit_runs` e `sped_findings`: auditoria e achados.
- `sped_generation_runs`: execuções de geração.
- `sped_files`: versões do arquivo, hash, conteúdo e status.
- `sped_transmissions`: histórico de validação/transmissão manual.

## API

- `GET /sped/config`
- `GET /sped/status?company_id=&period=AAAA-MM`
- `GET/PUT /sped/profile`
- `GET /sped/documents` e `GET /sped/documents/{id}`
- `POST /sped/normalize`
- `POST /sped/audit` e `GET /sped/audit`
- `POST /sped/findings/{id}/resolve`
- `POST /sped/generate`
- `GET /sped/runs/{tipo}/{id}`
- `GET /sped/files` e `GET /sped/files/{id}/download`
- `POST /sped/files/{id}/status`
- `POST /sped/capture` (reservado; retorna 501 enquanto a captura SEFAZ não
  estiver explicitamente liberada)

## Regras de geração implementadas

- `0000`: leiaute `020`, `IND_PERFIL` e `IND_ATIV` conforme perfil configurado.
- `0150`: participantes de NF-e (modelo 55), sem duplicidade por CNPJ/CPF.
- `0190`/`0200`: unidades e itens dos documentos não cancelados.
- `C100`: NF-e/NFC-e; NFC-e não é escriturada como entrada.
- `C100` de NFC-e não informa `COD_PART`, `VL_BC_ICMS_ST`, `VL_ICMS_ST`,
  `VL_IPI`, `VL_PIS`, `VL_COFINS`, `VL_PIS_ST` e `VL_COFINS_ST`.
- `C100` cancelado: `COD_SIT=02`, somente campos de identificação; sem filhos.
- `C170`: exigido para NF-e recebida no perfil A/B.
- `C190`: grupos por CST/CFOP/alíquota para documentos não cancelados no
  perfil A/B.
- `E100`/`E110`: apuração simplificada; no perfil C o E110 é zerado.
- `9900`/`9990`/`9999`: contagens calculadas a partir das linhas geradas.

> Perfil C é tratado como perfil simplificado (somente C100, sem C170/C190).
> O tratamento do E110 e a escolha do perfil devem ser validados pelo contador.

## Auditoria

A auditoria produz achados `bloqueante`, `alerta` e `informativo`, com
documento/item e sugestão. Entre as regras implementadas:

- NCM ausente/inválido.
- CFOP incompatível com a operação/modelo.
- CST/CSOSN ausente ou CSOSN não usual no Simples.
- Alíquota de ICMS divergente da base/valor.
- Valor do item divergente de quantidade × unitário.
- Conversão de unidade (`uCom`/`uTrib`).
- Documento sem itens ou com chave inválida/duplicada.
- Cancelamento identificado por evento e cancelamento sem evento local.
- Totais do XML divergentes.
- Participante incompleto.
- Inventário ausente (bloco H não gerado nesta versão).
- Lacuna na sequência de NFC-e por série.

Achados bloqueantes não podem ser confirmados/ignorados: é necessário corrigir
a origem e auditar novamente. Alertas exigem confirmação humana para liberar a
geração.

## Validação e transmissão: opções avaliadas

| Opção | Vantagens | Limitações | Custo |
| --- | --- | --- | --- |
| **Arquivo + PVA oficial** (escolhida para v1) | Validador oficial, sem integração adicional, menor risco de rejeição por regra local | Processo manual, sem retorno automático, depende de revisão manual | Sem custo de licença; custo operacional |
| Validador próprio | Feedback imediato dentro do MyXml | Alto custo de manutenção, precisa acompanhar leiaute/regras estaduais, risco de falso positivo/negativo | Desenvolvimento e manutenção contínuos |
| API de terceiro / transmissão automática | Pode automatizar validação e envio | Dependência de fornecedor, custo recorrente, exige contrato/credenciamento e tratamento de indisponibilidade | Conforme cotação do fornecedor |

**Recomendação:** manter o PVA oficial como caminho obrigatório na v1. O
MyXml gera o arquivo, versiona, guarda hash e registra o recibo/status manual.
Uma API de terceiro só deve ser avaliada depois de o contador validar o
rascunho e de haver orçamento/contrato definidos.

## Segurança e LGPD

- O certificado A1 e a senha continuam no cofre criptografado existente.
- Nenhum endpoint do SPED devolve senha ou conteúdo do `.pfx`.
- Logs não incluem certificado/senha.
- O acesso é isolado por empresa via `company_members`; escritas usam a
  service role apenas no servidor.
- O XML original permanece imutável no Storage; o SPED guarda hash e payload
  normalizado.

## Testes

```powershell
cd api
.\.venv\Scripts\python.exe -m pytest -q
```

```powershell
cd web
npm run typecheck
npm run build
```

## Fontes oficiais

- Guia Prático EFD-ICMS/IPI 3.2.3 (atualização 06/05/2026), Portal SPED:
  <https://www.sped.fazenda.gov.br/>
- Ato COTEPE/ICMS 79/2025 (leiaute 020, vigente em 2026).
- PVA EFD-ICMS/IPI 6.2.0 (atualização 04/11/2026).
- Manual de Orientação do Contribuinte e legislação estadual aplicável.

As regras fiscais devem ser validadas pelo contador responsável. O módulo não
substitui a análise profissional nem o PVA oficial.
