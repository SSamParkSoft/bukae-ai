from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

DEFAULT_WORKFLOW_VERSION = "v1"
ALLOWED_ANALYSIS_MODES = {"production", "experiment"}


class AgentSourceCommandPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    message_id: str = Field(min_length=1)
    job_id: str
    user_id: str
    state_version: int = Field(ge=0)
    command_version: int = Field(default=0, ge=0)
    workflow_version: str = Field(default=DEFAULT_WORKFLOW_VERSION, min_length=1)
    video_url: str = Field(min_length=1)
    product_info_url: str | None = None
    product_info_text: str | None = None
    product_image_urls: list[str] | None = None
    state_snapshot: dict[str, Any] = Field(default_factory=dict)

    @field_validator("message_id", "video_url")
    @classmethod
    def validate_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value must not be blank")
        return value

    @field_validator("job_id", "user_id")
    @classmethod
    def validate_uuid(cls, value: str) -> str:
        return str(UUID(value))


class AgentInterviewCommandPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    message_id: str = Field(min_length=1)
    job_id: str
    state_version: int = Field(ge=0)
    command_version: int = Field(default=0, ge=0)
    workflow_version: str = Field(default=DEFAULT_WORKFLOW_VERSION, min_length=1)
    trigger_type: str = Field(default="user_answer", min_length=1)
    answer: str | None = None
    state_snapshot: dict[str, Any]

    @field_validator("message_id")
    @classmethod
    def validate_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value must not be blank")
        return value

    @field_validator("answer")
    @classmethod
    def validate_answer(cls, value: str | None) -> str | None:
        if value is None:
            return value
        if not value.strip():
            raise ValueError("answer must not be blank")
        return value

    @field_validator("job_id")
    @classmethod
    def validate_job_id(cls, value: str) -> str:
        return str(UUID(value))


class AgentAnalysisCommandPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    message_id: str = Field(min_length=1)
    job_id: str
    state_version: int = Field(ge=0)
    command_version: int = Field(default=0, ge=0)
    workflow_version: str = Field(default=DEFAULT_WORKFLOW_VERSION, min_length=1)
    local_video_path: str = Field(min_length=1)
    source_video_url: str = Field(min_length=1)
    analysis_mode: str = Field(default="production", min_length=1)
    product_info_url: str | None = None
    product_info_text: str | None = None
    state_snapshot: dict[str, Any] = Field(default_factory=dict)

    @field_validator("message_id", "local_video_path", "source_video_url")
    @classmethod
    def validate_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value must not be blank")
        return value

    @field_validator("job_id")
    @classmethod
    def validate_job_id(cls, value: str) -> str:
        return str(UUID(value))

    @field_validator("analysis_mode")
    @classmethod
    def validate_analysis_mode(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in ALLOWED_ANALYSIS_MODES:
            raise ValueError(f"analysis_mode must be one of {sorted(ALLOWED_ANALYSIS_MODES)}")
        return normalized
