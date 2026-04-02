from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict


class ProjectWorkflowRuntimeState(BaseModel):
    model_config = ConfigDict(extra="ignore")

    project_id: str
    status: str
    current_step: str
    last_signal_name: str | None = None
    last_rejected_signal_name: str | None = None
    last_rejected_signal_reason: str | None = None
    last_failed_signal_name: str | None = None
    last_failed_operation_name: str | None = None
    last_failure_category: str | None = None
    last_failure_summary: str | None = None
    last_failure_retryable: bool | None = None


@dataclass
class QueuedWorkflowEvent:
    signal_name: str
    payload: dict
