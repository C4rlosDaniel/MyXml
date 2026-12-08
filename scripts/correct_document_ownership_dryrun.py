#!/usr/bin/env python3
"""Correção reversível de documentos mal atribuídos. Dry-run por padrão.

Lê relatório de audit_document_ownership_dryrun.py (ou roda auditoria real).
Sem `--apply`, não escreve nada. Com `--apply`, exige `--backup-confirmed`.
Backup local JSON + backup de Storage copiado, nunca apaga XML original.
Reatribui `company_id`, copiando XML para prefixo da empresa correta quando há
`suggested_reassign_company_id`; caso contrário remove apenas o vínculo indevido
na origem após backup. `document_index` é mantido por triggers das tabelas.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = ROOT / "api"
if str(API) not in sys.path:
    sys.path.insert(0, str(API))

TABELA = {
    "nfce": "notes",
    "nfe_recebida": "nfe_notes",
    "nfe_emitida": "nfe_emitidas_notes",
    "nfse": "nfse_notes",
}


def plan_from_report(report: dict) -> list[dict]:
    operacoes: list[dict] = []
    for item in report.get("affected") or []:
        tipo = str(item.get("document_type") or "")
        tabela = TABELA.get(tipo)
        if not tabela:
            continue
        origem = str(item.get("company_id") or "")
        chave = str(item.get("document_key") or item.get("document_key") or item.get("chave") or "")
        if not chave:
            # `document_key` é preferível; `affected` da auditoria não imprime segredo,
            # mas chave de documento pode ser recuperada da tabela em execução real.
            chave = str(item.get("document_key") or "")
        destino = str(item.get("suggested_reassign_company_id") or "")
        operacoes.append({
            "table": tabela,
            "document_type": tipo,
            "company_id": origem,
            "document_key": chave,
            "key_column": "chave",
            "storage_path": str(item.get("storage_path") or ""),
            "reason": str(item.get("reason") or ""),
            "action": "reassign" if destino else "remove",
            "reassign_company_id": destino,
            "storage_backup_path": "",
            "reversible_backup_json": "",
        })
    return operacoes


def _carregar_report(caminho: str | None, demo: bool) -> dict:
    if caminho:
        return json.loads(Path(caminho).read_text(encoding="utf-8"))
    if demo:
        sys.path.insert(0, str(ROOT / "scripts"))
        from audit_document_ownership_dryrun import _demo  # type: ignore

        return _demo()
    sys.path.insert(0, str(ROOT / "scripts"))
    from audit_document_ownership_dryrun import _real  # type: ignore

    return _real()


def _nome_backup() -> str:
    from datetime import datetime, timezone

    return "document_ownership_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + ".json"


def apply_operations(operations: list[dict], client, backup_dir: Path, storage_bucket: str) -> Path:
    """Aplica somente operações explícitas; backup JSON + XML original; nunca apaga XML."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    xml_backup = backup_dir / "xml_originals"
    xml_backup.mkdir(parents=True, exist_ok=True)
    originals: list[dict] = []
    applied_changes: list[dict] = []
    skipped: list[dict] = []
    bucket = client.storage.from_(storage_bucket)

    for op in operations:
        tabela = op["table"]
        origem = op["company_id"]
        chave = op["document_key"]
        if not origem or not chave:
            skipped.append({**op, "motivo": "ref_incompleta"})
            continue
        query = client.from_(tabela).select("*").eq("company_id", origem).eq("chave", chave).maybe_single()
        original = query.execute().data
        if isinstance(original, list):
            original = original[0] if original else None
        if not original:
            skipped.append({**op, "motivo": "nao_encontrado"})
            continue

        # Backup da linha original + XML original antes de qualquer escrita.
        original_row = dict(original)
        originals.append({"table": tabela, "row": original_row, "operation": op})
        caminho_original = str(original.get("storage_path") or op.get("storage_path") or "")
        xml_original_path = ""
        if caminho_original:
            try:
                conteudo = bucket.download(caminho_original)
                if isinstance(conteudo, str):
                    conteudo = conteudo.encode("utf-8")
                nome = caminho_original.replace("/", "_").replace("\\", "_")
                destino_local = xml_backup / nome
                destino_local.write_bytes(bytes(conteudo))
                xml_original_path = str(destino_local)
            except Exception:
                skipped_xml_backup = {"operation": op, "motivo": "xml_backup_failed"}
                skipped.append(skipped_xml_backup)
                raise RuntimeError("Backup de XML falhou; nada será alterado para este item.") from None

        if op.get("action") == "reassign" and op.get("reassign_company_id"):
            destino_empresa = str(op["reassign_company_id"])
            existente = (
                client.from_(tabela)
                .select("id")
                .eq("company_id", destino_empresa)
                .eq("chave", chave)
                .maybe_single()
                .execute()
                .data
            )
            if existente:
                skipped.append({**op, "motivo": "destino_ja_tem_chave"})
                continue

            novo_storage_path = caminho_original
            if caminho_original:
                partes = caminho_original.split("/", 1)
                resto = partes[1] if len(partes) == 2 else caminho_original
                novo_storage_path = f"{destino_empresa}/{resto}"
                try:
                    conteudo = bucket.download(caminho_original)
                    if isinstance(conteudo, str):
                        conteudo = conteudo.encode("utf-8")
                    bucket.upload(novo_storage_path, bytes(conteudo), {"upsert": "true", "content-type": "application/xml"})
                except Exception:
                    raise RuntimeError("Cópia de XML para Storage da empresa correta falhou.") from None

            payload = {"company_id": destino_empresa}
            if novo_storage_path and novo_storage_path != caminho_original:
                payload["storage_path"] = novo_storage_path
            client.from_(tabela).update(payload).eq("company_id", origem).eq("chave", chave).execute()
            applied_changes.append({
                "table": tabela,
                "document_key": chave,
                "action": "reassign",
                "original_row": original_row,
                "current_company_id": destino_empresa,
                "current_storage_path": novo_storage_path,
                "original_storage_path": caminho_original,
                "xml_original_path": xml_original_path,
                "xml_original_preserved": True,
            })
        else:
            client.from_(tabela).delete().eq("company_id", origem).eq("chave", chave).execute()
            applied_changes.append({
                "table": tabela,
                "document_key": chave,
                "action": "remove",
                "original_row": original_row,
                "original_storage_path": caminho_original,
                "xml_original_path": xml_original_path,
                "xml_original_preserved": True,
            })

    backup_path = backup_dir / _nome_backup()
    backup_path.write_text(
        json.dumps(
            {
                "created_by": "correct_document_ownership_dryrun.py",
                "dry_run": False,
                "originals": originals,
                "applied_changes": applied_changes,
                "skipped": skipped,
                "xml_originals_not_deleted": True,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return backup_path


def rollback_from_backup(backup_path: Path, client) -> None:
    """Rollback reversível a partir do backup JSON; XML original não foi removido."""
    data = json.loads(backup_path.read_text(encoding="utf-8"))
    for change in reversed(data.get("applied_changes") or []):
        tabela = change["table"]
        original = change["original_row"]
        empresa_atual = change.get("current_company_id") or original.get("company_id")
        chave = change["document_key"]
        if change.get("action") == "reassign":
            payload = {"company_id": original.get("company_id")}
            if original.get("storage_path"):
                payload["storage_path"] = original.get("storage_path")
            client.from_(tabela).update(payload).eq("company_id", empresa_atual).eq("chave", chave).execute()
        elif change.get("action") == "remove":
            client.from_(tabela).insert(original).execute()


def main() -> int:
    parser = argparse.ArgumentParser(description="Correção reversível de pertencimento (dry-run por padrão).")
    parser.add_argument("--report", help="relatório JSON da auditoria")
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--apply", action="store_true", help="escreve somente com backup; não executar sem autorização")
    parser.add_argument("--backup-confirmed", action="store_true", help="backup de banco + Storage confirmado")
    parser.add_argument("--backup-dir", default=str(ROOT / "backups" / "document_ownership"), help="backup local; Storage original não é apagado")
    parser.add_argument("--rollback", help="backup JSON criado por --apply; restaura sem remover XML original")
    args = parser.parse_args()

    if args.rollback:
        from app.services.supabase_client import get_supabase_admin

        rollback_from_backup(Path(args.rollback), get_supabase_admin())
        print(json.dumps({"rollback": True, "backup": args.rollback, "xml_originals_not_deleted": True}, ensure_ascii=False, indent=2))
        return 0

    report = _carregar_report(args.report, args.demo)
    operacoes = plan_from_report(report)
    saida = {"dry_run": not args.apply, "writes": bool(args.apply), "operations": operacoes}
    if not args.apply:
        print(json.dumps(saida, ensure_ascii=False, indent=2))
        return 0
    if not args.backup_confirmed:
        raise SystemExit("Recusado: informe --backup-confirmed e backup externo; nada foi escrito.")

    from app.config import settings
    from app.services.supabase_client import get_supabase_admin

    backup_path = apply_operations(operacoes, get_supabase_admin(), Path(args.backup_dir), settings.storage_bucket)
    print(json.dumps({"dry_run": False, "backup": str(backup_path), "operations": len(operacoes)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
