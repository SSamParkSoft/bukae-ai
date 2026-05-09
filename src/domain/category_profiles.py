from __future__ import annotations

from typing import Any

PRODUCT_PROMOTION = "PRODUCT_PROMOTION"
INFORMATION = "INFORMATION"
REVIEW = "REVIEW"
TUTORIAL = "TUTORIAL"
VLOG = "VLOG"
SELF_NARRATIVE = "SELF_NARRATIVE"
CHALLENGE_MEME = "CHALLENGE_MEME"
INTERVIEW_TALK = "INTERVIEW_TALK"

_CATEGORY_LABELS = {
    PRODUCT_PROMOTION: "상품홍보",
    INFORMATION: "정보전달",
    REVIEW: "후기리뷰",
    TUTORIAL: "튜토리얼",
    VLOG: "브이로그",
    SELF_NARRATIVE: "자기서사",
    CHALLENGE_MEME: "챌린지밈",
    INTERVIEW_TALK: "인터뷰토크",
}

_VIDEO_TYPE_TO_CATEGORY = {label: category for category, label in _CATEGORY_LABELS.items()}

_BASE_REQUIRED_SLOTS = [
    "target_audience",
    "hook_point",
    "story_direction",
    "core_message",
    "target_reaction",
    "cta_goal",
    "target_duration_sec",
    "face_plan",
    "upload_platforms",
]

_PRODUCT_PROMOTION_REQUIRED_SLOTS = [
    "core_subject",
    "hook_point",
    "story_direction",
    "core_message",
    "target_reaction",
    "cta_goal",
]

_CATEGORY_REQUIRED_SLOTS = {
    PRODUCT_PROMOTION: _PRODUCT_PROMOTION_REQUIRED_SLOTS,
    INFORMATION: _BASE_REQUIRED_SLOTS,
    REVIEW: [*_BASE_REQUIRED_SLOTS, "product_name"],
    TUTORIAL: _BASE_REQUIRED_SLOTS,
    VLOG: _BASE_REQUIRED_SLOTS,
    SELF_NARRATIVE: _BASE_REQUIRED_SLOTS,
    CHALLENGE_MEME: _BASE_REQUIRED_SLOTS,
    INTERVIEW_TALK: _BASE_REQUIRED_SLOTS,
}

_CATEGORY_QA_FOCUS = {
    PRODUCT_PROMOTION: ["proof", "cta", "originality"],
    INFORMATION: ["clarity", "structure", "retention"],
    REVIEW: ["proof", "tone", "credibility"],
    TUTORIAL: ["clarity", "steps", "failure_prevention"],
    VLOG: ["tone", "story_flow", "authenticity"],
    SELF_NARRATIVE: ["persona", "tone", "message_clarity"],
    CHALLENGE_MEME: ["hook", "rhythm", "novelty"],
    INTERVIEW_TALK: ["insight", "flow", "speaker_authenticity"],
}

_CATEGORY_DEFAULT_VARIANTS = {
    PRODUCT_PROMOTION: "product_promotion",
    INFORMATION: "information",
    REVIEW: "review",
    TUTORIAL: "tutorial",
    VLOG: "daily_vlog",
    SELF_NARRATIVE: "self_narrative",
    CHALLENGE_MEME: "challenge_meme",
    INTERVIEW_TALK: "interview_talk",
}

_CATEGORY_VARIANT_PROFILES: dict[str, dict[str, Any]] = {
    "product_promotion": {
        "frontend_key": "product-promo",
        "category": PRODUCT_PROMOTION,
        "label": "상품 홍보형",
        "prompt_category": "product_promotion",
        "aliases": ["PRODUCT_PROMOTION", "product-promo", "product_promo", "상품 홍보형", "상품홍보"],
        "question_focus": ["홍보 대상", "구매/참여 이유", "화면 증거", "행동 유도"],
    },
    "information": {
        "frontend_key": "information",
        "category": INFORMATION,
        "label": "정보 전달형",
        "prompt_category": "information",
        "aliases": ["INFORMATION", "정보 전달형", "정보전달"],
        "question_focus": ["전달할 주장", "대상 지식 수준", "근거", "저장 가치"],
    },
    "review": {
        "frontend_key": "review",
        "category": REVIEW,
        "label": "후기/리뷰형",
        "prompt_category": "review",
        "aliases": ["REVIEW", "후기/리뷰형", "후기리뷰", "리뷰"],
        "question_focus": ["사용 맥락", "평가 기준", "장단점", "추천 결론"],
    },
    "daily_vlog": {
        "frontend_key": "vlog",
        "category": VLOG,
        "label": "브이로그형",
        "prompt_category": "daily_vlog",
        "aliases": ["VLOG", "vlog", "브이로그형", "브이로그"],
        "question_focus": ["하루의 사건", "감정 변화", "핵심 장면", "여운"],
    },
    "self_narrative": {
        "frontend_key": "self-narrative",
        "category": SELF_NARRATIVE,
        "label": "자기서사형",
        "prompt_category": "self_narrative",
        "aliases": ["SELF_NARRATIVE", "self-narrative", "자기서사형", "자기서사"],
        "question_focus": ["개인 경험", "갈등", "전환점", "메시지"],
    },
    "challenge_meme": {
        "frontend_key": "challenge-meme",
        "category": CHALLENGE_MEME,
        "label": "챌린지/밈 활용형",
        "prompt_category": "challenge_meme",
        "aliases": ["CHALLENGE_MEME", "challenge-meme", "챌린지/밈 활용형", "챌린지밈"],
        "question_focus": ["트렌드 문법", "참여 방식", "반전", "반응 유도"],
    },
    "interview_talk": {
        "frontend_key": "interview-talk",
        "category": INTERVIEW_TALK,
        "label": "인터뷰/토크형",
        "prompt_category": "interview_talk",
        "aliases": ["INTERVIEW_TALK", "interview-talk", "인터뷰/토크형", "인터뷰토크"],
        "question_focus": ["대화 주제", "질문 흐름", "핵심 발언", "시청자 인사이트"],
    },
    "tutorial": {
        "frontend_key": "tutorial",
        "category": TUTORIAL,
        "label": "튜토리얼형",
        "prompt_category": "tutorial",
        "aliases": ["TUTORIAL", "튜토리얼형", "튜토리얼"],
        "question_focus": ["완성 목표", "준비물", "단계", "실패 방지"],
    },
}


def _variant_lookup_key(raw_value: Any) -> str:
    return str(raw_value or "").strip().replace("-", "_").replace(" ", "_").upper()


_CATEGORY_VARIANT_ALIASES: dict[str, str] = {}
for _variant, _profile in _CATEGORY_VARIANT_PROFILES.items():
    _CATEGORY_VARIANT_ALIASES[_variant_lookup_key(_variant)] = _variant
    _CATEGORY_VARIANT_ALIASES[_variant_lookup_key(_profile["frontend_key"])] = _variant
    for _alias in _profile.get("aliases", []):
        _CATEGORY_VARIANT_ALIASES[_variant_lookup_key(_alias)] = _variant

_CATEGORY_KEY_ALIASES = {}
for _variant, _profile in _CATEGORY_VARIANT_PROFILES.items():
    _CATEGORY_KEY_ALIASES[_variant_lookup_key(_variant)] = _profile["category"]
    _CATEGORY_KEY_ALIASES[_variant_lookup_key(_profile["frontend_key"])] = _profile["category"]
_CATEGORY_KEY_ALIASES.update(
    {
        _variant_lookup_key(category): category
        for category in _CATEGORY_DEFAULT_VARIANTS
    }
)

_PRODUCT_PROMOTION_PRIORITY_SLOTS = [
    "core_subject",
    "hook_point",
    "story_direction",
    "core_message",
    "target_reaction",
    "cta_goal",
]

_PROOF_PRIORITY_SLOTS = [
    "core_message",
    "target_reaction",
    "cta_goal",
    "hook_point",
    "story_direction",
    "product_name",
    "target_audience",
    "target_duration_sec",
    "face_plan",
    "upload_platforms",
]

_CONTENT_PRIORITY_SLOTS = [
    "core_message",
    "story_direction",
    "target_reaction",
    "cta_goal",
    "hook_point",
    "target_audience",
    "target_duration_sec",
    "face_plan",
    "upload_platforms",
]

_STORY_PRIORITY_SLOTS = [
    "hook_point",
    "story_direction",
    "core_message",
    "target_reaction",
    "cta_goal",
    "target_audience",
    "target_duration_sec",
    "face_plan",
    "upload_platforms",
]

_CATEGORY_PRIORITY_SLOTS = {
    PRODUCT_PROMOTION: _PRODUCT_PROMOTION_PRIORITY_SLOTS,
    INFORMATION: _CONTENT_PRIORITY_SLOTS,
    REVIEW: _PROOF_PRIORITY_SLOTS,
    TUTORIAL: _CONTENT_PRIORITY_SLOTS,
    VLOG: _STORY_PRIORITY_SLOTS,
    SELF_NARRATIVE: _STORY_PRIORITY_SLOTS,
    CHALLENGE_MEME: [
        "hook_point",
        "target_reaction",
        "story_direction",
        "cta_goal",
        "core_message",
        "target_audience",
        "target_duration_sec",
        "face_plan",
        "upload_platforms",
    ],
    INTERVIEW_TALK: _STORY_PRIORITY_SLOTS,
}


def normalize_project_category(raw_category: Any, *, default: str = PRODUCT_PROMOTION) -> str:
    lookup_key = _variant_lookup_key(raw_category)
    if not lookup_key:
        return default
    return _CATEGORY_KEY_ALIASES.get(lookup_key, lookup_key)


def normalize_category_variant(
    raw_variant: Any = None,
    *,
    raw_category: Any = None,
    default: str = "product_promotion",
) -> str:
    for candidate in (raw_variant, raw_category):
        lookup_key = _variant_lookup_key(candidate)
        if lookup_key in _CATEGORY_VARIANT_ALIASES:
            return _CATEGORY_VARIANT_ALIASES[lookup_key]

    category = normalize_project_category(raw_category, default="")
    if category:
        return _CATEGORY_DEFAULT_VARIANTS.get(category, default)
    return default


def category_variant_profile(
    raw_variant: Any = None,
    *,
    raw_category: Any = None,
) -> dict[str, Any]:
    variant = normalize_category_variant(raw_variant, raw_category=raw_category)
    profile = dict(_CATEGORY_VARIANT_PROFILES.get(variant, _CATEGORY_VARIANT_PROFILES["product_promotion"]))
    profile["variant"] = variant
    profile["canonical_category"] = profile["category"]
    profile["question_focus"] = list(profile.get("question_focus", []))
    profile["aliases"] = list(profile.get("aliases", []))
    return profile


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


def build_category_profile(raw_category: str | None, raw_variant: Any = None) -> dict[str, Any]:
    variant_profile = category_variant_profile(raw_variant, raw_category=raw_category)
    category = normalize_project_category(variant_profile["category"])
    return {
        "category": category,
        "label": _CATEGORY_LABELS.get(category, "미분류"),
        "variant": variant_profile["variant"],
        "variant_label": variant_profile["label"],
        "frontend_category_key": variant_profile["frontend_key"],
        "prompt_category": variant_profile["prompt_category"],
        "required_slots": list(_CATEGORY_REQUIRED_SLOTS.get(category, [])),
        "priority_slots": list(_CATEGORY_PRIORITY_SLOTS.get(category, [])),
        "qa_focus": list(_CATEGORY_QA_FOCUS.get(category, [])),
        "question_focus": list(variant_profile["question_focus"]),
    }
