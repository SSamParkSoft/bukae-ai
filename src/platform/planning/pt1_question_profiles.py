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
    "hook_point",
    "story_direction",
    "core_message",
    "target_reaction",
    "cta_goal",
]

PRODUCT_PROMOTION_REFERENCE_AXES = [
    "product_fact",
    "hook",
    "story",
    "message",
    "reaction",
    "cta",
    "proof",
]

PRODUCT_PROMOTION_SLOT_AXIS_MAP = {
    "core_subject": "product_fact",
    "hook_point": "hook",
    "story_direction": "story",
    "core_message": "message",
    "target_reaction": "reaction",
    "cta_goal": "cta",
}

PRODUCT_PROMOTION_AXIS_SLOT_MAP = {
    "product_fact": "core_subject",
    "hook": "hook_point",
    "story": "story_direction",
    "message": "core_message",
    "reaction": "target_reaction",
    "cta": "cta_goal",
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
        "purpose": "레퍼런스의 전개 방식을 사용자 상품에 맞게 변환한다.",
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
        "title": "신뢰 근거",
        "purpose": "데모, 후기, 수치, 장면 등 믿을 이유를 확보한다.",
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


PRODUCT_PROMOTION_FALLBACK_QUESTIONS = [
    {
        "questionId": "q_core_subject",
        "slotKey": "core_subject",
        "questionAxis": "product_fact",
        "title": "홍보할 상품 구체화",
        "question": "홍보할 상품이나 서비스가 무엇인지 기획에 바로 쓸 수 있게 조금만 더 구체화해 주세요.",
        "referenceInsight": "레퍼런스는 대상을 막연히 말하지 않고, 시청자가 비교할 판단 기준을 바로 잡아줍니다.",
        "referenceApplication": "상품명, 기능, 차별점, 보여줄 근거를 받아 레퍼런스 구조를 실제 제품 중심으로 변환합니다.",
        "reasonWhyAsked": "상품의 구체 정보가 있어야 훅, 데모 장면, 신뢰 근거를 실제 제품에 맞게 쓸 수 있습니다.",
        "responseType": "form",
        "fields": [
            {
                "fieldKey": "product_name",
                "label": "상품명 / 모델명",
                "required": True,
                "placeholder": "예: 상품명, 서비스명, 메뉴명, 모델명",
                "inputType": "text",
            },
            {
                "fieldKey": "product_url",
                "label": "상품 URL",
                "required": False,
                "placeholder": "예: https://...",
                "inputType": "url",
            },
            {
                "fieldKey": "price_point",
                "label": "가격대 / 할인 정보",
                "required": False,
                "placeholder": "예: 1만원대, 런칭 특가, 무료 체험, 묶음 할인",
                "inputType": "text",
            },
            {
                "fieldKey": "target_customer",
                "label": "주요 타겟",
                "required": False,
                "placeholder": "예: 시간은 없지만 좋은 선택을 하고 싶은 직장인",
                "inputType": "text",
            },
            {
                "fieldKey": "key_features",
                "label": "핵심 기능",
                "required": True,
                "placeholder": "예: 주요 기능, 맛, 성분, 사용 방식, 제공 혜택",
                "inputType": "textarea",
            },
            {
                "fieldKey": "differentiator",
                "label": "경쟁 제품 대비 차별점",
                "required": True,
                "placeholder": "예: 더 빠름, 더 간편함, 가격 대비 좋음, 특정 상황에 강함",
                "inputType": "textarea",
            },
            {
                "fieldKey": "proof_material",
                "label": "보여줄 수 있는 근거 / 장면",
                "required": False,
                "placeholder": "예: 사용 전후, 실제 후기, 성분표, 시연 장면, 비교 장면",
                "inputType": "textarea",
            },
        ],
        "options": [],
        "allowCustom": False,
        "submitLabel": "상품 정보 반영",
        "required": True,
        "priority": 0,
    },
    {
        "questionId": "q_target_audience",
        "slotKey": "target_audience",
        "questionAxis": "audience",
        "title": "가장 먼저 설득할 시청자",
        "question": "이 레퍼런스처럼 반응을 만들려면, 이 상품을 가장 먼저 설득해야 할 사람은 누구인가요?",
        "referenceInsight": "레퍼런스는 특정 시청자의 기존 선택이나 습관을 바로 찌르면서 시선을 붙잡습니다.",
        "referenceApplication": "레퍼런스의 시청자 설정 방식을 상품홍보 타겟 세그먼트로 바꿉니다.",
        "reasonWhyAsked": "타겟이 좁아져야 훅, 문제 제기, CTA의 말투가 선명해집니다.",
        "options": [
            {
                "optionId": "a",
                "label": "이미 문제를 느끼고 대안을 찾는 사람",
                "value": "이미 문제를 느끼고 대안을 찾는 사람",
            },
            {
                "optionId": "b",
                "label": "필요성은 있지만 아직 구매를 망설이는 사람",
                "value": "필요성은 있지만 아직 구매를 망설이는 사람",
            },
            {
                "optionId": "c",
                "label": "기존 방식에 익숙하지만 불편을 겪는 사람",
                "value": "기존 방식에 익숙하지만 불편을 겪는 사람",
            },
            {"optionId": "d", "label": "선물이나 추천 대상을 찾는 사람", "value": "선물이나 추천 대상을 찾는 사람"},
        ],
        "allowCustom": True,
        "customPlaceholder": "예: 출근 전 준비 시간이 부족한 20대 직장인",
        "required": True,
        "priority": 1,
    },
    {
        "questionId": "q_hook_point",
        "slotKey": "hook_point",
        "questionAxis": "hook",
        "title": "초반 시선 고정 방향",
        "question": "이 레퍼런스처럼 초반 문제 제기로 붙잡으려면, 먼저 어떤 방향을 찌르는 게 좋을까요?",
        "referenceInsight": "레퍼런스는 잘못된 선택이나 오래된 습관을 먼저 지적해 이탈을 줄입니다.",
        "referenceApplication": "레퍼런스의 초반 정지 장치를 제품이 해결할 실제 불편으로 변환합니다.",
        "reasonWhyAsked": "이 답변은 첫 자막과 첫 멘트의 문제 제기 문장으로 바로 쓰입니다.",
        "responseType": "single_select_with_custom",
        "options": [
            {"optionId": "a", "label": "반복해서 겪는 불편을 먼저 찌르기", "value": "반복해서 겪는 불편을 먼저 찌르기"},
            {"optionId": "b", "label": "사용 전후 차이를 먼저 보여주기", "value": "사용 전후 차이를 먼저 보여주기"},
            {"optionId": "c", "label": "잘못된 선택이나 습관을 먼저 지적하기", "value": "잘못된 선택이나 습관을 먼저 지적하기"},
            {"optionId": "d", "label": "결과나 변화 장면을 먼저 보여주기", "value": "결과나 변화 장면을 먼저 보여주기"},
        ],
        "allowCustom": True,
        "customPlaceholder": "직접 입력: 이 상품에서 꼭 찌르고 싶은 불편이나 반전이 있다면 적어주세요.",
        "submitLabel": "후킹 소재 반영",
        "required": True,
        "priority": 2,
    },
    {
        "questionId": "q_story_direction",
        "slotKey": "story_direction",
        "questionAxis": "story",
        "title": "스토리 구조",
        "question": "이 레퍼런스 영상은 문제를 먼저 잡고 근거로 설득하는 흐름을 사용합니다. 사용자님 상품에는 어떤 전개 방식이 가장 맞을까요?",
        "referenceInsight": "레퍼런스는 결과, 문제, 근거, 행동 유도를 순서 있게 배치해 시청자가 끝까지 보게 만듭니다.",
        "referenceApplication": "레퍼런스의 스토리 전개 방식을 상품의 문제, 장점, 근거 순서로 바꿉니다.",
        "reasonWhyAsked": "이 답변은 Scene 1~4의 순서와 장면 역할을 결정합니다.",
        "options": [
            {"optionId": "a", "label": "결과 먼저 보여주기", "value": "결과 먼저"},
            {"optionId": "b", "label": "문제 제기 후 해결", "value": "문제 제기 후 해결"},
            {"optionId": "c", "label": "구매 전 체크포인트 제시", "value": "구매 전 체크포인트 제시"},
            {"optionId": "d", "label": "AI 추천", "value": "AI 추천"},
        ],
        "allowCustom": True,
        "customPlaceholder": "예: TOP2 실수 대신 구매 전 체크포인트 2가지",
        "required": True,
        "priority": 3,
    },
    {
        "questionId": "q_core_message",
        "slotKey": "core_message",
        "questionAxis": "message",
        "title": "핵심 메시지",
        "question": "이 레퍼런스 영상은 한 가지 판단 기준을 반복해 시청자에게 남깁니다. 사용자님 콘텐츠에서는 어떤 메시지를 가장 남기고 싶나요?",
        "referenceInsight": "레퍼런스는 핵심 판단 기준을 반복해 시청자가 한 가지 메시지를 기억하게 만듭니다.",
        "referenceApplication": "레퍼런스의 메시지 반복 구조를 제품의 핵심 변화나 장점으로 바꿉니다.",
        "reasonWhyAsked": "이 답변은 영상 중반의 데모와 반복 자막의 중심 메시지가 됩니다.",
        "options": [
            {"optionId": "a", "label": "바로 체감되는 편리함", "value": "바로 체감되는 편리함"},
            {"optionId": "b", "label": "기존 대안보다 확실한 성능 차이", "value": "기존 대안보다 확실한 성능 차이"},
            {"optionId": "c", "label": "가격 대비 높은 만족도", "value": "가격 대비 높은 만족도"},
            {"optionId": "d", "label": "일상에서 계속 쓰기 좋은 실용성", "value": "일상에서 계속 쓰기 좋은 실용성"},
        ],
        "allowCustom": True,
        "customPlaceholder": "예: 좁은 공간에서도 자동으로 청소되는 편리함",
        "required": True,
        "priority": 4,
    },
    {
        "questionId": "q_target_reaction",
        "slotKey": "target_reaction",
        "questionAxis": "reaction",
        "title": "원하는 시청자 반응",
        "question": "레퍼런스가 만든 반응 구조를 적용하면, 시청자가 어떤 반응을 하길 원하시나요?",
        "referenceInsight": "레퍼런스는 문제를 짚은 뒤 공감, 신뢰, 구매 욕구 같은 반응을 유도합니다.",
        "referenceApplication": "레퍼런스의 감정 반응 구조를 상품홍보의 설득 톤과 CTA 강도로 변환합니다.",
        "reasonWhyAsked": "이 답변은 훅의 강도, 중반 설득 톤, 마지막 CTA 문구를 정하는 기준이 됩니다.",
        "options": [
            {"optionId": "a", "label": "바로 사고 싶다", "value": "구매 욕구"},
            {"optionId": "b", "label": "이 제품은 믿을 만하다", "value": "신뢰"},
            {"optionId": "c", "label": "내 상황에 딱 맞다", "value": "공감"},
            {"optionId": "d", "label": "비교 기준을 저장하고 싶다", "value": "저장/비교 욕구"},
            {"optionId": "e", "label": "댓글로 더 물어보고 싶다", "value": "댓글 문의"},
        ],
        "allowCustom": True,
        "customPlaceholder": "예: 특가가 끝나기 전에 확인해야겠다는 느낌",
        "required": True,
        "priority": 5,
    },
    {
        "questionId": "q_cta_goal",
        "slotKey": "cta_goal",
        "questionAxis": "cta",
        "title": "마지막 행동 유도",
        "question": "레퍼런스의 마무리 구조를 상품홍보로 바꾸면, 마지막에 어떤 행동을 유도할까요?",
        "referenceInsight": "레퍼런스는 설명을 마친 뒤 추천 행동을 분명하게 닫는 구조를 사용합니다.",
        "referenceApplication": "레퍼런스의 반응 유도 구조를 상세페이지, 구매, 문의 같은 전환 행동으로 변환합니다.",
        "reasonWhyAsked": "CTA가 정해져야 마지막 멘트와 버튼형 문구를 정확히 만들 수 있습니다.",
        "options": [
            {"optionId": "a", "label": "제품 상세페이지 방문", "value": "제품 상세페이지 방문"},
            {"optionId": "b", "label": "가격/혜택 확인", "value": "가격/혜택 확인"},
            {"optionId": "c", "label": "상담 또는 문의", "value": "상담 또는 문의"},
            {"optionId": "d", "label": "저장 후 비교", "value": "저장 후 비교"},
        ],
        "allowCustom": True,
        "customPlaceholder": "예: 댓글로 키워드 남기기",
        "required": True,
        "priority": 6,
    },
    {
        "questionId": "q_proof_source",
        "slotKey": "proof_source",
        "questionAxis": "proof",
        "title": "믿게 만들 근거",
        "question": "레퍼런스처럼 말보다 화면으로 설득하려면, 이 상품의 어떤 근거를 보여줄 수 있나요?",
        "referenceInsight": "레퍼런스는 주장만 하지 않고 화면과 설명으로 판단 근거를 계속 보여줍니다.",
        "referenceApplication": "레퍼런스의 신뢰 형성 구조를 실제 사용 장면, 전후 비교, 리뷰, 수치 근거로 변환합니다.",
        "reasonWhyAsked": "이 답변은 중반 데모 컷, 자막 근거, 촬영가이드의 필수 장면으로 쓰입니다.",
        "options": [
            {"optionId": "a", "label": "실제 사용 장면", "value": "실제 사용 장면"},
            {"optionId": "b", "label": "후기나 리뷰 캡처", "value": "후기나 리뷰 캡처"},
            {"optionId": "c", "label": "수치/성능/스펙 근거", "value": "수치/성능/스펙 근거"},
            {"optionId": "d", "label": "전후 비교 자료", "value": "전후 비교 자료"},
        ],
        "allowCustom": True,
        "customPlaceholder": "예: 3일 사용 후 먼지통 변화 장면",
        "required": True,
        "priority": 7,
    },
]


def product_promotion_profile() -> dict[str, Any]:
    return {
        "category": "PRODUCT_PROMOTION",
        "required_slots": list(PRODUCT_PROMOTION_REQUIRED_SLOTS),
        "priority_slots": list(PRODUCT_PROMOTION_PRIORITY_SLOTS),
        "reference_axes": list(PRODUCT_PROMOTION_REFERENCE_AXES),
        "slot_axis_map": dict(PRODUCT_PROMOTION_SLOT_AXIS_MAP),
        "slot_rules": dict(PRODUCT_PROMOTION_SLOT_RULES),
        "fallback_questions": [dict(item) for item in PRODUCT_PROMOTION_FALLBACK_QUESTIONS],
    }
