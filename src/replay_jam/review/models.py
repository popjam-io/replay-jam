"""Portable review output and renderer metadata."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


def _provider_schema(schema: dict[str, Any]) -> None:
    """Keep limits in Pydantic validation, outside provider schema compilation.

    Gemini rejects this nested review schema with INVALID_ARGUMENT when its
    many string/list size bounds are included. Removing only compiler bounds
    leaves field types, required fields and enums intact. Validation still
    applies every Field constraint to model output before it is accepted.
    """

    def visit(value: Any) -> None:
        if isinstance(value, dict):
            for key in ("maxLength", "minLength", "maxItems", "minItems", "minimum", "maximum"):
                value.pop(key, None)
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(schema)


class BoundedOutput(BaseModel):
    model_config = ConfigDict(json_schema_extra=_provider_schema)


class RenderedFrame(BaseModel):
    id: str
    t_ms: int
    file: str
    width: int
    height: int
    nodes: dict[str, dict[str, Any]] = Field(default_factory=dict)
    caption: str = ""
    code: str | None = None


class RenderManifest(BaseModel):
    replayer: str = ""
    frames: list[RenderedFrame] = Field(default_factory=list)
    gaps: list[dict[str, Any]] = Field(default_factory=list)
    skipped: list[dict[str, Any]] = Field(default_factory=list)
    blocked_requests: int = 0
    failed_requests: int = 0
    sandbox_tokens: list[str] = Field(default_factory=list)


class Evidence(BoundedOutput):
    type: Literal["frame", "event"]
    ref: str = Field(description="Exact time in milliseconds of a supplied event or rendered frame.")
    note: str = Field(max_length=1000)


class SuggestedIssue(BoundedOutput):
    title: str = Field(max_length=200)
    body: str = Field(max_length=5000)


class Finding(BoundedOutput):
    kind: Literal[
        "rage_click",
        "dead_click",
        "error_shown",
        "silent_failure",
        "slow_response",
        "endless_spinner",
        "layout_broken",
        "confusing_flow",
        "form_loop",
        "abandon",
        "js_error",
        "failed_request",
        "other",
    ]
    severity: Literal["blocks_task", "slows_task", "cosmetic"]
    title: str = Field(max_length=200)
    what_happened: str = Field(max_length=3000)
    t_start_ms: int = Field(ge=0)
    t_end_ms: int = Field(ge=0)
    route: str = Field(max_length=1000)
    evidence: list[Evidence] = Field(min_length=1, max_length=12)
    repro_steps: list[str] = Field(default_factory=list, max_length=12)
    suggested_issue: SuggestedIssue | None = None


class JourneyStep(BoundedOutput):
    t_ms: int = Field(ge=0)
    route: str
    action: str
