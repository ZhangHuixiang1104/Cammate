"""Public contracts for the photography agent and its confirmation boundary."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class LocationContext(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    accuracy_m: float = Field(ge=0, le=100000)
    captured_at: int = Field(ge=1)
    source: Literal["device"] = "device"
    crs: Literal["wgs84"] = "wgs84"


class NearbyQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    query: str = Field(default="公园", min_length=1, max_length=60)
    radius_m: int = Field(default=2000, ge=100, le=5000)
    city: str = Field(default="", max_length=60)


class WalkingRoute(BaseModel):
    model_config = ConfigDict(extra="forbid")
    poi_id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")


class CurrentConditions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    day: str = Field(default="", max_length=10)


class AgentInput(BaseModel):
    reference_id: int | None = Field(default=None, ge=1)
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    goal: str = Field(min_length=1, max_length=1000)
    image_base64: str = Field(default="", max_length=14_000_000)
    place_tag: str = Field(default="", max_length=48)
    location: LocationContext | None = None


class CreationPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=100)
    reference_post_id: int | None = Field(default=None, ge=1)
    private_reference_id: int | None = Field(default=None, ge=1)
    rationale: str = Field(min_length=1, max_length=800)
    steps: list[str] = Field(min_length=1, max_length=8)
    action: Literal["compose"] = "compose"

    @model_validator(mode="after")
    def one_reference(self):
        if (self.reference_post_id is None) == (self.private_reference_id is None):
            raise ValueError("select exactly one community or private reference")
        return self


class AgentRunView(BaseModel):
    run_id: str
    status: Literal[
        "queued",
        "running",
        "awaiting_confirmation",
        "confirming",
        "completed",
        "failed",
        "submitted",
        "canceled",
    ]
    message: str = ""
    reply: dict[str, Any] | None = None
    plan: CreationPlan | None = None
    steps: list[dict[str, Any]] = Field(default_factory=list)
    job_id: int | None = None
    error_code: str = ""
    expires_at: int
    conversation_id: str | None = None


class ConfirmPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmed: Literal[True]


class SearchReferences(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    scene_type: Literal["portrait", "general", "landscape", "food", "night", "pet", "flower"] = (
        "portrait"
    )
    place_tag: str = Field(default="", max_length=48)
    limit: int = Field(default=4, ge=1, le=6)


class NoArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConversationInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(default="摄影创作", min_length=1, max_length=100)


class TurnInput(BaseModel):
    clear_photo: bool = False
    reference_id: int | None = Field(default=None, ge=1)
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    goal: str = Field(min_length=1, max_length=1000)
    image_base64: str | None = Field(default=None, min_length=16, max_length=14_000_000)
    place_tag: str = Field(default="", max_length=48)
    location: LocationContext | None = None
    request_id: str = Field(min_length=8, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")


class KnowledgeQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    query: str = Field(min_length=1, max_length=200)
    limit: int = Field(default=3, ge=1, le=5)


class LocationQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    query: str = Field(min_length=2, max_length=80)
    country_code: str = Field(default="", max_length=2)


class ShootingConditions(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    location_id: int = Field(ge=1)
    day: str = Field(default="", max_length=10)
