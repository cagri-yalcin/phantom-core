"""Request and response schemas for the REST API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from phantom_core.domain.triage import MAX_NOTE_CHARS, clean_note


class SourceSpec(BaseModel):
    type: Literal["csv", "json", "sshd"] = Field(description="Input format")
    year: int | None = Field(default=None, description="sshd: year for RFC 3164 timestamps")
    tz: str | None = Field(default=None, description="sshd: time zone, e.g. +03:00 or UTC")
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


class DecisionRequest(BaseModel):
    verdict: Literal["open", "confirmed", "false_positive"]
    note: str = Field(default="", max_length=MAX_NOTE_CHARS, description="Why; plain text")

    @field_validator("note")
    @classmethod
    def _note(cls, value: str) -> str:
        return clean_note(value)


class ErrorResponse(BaseModel):
    error_code: str
    message: str
    details: dict[str, Any] | None = None
    run_id: str | None = None
