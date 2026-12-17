from __future__ import annotations

from datetime import datetime, timezone

from app.services import sync_orchestration

BASE = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)


def test_ciclo_automatico_pausa_3_horas_e_mantem_intervalo_de_30_min():
    assert sync_orchestration.CYCLE_PAUSE_HOURS == 3
    assert sync_orchestration.GAP_MINUTES == 30
    assert sync_orchestration.next_cycle_start(BASE) == "2026-12-17T15:00:00+00:00"
    assert sync_orchestration.next_type_run(BASE) == "2026-12-17T12:30:00+00:00"


def test_consentimento_reflete_pausa_de_3_horas():
    texto = sync_orchestration.consent_text()

    assert "pausa por 3 horas" in texto
    assert "após 3 horas" in texto
    assert "12 horas" not in texto
