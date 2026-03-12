from enum import Enum
from typing import Any
from uuid import UUID
from uuid import uuid4

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator


class AgentStatusStage(str, Enum):
    INIT = "INIT"
    SOURCING = "SOURCING"
    SOURCING_DONE = "SOURCING_DONE"
    ANALYZING = "ANALYZING"
    VIDEO_ANALYZED = "VIDEO_ANALYZED"
    INTERVIEW_PENDING = "INTERVIEW_PENDING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class AgentEventType(str, Enum):
    STATE_UPDATED = "STATE_UPDATED"
    INTERVIEW_REQUESTED = "INTERVIEW_REQUESTED"


DEFAULT_WORKFLOW_VERSION = "v1"


class AgentStatusPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    message_id: str = Field(min_length=1)
    job_id: str
    stage: AgentStatusStage
    event_type: AgentEventType | None = None
    message: str = Field(min_length=1)
    run_id: str | None = None
    node_name: str | None = None
    attempt: int | None = Field(default=None, ge=1)
    node_status: str | None = None
    payload_ref: str | None = None
    summary: str | None = None
    question: str | None = None
    command_version: int | None = Field(default=None, ge=0)
    state_version: int | None = Field(default=None, ge=0)
    workflow_version: str | None = Field(default=None, min_length=1)
    prompt_bundle_version: str | None = Field(default=None, min_length=1)
    model_route_version: str | None = Field(default=None, min_length=1)
    state_snapshot: dict[str, Any] | None = None
    skeletonUrl: AnyHttpUrl | None = None
    guideUrl: AnyHttpUrl | None = None
    scriptUrl: AnyHttpUrl | None = None

    @field_validator("message_id")
    @classmethod
    def validate_message_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("message_id must not be blank")
        return value

    @field_validator("job_id")
    @classmethod
    def validate_job_id(cls, value: str) -> str:
        return str(UUID(value))

    @model_validator(mode="after")
    def validate_stage_payload(self) -> "AgentStatusPayload":
        present_artifacts = {
            "skeletonUrl": self.skeletonUrl,
            "guideUrl": self.guideUrl,
            "scriptUrl": self.scriptUrl,
        }
        present_keys = [key for key, value in present_artifacts.items() if value is not None]

        if self.stage == AgentStatusStage.INTERVIEW_PENDING:
            if self.question is None:
                raise ValueError("INTERVIEW_PENDING stage requires question")
            if self.state_snapshot is None:
                raise ValueError("INTERVIEW_PENDING stage requires state_snapshot")
            if self.event_type is None:
                self.event_type = AgentEventType.INTERVIEW_REQUESTED
            elif self.event_type != AgentEventType.INTERVIEW_REQUESTED:
                raise ValueError("INTERVIEW_PENDING stage requires INTERVIEW_REQUESTED event_type")
            return self

        if self.state_snapshot is not None:
            if self.event_type is None:
                self.event_type = AgentEventType.STATE_UPDATED
            elif self.event_type != AgentEventType.STATE_UPDATED:
                raise ValueError(f"{self.stage.value} stage requires STATE_UPDATED event_type when state_snapshot is present")
        elif self.event_type is not None:
            raise ValueError(f"{self.stage.value} stage does not allow event_type without state_snapshot")

        if self.question is not None:
            raise ValueError(f"{self.stage.value} stage does not allow question")

        if self.stage == AgentStatusStage.ANALYZING:
            disallowed = [key for key in ("guideUrl", "scriptUrl") if key in present_keys]
            if disallowed:
                raise ValueError(f"ANALYZING stage does not allow {', '.join(disallowed)}")
            return self

        if self.stage == AgentStatusStage.COMPLETED:
            if self.guideUrl is None or self.scriptUrl is None:
                raise ValueError("COMPLETED stage requires both guideUrl and scriptUrl")
            if self.skeletonUrl is not None:
                raise ValueError("COMPLETED stage does not allow skeletonUrl")
            return self

        if present_keys:
            raise ValueError(f"{self.stage.value} stage does not allow artifact fields: {', '.join(present_keys)}")

        return self


def build_status_payload(job_id: str, stage: str, message: str, extra_data: dict | None = None) -> dict:
    raw_payload = {
        "message_id": str(uuid4()),
        "job_id": job_id,
        "stage": stage,
        "message": message,
        "workflow_version": DEFAULT_WORKFLOW_VERSION,
    }

    if extra_data:
        raw_payload.update(extra_data)

    payload = AgentStatusPayload.model_validate(raw_payload)
    return payload.model_dump(mode="json", exclude_none=True)


__all__ = [
    "AgentStatusPayload",
    "AgentEventType",
    "AgentStatusStage",
    "DEFAULT_WORKFLOW_VERSION",
    "ValidationError",
    "build_status_payload",
]
