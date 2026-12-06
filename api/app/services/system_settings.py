from __future__ import annotations

from typing import Any

from app.config import settings
from app.services.supabase_client import get_supabase_admin, maybe_data

DEFAULT_AUTOMATION = {
    "sefaz_throttle_enabled": True,
    "auto_sync_enabled": False,
    "manifestacao_enabled": False,
}


def get_automation() -> dict[str, bool]:
    # env=true atua como override; DB permite ligar pelo sistema.
    db = {}
    if settings.mock_mode:
        return {
            "sefaz_throttle_enabled": bool(settings.sefaz_throttle_enabled),
            "auto_sync_enabled": bool(settings.auto_sync_enabled),
            "manifestacao_enabled": bool(settings.manifestacao_enabled),
        }
    try:
        client = get_supabase_admin()
        row = maybe_data(
            client.from_("system_settings")
            .select("value")
            .eq("key", "automation")
            .maybe_single()
            .execute()
        )
        if isinstance(row, list):
            row = row[0] if row else None
        if isinstance(row, dict):
            db = row.get("value") or {}
            if not isinstance(db, dict):
                db = {}
    except Exception:
        db = {}
    return {
        # Throttle SEFAZ e padrao do sistema (pode ser desligado explicitamente por env).
        "sefaz_throttle_enabled": bool(settings.sefaz_throttle_enabled) if str(getattr(settings, "sefaz_throttle_enabled", "")).lower() in {"0","false","no"} else True if settings.sefaz_throttle_enabled else bool(db.get("sefaz_throttle_enabled", True)),
        "auto_sync_enabled": bool(settings.auto_sync_enabled or db.get("auto_sync_enabled")),
        "manifestacao_enabled": bool(settings.manifestacao_enabled or db.get("manifestacao_enabled")),
    }


def set_automation(payload: dict[str, Any], user_id: str | None = None) -> dict[str, bool]:
    current = get_automation()
    # Manifestação só pode ser habilitada por admin via UI, mas continua exigindo consentimento no fluxo.
    allowed = {"sefaz_throttle_enabled", "auto_sync_enabled", "manifestacao_enabled"}
    merged = {**DEFAULT_AUTOMATION, **{k: bool(v) for k, v in current.items() if k in allowed}}
    for k in allowed:
        if k in payload:
            merged[k] = bool(payload[k])
    client = get_supabase_admin()
    client.from_("system_settings").upsert({
        "key": "automation",
        "value": merged,
        "updated_by": user_id,
    }, on_conflict="key").execute()
    return merged
