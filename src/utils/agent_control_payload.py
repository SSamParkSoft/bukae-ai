from enum import Enum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AgentControlEventType(str, Enum):
    RUN_STARTED = "RUN_STARTED"
    HEARTBEAT = "HEARTBEAT"
    CHECKPOINT = "CHECKPOINT"
    NODE_STARTED = "NODE_STARTED"
    NODE_COMPLETED = "NODE_COMPLETED"
    NODE_FAILED = "NODE_FAILED"
    RUN_RELEASED = "RUN_RELEASED"
    HUMAN_APPROVAL_REQUIRED = "HUMAN_APPROVAL_REQUIRED"


class AgentControlPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    message_id: str = Field(min_length=1)
    event_type: AgentControlEventType
    job_id: str
    run_id: str = Field(min_length=1)
    command_version: int = Field(ge=0)
    state_version: int | None = Field(default=None, ge=0)
    workflow_version: str | None = Field(default=None, min_length=1)
    node_name: str | None = None
    attempt: int | None = Field(default=None, ge=1)
    node_status: str | None = None
    model_name: str | None = None
    prompt_version: str | None = None
    prompt_bundle_version: str | None = None
    model_route_version: str | None = None
    latency_ms: int | None = Field(default=None, ge=0)
    error_code: str | None = None
    planning_mode: str | None = None
    lease_ttl_seconds: int | None = Field(default=None, ge=1)
    last_checkpoint_stage: str | None = None
    state_snapshot: dict[str, Any] | None = None
    payload_ref: str | None = None
    summary: str | None = None

    @field_validator("job_id")
    @classmethod
    def validate_job_id(cls, value: str) -> str:
        return str(UUID(value))

    @field_validator("message_id", "run_id")
    @classmethod
    def validate_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value must not be blank")
        return value


def build_control_payload(
    *,
    event_type: str,
    job_id: str,
    run_id: str,
    command_version: int,
    extra_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    raw_payload: dict[str, Any] = {
        "message_id": str(uuid4()),
        "event_type": event_type,
        "job_id": job_id,
        "run_id": run_id,
        "command_version": command_version,
    }
    if extra_data:
        raw_payload.update(extra_data)
    payload = AgentControlPayload.model_validate(raw_payload)
    return payload.model_dump(mode="json", exclude_none=True)


__all__ = [
    "AgentControlEventType",
    "AgentControlPayload",
    "build_control_payload",
]
