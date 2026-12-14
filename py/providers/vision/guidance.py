"""Validated photography decisions; never invent an overlay or camera setting."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
import math


class Overlay(BaseModel):
    model_config = ConfigDict(extra="forbid")
    grid: Literal["thirds", "center", "none"] = "none"
    target_point_norm: list[float] = Field(min_length=2, max_length=2)

    @model_validator(mode="after")
    def valid_point(self):
        if not all(math.isfinite(n) and 0 <= n <= 1 for n in self.target_point_norm):
            raise ValueError("invalid target point")
        return self


CheckStatus = Literal["ok", "issue", "uncertain", "not_applicable"]
Focus = Literal["framing", "lighting", "viewpoint", "pose", "background", "color", "overall"]

class VisualChecks(BaseModel):
    model_config = ConfigDict(extra="forbid")
    framing: CheckStatus = "uncertain"
    lighting: CheckStatus = "uncertain"
    viewpoint: CheckStatus = "uncertain"
    pose: CheckStatus = "not_applicable"
    background: CheckStatus = "uncertain"
    color: CheckStatus = "uncertain"


class Guidance(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    state: Literal["adjust", "hold", "ready", "uncertain"]
    observation: str = Field(min_length=1, max_length=120)
    instruction: str = Field(min_length=1, max_length=60)
    action_type: Literal["reframe", "change_viewpoint", "subject_pose", "lighting", "exposure", "level", "hold", "none"]
    overlay: Overlay | None = None
    needs_visual_recheck: bool = True
    focus: Focus = "overall"
    issue_level: Literal["none", "minor", "important"] | None = None
    certainty: Literal["clear", "uncertain"] = "clear"
    optional_instruction: str = Field(default="",max_length=60)
    optional_value: Literal["none","useful"] = "none"
    issue_key: str = Field(default="",max_length=64,pattern=r"^[a-z0-9_]*$")
    checks: VisualChecks = Field(default_factory=VisualChecks)

    @model_validator(mode="after")
    def consistent_decision(self):
        if self.certainty == "uncertain":
            self.optional_instruction=""
            self.state,self.action_type="uncertain","none"
            self.instruction="当前画面细节看不清，你可以直接拍摄或点更新再看看。"
        elif self.issue_level in {"none","minor"}:
            if self.optional_value=="useful" and not self.optional_instruction and self.issue_level=="minor":
                self.optional_instruction=self.instruction
            if self.optional_value!="useful":self.optional_instruction=""
            self.state,self.action_type="ready","hold"
            self.instruction="现在就可以拍，保持这个角度。"
        elif self.issue_level=="important" and (self.state in {"ready","hold"} or self.action_type in {"hold","none"}):
            raise ValueError("important issue contradicts ready/hold decision")
        if self.state=="adjust":self.optional_instruction=""
        if self.state in {"ready", "hold", "uncertain"} or self.action_type != "reframe":
            self.overlay = None
        if self.state in {"ready", "hold"}:
            self.action_type = "hold"
            self.needs_visual_recheck = False
        return self


def decision_events(value: dict) -> list[dict] | None:
    try:
        decision = Guidance.model_validate(value)
    except ValidationError:
        return None
    overlay = decision.overlay
    return [
        {"type": "guidance", "state": decision.state, "observation": decision.observation,
         "action_type": decision.action_type, "needs_visual_recheck": decision.needs_visual_recheck,
         "focus": decision.focus, "checks": decision.checks.model_dump(),
         "issue_level":decision.issue_level,"issue_key":decision.issue_key,"optional_instruction":decision.optional_instruction},
        {"type": "strategy", "grid": overlay.grid if overlay else "none",
         "target_point_norm": overlay.target_point_norm if overlay else None},
        {"type": "ui", "text": decision.instruction, "level": "warn" if decision.state == "uncertain" else "info"},
        {"type": "done"},
    ]
