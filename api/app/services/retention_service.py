from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any

from app.config import settings
from app.services.supabase_client import get_supabase_admin

log = logging.getLogger("myxml.retention")

# Retenção de ARQUIVOS (XML). Metadados permanecem no banco.
RETENCAO_ARQUIVOS_DIAS = int(os.getenv("RETENCAO_ARQUIVOS_DIAS", os.getenv("FECHAMENTO_RETENCAO_DIAS", "100")))
LOTE = int(os.getenv("RETENCAO_LOTE", "200"))

# Retenção do histórico de ações (auditoria) - 12 meses
RETENCAO_HISTORICO_DIAS = int(os.getenv("RETENCAO_HISTORICO_DIAS", "365"))

# (tabela, coluna_data)
# Regra de produto: contar a partir do primeiro abaixamento/registro no sistema.
FONTES: list[tuple[str, str]] = [
    ("notes", "created_at"),
    ("nfe_notes", "created_at"),
    ("nfe_emitidas_notes", "created_at"),
    ("nfse_notes", "created_at"),
]


def _corte() -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=RETENCAO_ARQUIVOS_DIAS)


def _limpar_action_history(client, *, apply: bool) -> dict[str, Any]:
    corte = datetime.now(timezone.utc) - timedelta(days=RETENCAO_HISTORICO_DIAS)
    try:
        q = client.from_("action_history").select("id", count="exact").lt("created_at", corte.isoformat()).limit(1)
        res = q.execute()
        candidatos = int(res.count or 0)
    except Exception:
        log.exception("retencao_historico: falha ao contar")
        return {"candidatos": 0, "removidos": 0, "erro": "count"}
    removidos = 0
    if apply and candidatos > 0:
        try:
            # apaga em lotes por faixa de data (simples e seguro)
            client.from_("action_history").delete().lt("created_at", corte.isoformat()).execute()
            removidos = candidatos
        except Exception:
            log.exception("retencao_historico: falha ao apagar")
            return {"candidatos": candidatos, "removidos": 0, "erro": "delete"}
    return {"candidatos": candidatos, "removidos": removidos, "corte_utc": corte.isoformat(), "retencao_dias": RETENCAO_HISTORICO_DIAS}


def _remover_storage(client, bucket: str, path: str, *, apply: bool) -> bool:
    if not apply:
        return True
    try:
        client.storage.from_(bucket).remove([path])
        return True
    except Exception:
        log.exception("retencao: falha ao remover storage path=%s", path)
        return False


def _limpar_linha(client, tabela: str, row: dict[str, Any], *, bucket: str, apply: bool) -> dict[str, Any]:
    path = str(row.get("storage_path") or "").strip()
    if not path:
        return {"id": row.get("id"), "path": None, "status": "skip"}
    ok = _remover_storage(client, bucket, path, apply=apply)
    if not ok:
        return {"id": row.get("id"), "path": path, "status": "erro_storage"}
    if apply:
        client.from_(tabela).update({"storage_path": None}).eq("id", row.get("id")).execute()
    return {"id": row.get("id"), "path": path, "status": "removido" if apply else "candidato"}


def executar_limpeza(*, apply: bool = False, limite: int | None = None) -> dict[str, Any]:
    """Remove XMLs antigos do Storage e limpa storage_path (metadados preservados).

    - apply=False (default): dry-run, não apaga nada.
    - apply=True: apaga XML do Storage e seta storage_path=NULL.
    Nunca apaga linhas/metadados das tabelas.
    """
    client = get_supabase_admin()
    bucket = settings.storage_bucket
    corte = _corte()
    resumo: dict[str, Any] = {
        "apply": apply,
        "retencao_dias": RETENCAO_ARQUIVOS_DIAS,
        "corte_utc": corte.isoformat(),
        "bucket": bucket,
        "tabelas": {},
        "total_candidatos": 0,
        "total_removidos": 0,
        "total_erros": 0,
    }

    restante = limite
    for tabela, coluna_data in FONTES:
        candidatos = 0
        removidos = 0
        erros = 0
        amostras: list[dict[str, Any]] = []
        offset = 0
        while True:
            tam = LOTE
            if restante is not None:
                if restante <= 0:
                    break
                tam = min(tam, restante)
            q = (
                client.from_(tabela)
                .select(f"id,{coluna_data},storage_path")
                .lt(coluna_data, corte.isoformat())
                .order(coluna_data, desc=False)
                .range(offset, offset + tam - 1)
            )
            q = q.not_.is_("storage_path", "null")
            rows = q.execute().data or []
            if not rows:
                break
            for row in rows:
                r = _limpar_linha(client, tabela, row, bucket=bucket, apply=apply)
                if r["status"] in {"removido", "candidato"}:
                    candidatos += 1
                    if r["status"] == "removido":
                        removidos += 1
                elif r["status"] == "erro_storage":
                    erros += 1
                if len(amostras) < 10:
                    amostras.append(r)
            if restante is not None:
                restante -= len(rows)
            if len(rows) < tam:
                break
            offset += len(rows)

        resumo["tabelas"][tabela] = {
            "candidatos": candidatos,
            "removidos": removidos,
            "erros": erros,
            "amostras": amostras,
        }
        resumo["total_candidatos"] += candidatos
        resumo["total_removidos"] += removidos
        resumo["total_erros"] += erros

    resumo["action_history"] = _limpar_action_history(client, apply=apply)

    log.info(
        "retencao_xml apply=%s candidatos=%s removidos=%s erros=%s corte=%s historico=%s",
        apply,
        resumo["total_candidatos"],
        resumo["total_removidos"],
        resumo["total_erros"],
        resumo["corte_utc"],
        resumo.get("action_history"),
    )
    # histórico (automação do sistema)
    try:
        if apply and (resumo["total_removidos"] > 0 or resumo["total_erros"] > 0):
            from app.services import action_history_service
            action_history_service.record_action(
                client,
                actor={"role": "sistema", "full_name": "Sistema"},
                action_code="RETENCAO_XML_EXECUTADA",
                action_label=f"Executou a retenção de XMLs: {resumo['total_removidos']} removido(s), {resumo['total_erros']} erro(s)",
                module="sistema",
                result="sucesso" if resumo["total_erros"] == 0 else "alerta",
                origin="automatica",
                details={"resumo": {
                    "retencao_dias": resumo["retencao_dias"],
                    "corte_utc": resumo["corte_utc"],
                    "total_candidatos": resumo["total_candidatos"],
                    "total_removidos": resumo["total_removidos"],
                    "total_erros": resumo["total_erros"],
                }},
            )
    except Exception:
        pass
    return resumo


def avisos_expurgo(*, janelas=(80, 90, 95)) -> dict[str, Any]:
    """Registra avisos antes do expurgo de XML (100 dias)."""
    client = get_supabase_admin()
    now = datetime.now(timezone.utc)
    criados = 0
    detalhes = []
    for dias in janelas:
        inicio = now - timedelta(days=dias + 1)
        fim = now - timedelta(days=dias)
        for tabela, coluna_data in FONTES:
            try:
                res = (
                    client.from_(tabela)
                    .select('id', count='exact')
                    .gte(coluna_data, inicio.isoformat())
                    .lt(coluna_data, fim.isoformat())
                    .not_.is_('storage_path', 'null')
                    .limit(1)
                    .execute()
                )
                qtd = int(res.count or 0)
            except Exception:
                qtd = 0
            if qtd <= 0:
                continue
            code = 'RETENCAO_XML_AVISO'
            label = f'XMLs perto do expurgo ({dias} dias): {qtd} em {tabela}'
            try:
                today = now.date().isoformat()
                existing = (
                    client.from_('action_history')
                    .select('id')
                    .eq('action_code', code)
                    .gte('created_at', today + 'T00:00:00+00:00')
                    .like('action_label', f'%{dias} dias%{tabela}%')
                    .limit(1)
                    .execute()
                    .data or []
                )
                if existing:
                    continue
                from app.services import action_history_service
                action_history_service.record_action(
                    client,
                    actor={'role': 'sistema', 'full_name': 'Sistema'},
                    action_code=code,
                    action_label=label,
                    module='retencao',
                    result='alerta',
                    origin='automatica',
                    details={'resumo': {'dias': dias, 'tabela': tabela, 'quantidade': qtd, 'retencao_dias': RETENCAO_ARQUIVOS_DIAS}},
                )
                criados += 1
                detalhes.append({'dias': dias, 'tabela': tabela, 'quantidade': qtd})
            except Exception:
                pass
    return {'alerts_created': criados, 'details': detalhes, 'retencao_dias': RETENCAO_ARQUIVOS_DIAS}
