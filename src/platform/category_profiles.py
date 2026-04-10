from __future__ import annotations

from typing import Any

PRODUCT_PROMOTION = "PRODUCT_PROMOTION"
REVIEW = "REVIEW"
INFORMATION_TUTORIAL = "INFORMATION_TUTORIAL"
DAILY_VLOG = "DAILY_VLOG"
PERSONAL_BRANDING = "PERSONAL_BRANDING"
EVENT_PROMOTION = "EVENT_PROMOTION"
ENTERTAINMENT = "ENTERTAINMENT"

_CATEGORY_ALIASES = {
    "TUTORIAL": INFORMATION_TUTORIAL,
    "VLOG": DAILY_VLOG,
    "VENUE_PROMOTION": EVENT_PROMOTION,
}

_CATEGORY_LABELS = {
    PRODUCT_PROMOTION: "상품홍보",
    REVIEW: "후기리뷰",
    INFORMATION_TUTORIAL: "정보튜토리얼",
    DAILY_VLOG: "일상브이로그",
    PERSONAL_BRANDING: "개인브랜딩",
    EVENT_PROMOTION: "이벤트장소홍보",
    ENTERTAINMENT: "엔터테인먼트",
}

_VIDEO_TYPE_TO_CATEGORY = {label: category for category, label in _CATEGORY_LABELS.items()}

_CATEGORY_REQUIRED_SLOTS = {
    PRODUCT_PROMOTION: ["target_audience", "hook_point", "story_direction", "core_message", "target_reaction", "cta_goal", "target_duration_sec", "face_plan", "upload_platforms", "product_name"],
    REVIEW: ["target_audience", "hook_point", "story_direction", "core_message", "target_reaction", "cta_goal", "target_duration_sec", "face_plan", "upload_platforms", "product_name"],
    INFORMATION_TUTORIAL: ["target_audience", "hook_point", "story_direction", "core_message", "target_reaction", "cta_goal", "target_duration_sec", "face_plan", "upload_platforms"],
    DAILY_VLOG: ["target_audience", "hook_point", "story_direction", "core_message", "target_reaction", "cta_goal", "target_duration_sec", "face_plan", "upload_platforms"],
    PERSONAL_BRANDING: ["target_audience", "hook_point", "story_direction", "core_message", "target_reaction", "cta_goal", "target_duration_sec", "face_plan", "upload_platforms"],
    EVENT_PROMOTION: ["target_audience", "hook_point", "story_direction", "core_message", "target_reaction", "cta_goal", "target_duration_sec", "face_plan", "upload_platforms", "product_name"],
    ENTERTAINMENT: ["target_audience", "hook_point", "story_direction", "core_message", "target_reaction", "cta_goal", "target_duration_sec", "face_plan", "upload_platforms"],
}

_CATEGORY_QA_FOCUS = {
    PRODUCT_PROMOTION: ["proof", "cta", "originality"],
    REVIEW: ["proof", "tone", "credibility"],
    INFORMATION_TUTORIAL: ["clarity", "structure", "retention"],
    DAILY_VLOG: ["tone", "story_flow", "authenticity"],
    PERSONAL_BRANDING: ["persona", "tone", "message_clarity"],
    EVENT_PROMOTION: ["atmosphere", "proof", "cta"],
    ENTERTAINMENT: ["hook", "rhythm", "novelty"],
}

_CATEGORY_PRIORITY_SLOTS = {
    PRODUCT_PROMOTION: ["core_message", "target_reaction", "cta_goal", "hook_point", "story_direction", "product_name", "target_audience", "target_duration_sec", "face_plan", "upload_platforms"],
    REVIEW: ["core_message", "target_reaction", "cta_goal", "hook_point", "story_direction", "product_name", "target_audience", "target_duration_sec", "face_plan", "upload_platforms"],
    INFORMATION_TUTORIAL: ["core_message", "story_direction", "target_reaction", "cta_goal", "hook_point", "target_audience", "target_duration_sec", "face_plan", "upload_platforms"],
    DAILY_VLOG: ["hook_point", "story_direction", "core_message", "target_reaction", "cta_goal", "target_audience", "target_duration_sec", "face_plan", "upload_platforms"],
    PERSONAL_BRANDING: ["hook_point", "story_direction", "core_message", "target_reaction", "cta_goal", "target_audience", "target_duration_sec", "face_plan", "upload_platforms"],
    EVENT_PROMOTION: ["core_message", "target_reaction", "cta_goal", "hook_point", "story_direction", "product_name", "target_audience", "target_duration_sec", "face_plan", "upload_platforms"],
    ENTERTAINMENT: ["hook_point", "target_reaction", "story_direction", "cta_goal", "core_message", "target_audience", "target_duration_sec", "face_plan", "upload_platforms"],
}


def normalize_project_category(raw_category: Any, *, default: str = PRODUCT_PROMOTION) -> str:
    normalized = str(raw_category or "").strip().upper()
    if not normalized:
        return default
    return _CATEGORY_ALIASES.get(normalized, normalized)


def category_from_video_type_label(video_type: str, *, default: str = PRODUCT_PROMOTION) -> str:
    normalized = str(video_type or "").strip()
    if not normalized:
        return default
    return _VIDEO_TYPE_TO_CATEGORY.get(normalized, default)


def analysis_video_type_from_content_category(raw_category: str | None) -> str:
    normalized = str(raw_category or "").strip()
    if not normalized:
        return "UNCLASSIFIED"
    return _VIDEO_TYPE_TO_CATEGORY.get(normalized, "UNCLASSIFIED")


def video_type_label_from_category(raw_category: str | None) -> str:
    normalized = normalize_project_category(raw_category, default="")
    if not normalized:
        return "미분류"
    return _CATEGORY_LABELS.get(normalized, "미분류")


def planning_required_slots_for_category(raw_category: str | None, *, force_ready: bool) -> list[str]:
    if force_ready:
        return []
    category = normalize_project_category(raw_category)
    return list(_CATEGORY_REQUIRED_SLOTS.get(category, _CATEGORY_REQUIRED_SLOTS[PRODUCT_PROMOTION]))


def planning_priority_slots_for_category(raw_category: str | None, *, force_ready: bool) -> list[str]:
    if force_ready:
        return []
    category = normalize_project_category(raw_category)
    return list(_CATEGORY_PRIORITY_SLOTS.get(category, _CATEGORY_PRIORITY_SLOTS[PRODUCT_PROMOTION]))


def build_category_profile(raw_category: str | None) -> dict[str, Any]:
    category = normalize_project_category(raw_category)
    return {
        "category": category,
        "label": _CATEGORY_LABELS.get(category, "미분류"),
        "required_slots": list(_CATEGORY_REQUIRED_SLOTS.get(category, [])),
        "priority_slots": list(_CATEGORY_PRIORITY_SLOTS.get(category, [])),
        "qa_focus": list(_CATEGORY_QA_FOCUS.get(category, [])),
    }
