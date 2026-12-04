"""Rotina de agendamento do SPED Fiscal.

Não há Celery/Redis no projeto. Este módulo é um ponto de entrada idempotente
para ser chamado por um cron/worker externo, por exemplo:

    python -m app.sped.scheduler 2026-11

Ele apenas normaliza XMLs já capturados. A captura SEFAZ continua sujeita a
``SPED_CAPTURE_ENABLED`` e à confirmação explícita do contribuinte.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from app.config import settings
from app.services.supabase_client import get_supabase_admin, maybe_data
from app.sped import service


def _periodo_anterior() -> str:
    hoje = date.today()
    ano = hoje.year if hoje.month > 1 else hoje.year - 1
    mes = hoje.month - 1 if hoje.month > 1 else 12
    return f"{ano:04d}-{mes:02d}"


def empresas_agendadas() -> list[dict[str, Any]]:
    client = get_supabase_admin()
    response = (
        client.from_("sped_profiles")
        .select("company_id,captura_automatica")
        .eq("captura_automatica", True)
        .execute()
    )
    return maybe_data(response) or []


def executar_agendamentos(period: str | None = None) -> dict[str, Any]:
    if not settings.sped_enabled:
        return {"executadas": 0, "mensagem": "SPED desabilitado."}

    periodo = period or _periodo_anterior()
    resultado: list[dict[str, Any]] = []
    for perfil in empresas_agendadas():
        company_id = str(perfil.get("company_id") or "")
        if not company_id:
            continue
        try:
            run = service.create_normalization_run(company_id, periodo)
            detalhe = service.normalize_run(str(run["id"]))
            resultado.append(
                {
                    "company_id": company_id,
                    "run_id": run["id"],
                    "status": detalhe.get("status"),
                    "normalized": detalhe.get("normalized", 0),
                }
            )
        except Exception as exc:  # noqa: BLE001 - uma empresa não deve parar as demais
            resultado.append(
                {
                    "company_id": company_id,
                    "status": "falhou",
                    "erro": str(exc),
                }
            )
    return {"period": periodo, "execucoes": resultado}


def main() -> None:
    import sys

    periodo = sys.argv[1] if len(sys.argv) > 1 else None
    print(json.dumps(executar_agendamentos(periodo), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
