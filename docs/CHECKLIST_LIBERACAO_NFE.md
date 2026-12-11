# Checklist de Liberação NF-e (Bloco 8)

## Escopo
- Somente NF-e (recebidas/emitidas/eventos). CT-e/MDF-e/NFS-e fora.

## Pré-liberação (homologação)
- [ ] Certificado A1 de teste/homologação válido e cadastrado.
- [ ] `NFE_ENV=homologacao` e `NFE_ENABLED=true` no ambiente de teste.
- [ ] Rodar suíte automatizada: `cd api && python -m pytest -q` (registrar total/falhas).
- [ ] Teste simulado 137 (sem docs) — NSU não avança indevidamente.
- [ ] Teste simulado 138 (com docs) — processa lote e persiste.
- [ ] Teste simulado 656 (consumo indevido) — job bloqueado, retoma após janela.
- [ ] Erro de rede no meio do lote — NSU não avança além do processado; sem perda.
- [ ] Duplicidade por chave — upsert/idempotência (sem erro, sem duplicar).
- [ ] XML inválido/quarentena — vai para `nfe_xml_quarentena`, lote continua.
- [ ] Manifestação 210210 (ciência) em homologação — registra evento e agenda reconsulta.
- [ ] Manifestação 210200/220/240 apenas manual (UI/endpoint) — sem automação.
- [ ] Upload XML manual — validação + quarentena quando inválido.
- [ ] Retenção: aviso 80/90/95 dias e expurgo 100 dias (dry-run/ambiente de teste).

## Evidências mínimas
- Logs de job (`nfe_download_runs`) com status, motivo, NSU.
- Registros em `nfe_notes`/`nfe_emitidas_notes`/`nfe_eventos`/`nfe_pendencias`.
- `action_history` com alertas (certificado, retenção, 656, pendências).
- Print/resultado de `GET /sync/status?company_id=...`.

## Deploy gradual (somente com autorização)
1. Backup DB (antes de migrations).
2. Aplicar migrations em ordem.
3. Deploy API.
4. Piloto: 1 CNPJ (MF REPRES) em modo controlado.
5. Monitorar 24-48h: 656, pendências, fila, certificados, retenção.
6. Expandir por lotes de CNPJs.

## Rollback
- **Código/API:** redeploy da versão anterior no Render (rollback de deploy). Desabilitar `NFE_ENABLED`/`AUTO_SYNC_ENABLED` se necessário.
- **Migrations:** reversíveis quando possível; 0041 (unique/PK) só reverter com janela de manutenção e após backup. Não remover dados de negócio.
- **Dados:** restaurar backup somente em incidente grave; preferir correção forward.
- **Operação:** pausar worker (`AUTO_SYNC_ENABLED=false`), cancelar jobs em execução, manter XMLs já baixados.

## Responsável
- Execução técnica: dev
- Autorização de produção/SEFAZ real: usuário/dono do produto
