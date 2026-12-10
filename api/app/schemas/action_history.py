from __future__ import annotations
from typing import Any, Optional
from pydantic import BaseModel


class ActionHistoryItem(BaseModel):
    id: str
    created_at: str
    actor_user_id: Optional[str] = None
    actor_name: str
    actor_email: Optional[str] = None
    actor_role: str
    gestor_responsavel_id: Optional[str] = None
    action_code: str
    action_label: str
    module: str
    target_type: Optional[str] = None
    target_id: Optional[str] = None
    target_name: Optional[str] = None
    company_id: Optional[str] = None
    company_name: Optional[str] = None
    result: str
    result_reason: Optional[str] = None
    origin: str
    details: Optional[dict[str, Any]] = None
    ip_address: Optional[str] = None
    ip_visible: Optional[bool] = None


class ActionHistoryListResponse(BaseModel):
    items: list[ActionHistoryItem]
    total: int
    limit: int
    offset: int
