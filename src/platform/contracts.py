"""
Temporal project workflow가 backend와 교환하는 payload 계약입니다.
"""
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


PROJECT_WORKFLOW_NAME = "ProjectWorkflow"
SIGNAL_SUBMIT_BENCHMARK = "submitBenchmark"
SIGNAL_SUBMIT_REFERENCE_SELECTION = "submitReferenceSelection"
SIGNAL_SELECT_CATEGORY = "selectCategory"
SIGNAL_SUBMIT_INTAKE = "submitIntake"
SIGNAL_SUBMIT_PLANNING_MESSAGE = "submitPlanningMessage"
SIGNAL_APPROVE_BRIEF = "approveBrief"
SIGNAL_REQUEST_BRIEF_REVISION = "requestBriefRevision"
SIGNAL_REQUEST_GENERATION = "requestGeneration"
ACTIVITY_FETCH_BENCHMARK_CONTEXT = "fetchBenchmarkContext"
ACTIVITY_PERSIST_BENCHMARK_ANALYSIS = "persistBenchmarkAnalysis"
ACTIVITY_FETCH_PLANNING_CONTEXT = "fetchPlanningContext"
ACTIVITY_PERSIST_PLANNING_RESULT = "persistPlanningResult"
ACTIVITY_FETCH_GENERATION_CONTEXT = "fetchGenerationContext"
ACTIVITY_PERSIST_GENERATION_RESULT = "persistGenerationResult"
ACTIVITY_RECORD_PROJECT_FAILURE = "recordProjectFailure"


class WorkflowPayloadModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="ignore")


class ProjectWorkflowStartInput(WorkflowPayloadModel):
    project_id: str = Field(alias="projectId")
    user_id: str = Field(alias="userId")
    title: str = ""
    memo: str | None = None
    test_label: str | None = Field(default=None, alias="testLabel")


class SubmitBenchmarkSignalInput(WorkflowPayloadModel):
    project_id: str = Field(alias="projectId")
    benchmark_submission_id: str = Field(alias="benchmarkSubmissionId")
    source_url: str = Field(alias="sourceUrl")
    normalized_source_url: str = Field(alias="normalizedSourceUrl")
    platform_type: str = Field(alias="platformType")
    requested_reference_points: list[str] = Field(default_factory=list, alias="requestedReferencePoints")


class SubmitReferenceSelectionSignalInput(WorkflowPayloadModel):
    project_id: str = Field(alias="projectId")
    reference_selection_id: str = Field(alias="referenceSelectionId")
    benchmark_analysis_id: str = Field(alias="benchmarkAnalysisId")
    selected_dimensions: list[str] = Field(default_factory=list, alias="selectedDimensions")
    selection_notes: str | None = Field(default=None, alias="selectionNotes")
    preferred_dimensions: list[str] = Field(default_factory=list, alias="preferredDimensions")
    avoided_dimensions: list[str] = Field(default_factory=list, alias="avoidedDimensions")
    dimension_priorities: dict[str, int] = Field(default_factory=dict, alias="dimensionPriorities")
    dimension_strengths: dict[str, str] = Field(default_factory=dict, alias="dimensionStrengths")
    selection_rationale_cards: list[dict[str, Any]] = Field(default_factory=list, alias="selectionRationaleCards")


class SelectCategorySignalInput(WorkflowPayloadModel):
    project_id: str = Field(alias="projectId")
    category: str


class SubmitIntakeSignalInput(WorkflowPayloadModel):
    project_id: str = Field(alias="projectId")
    intake_submission_id: str = Field(alias="intakeSubmissionId")
    category: str
    normalized_payload: dict[str, Any] = Field(default_factory=dict, alias="normalizedPayload")


class SubmitPlanningMessageSignalInput(WorkflowPayloadModel):
    project_id: str = Field(alias="projectId")
    planning_session_id: str = Field(alias="planningSessionId")
    message_type: str = Field(alias="messageType")
    message: str
    payload: dict[str, Any] = Field(default_factory=dict)


class ApproveBriefSignalInput(WorkflowPayloadModel):
    project_id: str = Field(alias="projectId")
    brief_version_id: str = Field(alias="briefVersionId")
    approved_by_user_id: str = Field(alias="approvedByUserId")


class RequestBriefRevisionSignalInput(WorkflowPayloadModel):
    project_id: str = Field(alias="projectId")
    brief_version_id: str = Field(alias="briefVersionId")
    revision_note: str = Field(alias="revisionNote")


class RequestGenerationSignalInput(WorkflowPayloadModel):
    project_id: str = Field(alias="projectId")
    generation_request_id: str = Field(alias="generationRequestId")
    brief_version_id: str = Field(alias="briefVersionId")
    generation_mode: str = Field(alias="generationMode")
    variant_count: int | None = Field(default=None, alias="variantCount")
