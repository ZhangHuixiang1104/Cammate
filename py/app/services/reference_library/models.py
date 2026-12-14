from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class ReferenceUpload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    image_base64: str | None = Field(default=None, min_length=16, max_length=14_000_000)
    post_id: int | None = Field(default=None, ge=1)
    title: str = Field(default="我的拍摄参考", min_length=1, max_length=80)
    request_id: str = Field(min_length=8, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")

    @model_validator(mode="after")
    def exactly_one_image(self):
        if (self.image_base64 is None) == (self.post_id is None):
            raise ValueError("upload an image or select a published post")
        return self


class PlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    goal: str = Field(
        default="给我三种适合这张参考图、能用手机实践的拍法", min_length=1, max_length=600
    )
    request_id: str = Field(min_length=8, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")


class ShootingPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=40)
    effect: str = Field(min_length=1, max_length=140)
    direction: str = Field(min_length=1, max_length=140)
    phone_height: str = Field(min_length=1, max_length=100)
    framing: str = Field(min_length=1, max_length=160)
    pose: str = Field(min_length=1, max_length=140)
    conditions: str = Field(min_length=1, max_length=180)
    steps: list[str] = Field(min_length=1, max_length=3)

    @model_validator(mode="after")
    def bounded_steps(self):
        if any(not item.strip() or len(item) > 120 for item in self.steps):
            raise ValueError("invalid shooting step")
        return self


class ShootingPlans(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plans: list[ShootingPlan] = Field(min_length=2, max_length=3)

    @model_validator(mode="after")
    def distinct_options(self):
        names = {plan.name.casefold() for plan in self.plans}
        choices = {
            (plan.direction, plan.phone_height, plan.framing, plan.pose) for plan in self.plans
        }
        if len(names) != len(self.plans) or len(choices) != len(self.plans):
            raise ValueError("shooting options must have distinct names and practical choices")
        return self


class CompareRequest(BaseModel):
    image_base64: str = Field(min_length=16, max_length=4_000_000)
    version_id: int = Field(ge=1)
    plan_index: int = Field(ge=0, le=2)


class Comparison(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: Literal["ready", "adjust", "uncertain"]
    observation: str = Field(min_length=1, max_length=180)
    instruction: str = Field(min_length=1, max_length=100)
    optional_instruction: str = Field(default="", max_length=100)
