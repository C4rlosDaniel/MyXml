"""Testes dos scripts read-only/dry-run de auditoria e correção."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import audit_document_ownership_dryrun as audit  # noqa: E402
import correct_document_ownership_dryrun as correct  # noqa: E402


def test_audit_demo_identifica_mal_atribuidos_sem_escrever() -> None:
    rel = audit._demo()
    assert rel["dry_run"] is True
    assert rel["writes"] is False
    assert rel["counts_by_company_type"]
    assert rel["counts_by_company_type"][0]["invalid"] == 1
    assert rel["counts_by_company_type_reason"][0]["reason"] == "emit_cnpj_mismatch"
    assert rel["affected_storage_paths"] == ["a/x.xml"]
    assert rel["affected"][0]["suggested_reassign_company_id"] == "empresa-b"
    assert rel["affected"][0]["action"] == "reassign"


def test_correct_plan_reassign_remove_sem_aplicar() -> None:
    report = {
        "affected": [
            {
                "company_id": "a",
                "document_type": "nfce",
                "document_key": "1" * 44,
                "storage_path": "a/x.xml",
                "suggested_reassign_company_id": "b",
                "reason": "emit_cnpj_mismatch",
                "action": "reassign",
            },
            {
                "company_id": "a",
                "document_type": "nfe_recebida",
                "document_key": "2" * 44,
                "storage_path": "a/y.xml",
                "suggested_reassign_company_id": "",
                "reason": "no_company_role",
                "action": "remove_db_link_after_backup",
            },
        ]
    }
    ops = correct.plan_from_report(report)
    assert [op["action"] for op in ops] == ["reassign", "remove"]
    assert ops[0]["table"] == "notes"
    assert ops[0]["reassign_company_id"] == "b"
    assert ops[1]["table"] == "nfe_notes"
    assert not any(op.get("delete_xml") for op in ops)


def test_correct_demo_dry_run_nao_escreve() -> None:
    # `main` sem --apply imprime; `_demo` só gera relatório read-only.
    report = audit._demo()
    ops = correct.plan_from_report(report)
    assert len(ops) == 1
    assert correct.__doc__ and "Dry-run por padrão" in correct.__doc__
