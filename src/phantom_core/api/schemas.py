"""Request and response schemas for the REST API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class SourceSpec(BaseModel):
    type: Literal["csv", "json"] = Field(description="Input format")
    path: str = Field(description="Path to the event file, relative to the server")


class AnalysisRequest(BaseModel):
    source: SourceSpec
    config_overrides: dict[str, Any] = Field(
        default_factory=dict,
        description="Dotted-path configuration overrides, e.g. correlation.window_seconds",
    )
    reference_time: str | None = Field(
        default=None,
        description="ISO 8601 reference time; defaults to the latest event in the data",
    )


class AnalysisAccepted(BaseModel):
    run_id: str
    status: str


class ErrorResponse(BaseModel):
    error_code: str
    message: str
    details: dict[str, Any] | None = None
    run_id: str | None = None
