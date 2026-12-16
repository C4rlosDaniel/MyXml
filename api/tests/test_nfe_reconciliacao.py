from __future__ import annotations

from datetime import datetime, timezone

from app.services import nfe_reconciliacao_service


def test_agenda_reconsulta_progressiva() -> None:
    agora = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)

    assert nfe_reconciliacao_service.proxima_reconsulta(0, agora=agora) == "2026-12-16T13:00:00+00:00"
    assert nfe_reconciliacao_service.proxima_reconsulta(1, agora=agora) == "2026-12-16T18:00:00+00:00"
    assert nfe_reconciliacao_service.proxima_reconsulta(2, agora=agora) == "2026-12-17T12:00:00+00:00"
    assert nfe_reconciliacao_service.proxima_reconsulta(3, agora=agora) is None
