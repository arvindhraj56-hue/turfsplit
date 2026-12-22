from __future__ import annotations

import re
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .config import settings
from .domain import LAYOUT_MAP

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _clean_text(value: str) -> str:
    return " ".join(value.strip().split())


class BookingCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    booking_date: str
    slot_hour: int = Field(ge=0, le=23)
    layout_code: str = Field(min_length=1, max_length=8)
    team_name: str = Field(min_length=2, max_length=80)
    captain_name: str = Field(min_length=2, max_length=80)
    captain_phone: str = Field(default="", max_length=30)
    notes: str = Field(default="", max_length=280)

    @field_validator("booking_date")
    @classmethod
    def check_date(cls, v: str) -> str:
        if not DATE_RE.match(v):
            raise ValueError("Date must be YYYY-MM-DD.")
        date.fromisoformat(v)
        return v

    @field_validator("slot_hour")
    @classmethod
    def check_hour(cls, v: int) -> int:
        if v < settings.open_hour or v >= settings.close_hour:
            raise ValueError(f"Slot hour must be between {settings.open_hour:02d}:00 and {settings.close_hour - 1:02d}:00.")
        return v

    @field_validator("layout_code")
    @classmethod
    def check_layout(cls, v: str) -> str:
        code = v.strip().upper()
        if code not in LAYOUT_MAP:
            raise ValueError("Unknown pitch or court layout.")
        return code

    @field_validator("team_name", "captain_name")
    @classmethod
    def clean_required(cls, v: str) -> str:
        cleaned = _clean_text(v)
        if len(cleaned) < 2:
            raise ValueError("Must be at least 2 characters.")
        return cleaned

    @field_validator("captain_phone", "notes")
    @classmethod
    def clean_optional(cls, v: str) -> str:
        return _clean_text(v)


class ExtensionRequestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(default="", max_length=200)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, v: str) -> str:
        return _clean_text(v)


class StandbyJoinIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    booking_date: str
    slot_hour: int = Field(ge=0, le=23)
    layout_code: str = Field(min_length=1, max_length=8)
    team_name: str = Field(min_length=2, max_length=80)
    captain_name: str = Field(min_length=2, max_length=80)
    captain_phone: str = Field(default="", max_length=30)

    @field_validator("booking_date")
    @classmethod
    def check_date(cls, v: str) -> str:
        if not DATE_RE.match(v):
            raise ValueError("Date must be YYYY-MM-DD.")
        date.fromisoformat(v)
        return v

    @field_validator("slot_hour")
    @classmethod
    def check_hour(cls, v: int) -> int:
        if v < settings.open_hour or v >= settings.close_hour:
            raise ValueError(f"Slot hour must be between {settings.open_hour:02d}:00 and {settings.close_hour - 1:02d}:00.")
        return v

    @field_validator("layout_code")
    @classmethod
    def check_layout(cls, v: str) -> str:
        code = v.strip().upper()
        if code not in LAYOUT_MAP:
            raise ValueError("Unknown pitch or court layout.")
        return code

    @field_validator("team_name", "captain_name")
    @classmethod
    def clean_required(cls, v: str) -> str:
        cleaned = _clean_text(v)
        if len(cleaned) < 2:
            raise ValueError("Must be at least 2 characters.")
        return cleaned

    @field_validator("captain_phone")
    @classmethod
    def clean_optional(cls, v: str) -> str:
        return _clean_text(v)


class StandbyClaimIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_token: str | None = Field(default=None, max_length=120)
    team_name: str | None = Field(default=None, min_length=2, max_length=80)
    captain_name: str | None = Field(default=None, min_length=2, max_length=80)
    captain_phone: str = Field(default="", max_length=30)


class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=1, max_length=200)


class StaffUserCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=5, max_length=200)
    name: str = Field(min_length=2, max_length=100)
    role: Literal["manager", "groundsman"]
    password: str = Field(min_length=8, max_length=200)


class UnitUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["open", "wet", "maintenance"] | None = None
    status_note: str | None = Field(default=None, max_length=240)
    net_reset_done: bool | None = None


class FloodlightUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_on: bool


class RainModeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    booking_date: str
    enabled: bool
    note: str = Field(default="Outdoor grass turf closed due to rain. Covered courts remain open.", max_length=240)


class TransitionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["check_in", "start", "complete", "no_show", "release", "cancel"]
    note: str = Field(default="", max_length=240)
    open_standby_offer: bool = True


class ExtensionResolveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "deny"]


class IncidentCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    unit_code: str | None = Field(default=None, max_length=8)
    category: Literal["rain", "net", "light", "surface", "gear", "other"]
    note: str = Field(min_length=3, max_length=300)


class IncidentUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resolved: bool
