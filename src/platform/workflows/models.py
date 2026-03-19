from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict


class ProjectWorkflowRuntimeState(BaseModel):
    model_config = ConfigDict(extra="ignore")

    project_id: str
    status: str
    current_step: str
    last_signal_name: str | None = None


@dataclass
class QueuedWorkflowEvent:
    signal_name: str
    payload: dict
