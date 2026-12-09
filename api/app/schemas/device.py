from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class BindCodeIn(BaseModel):
    code: str = Field(min_length=4, max_length=80)


class CredentialIn(BaseModel):
    credential: dict[str, Any]


class MachineOut(BaseModel):
    id: str | None = None
    kind: str | None = None
    nickname: str | None = None
    status: str | None = None
    bound_at: datetime | None = None
    last_seen_at: datetime | None = None


class DeviceStatusOut(BaseModel):
    required: bool
    bound: bool
    has_passkey: bool = False
    webauthn_available: bool = False
    machine: MachineOut | None = None


class MessageOut(BaseModel):
    message: str
    credential_id: str | None = None
