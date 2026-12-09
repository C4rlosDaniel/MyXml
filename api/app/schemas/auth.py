from __future__ import annotations

from pydantic import BaseModel


class CurrentUserOut(BaseModel):
    id: str
    email: str | None = None
    name: str | None = None
    role: str
    permissions: dict[str, bool] | None = None
    created_by: str | None = None
    max_contadores: int | None = None
    device_binding_required: bool = False
