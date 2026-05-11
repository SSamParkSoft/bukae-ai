from __future__ import annotations

from typing import Any

PRODUCT_PROMOTION_REQUIRED_SLOTS = [
    "core_subject",
    "hook_point",
    "story_direction",
    "core_message",
    "target_reaction",
    "cta_goal",
]

PRODUCT_PROMOTION_PRIORITY_SLOTS = [
    "core_subject",
    "target_audience",
    "hook_point",
    "story_direction",
    "core_message",
    "target_reaction",
    "proof_source",
    "cta_goal",
    "production_constraints",
]

PRODUCT_PROMOTION_PT1_COLLECTION_SLOTS = [
    "core_subject",
    "target_audience",
    "hook_point",
    "story_direction",
    "core_message",
    "target_reaction",
    "proof_source",
    "cta_goal",
    "production_constraints",
]

PRODUCT_PROMOTION_REFERENCE_AXES = [
    "product_fact",
    "audience",
    "hook",
    "story",
    "message",
    "reaction",
    "cta",
    "proof",
    "production",
]

PRODUCT_PROMOTION_SLOT_AXIS_MAP = {
    "core_subject": "product_fact",
    "target_audience": "audience",
    "hook_point": "hook",
    "story_direction": "story",
    "core_message": "message",
    "target_reaction": "reaction",
    "cta_goal": "cta",
    "proof_source": "proof",
    "production_constraints": "production",
}

PRODUCT_PROMOTION_AXIS_SLOT_MAP = {
    "product_fact": "core_subject",
    "audience": "target_audience",
    "hook": "hook_point",
    "story": "story_direction",
    "message": "core_message",
    "reaction": "target_reaction",
    "cta": "cta_goal",
    "proof": "proof_source",
    "production": "production_constraints",
}


PRODUCT_PROMOTION_SLOT_RULES: dict[str, dict[str, Any]] = {
    "core_subject": {
        "title": "홍보할 핵심 대상",
        "purpose": "영상의 주어를 명확히 한다.",
    },
    "target_audience": {
        "title": "타겟 시청자",
        "purpose": "누구의 문제를 찌르는 훅인지 좁힌다.",
    },
    "hook_point": {
        "title": "후킹 소재",
        "purpose": "초반 3초에서 무엇으로 시선을 잡을지 정한다.",
    },
    "story_direction": {
        "title": "스토리 구조",
        "purpose": "레퍼런스의 전개 방식을 사용자 홍보 대상에 맞게 변환한다.",
    },
    "core_message": {
        "title": "핵심 메시지",
        "purpose": "영상이 끝난 뒤 시청자에게 남길 인식을 정한다.",
    },
    "viewer_problem": {
        "title": "시청자 문제",
        "purpose": "초반 정지 훅에서 건드릴 불편이나 욕구를 정한다.",
    },
    "main_benefit": {
        "title": "핵심 장점",
        "purpose": "영상 전반에서 반복할 설득 메시지를 정한다.",
    },
    "target_reaction": {
        "title": "시청자 반응",
        "purpose": "시청자가 영상 후 느끼거나 행동하게 만들 반응을 정한다.",
    },
    "proof_source": {
        "title": "보여줄 증명 장면",
        "purpose": "데모, 후기, 수치, 비교 등 실제로 촬영하거나 제시할 증명 소재를 확보한다.",
    },
    "cta_goal": {
        "title": "CTA 목표",
        "purpose": "영상 마지막에 유도할 행동을 정한다.",
    },
    "benchmark_transfer_intent": {
        "title": "레퍼런스 적용 방식",
        "purpose": "벤치마킹 영상에서 가져올 구조와 피해야 할 복제를 구분한다.",
    },
    "production_constraints": {
        "title": "제작 제약",
        "purpose": "실제로 찍을 수 있는 컷과 소스를 확정한다.",
    },
}


def product_promotion_profile() -> dict[str, Any]:
    return {
        "category": "PRODUCT_PROMOTION",
        "required_slots": list(PRODUCT_PROMOTION_REQUIRED_SLOTS),
        "priority_slots": list(PRODUCT_PROMOTION_PRIORITY_SLOTS),
        "pt1_collection_slots": list(PRODUCT_PROMOTION_PT1_COLLECTION_SLOTS),
        "reference_axes": list(PRODUCT_PROMOTION_REFERENCE_AXES),
        "slot_axis_map": dict(PRODUCT_PROMOTION_SLOT_AXIS_MAP),
        "slot_rules": dict(PRODUCT_PROMOTION_SLOT_RULES),
    }
