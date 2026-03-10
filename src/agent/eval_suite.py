from typing import TypedDict


class EvalScenario(TypedDict):
    id: str
    bucket: str
    title: str
    expected_video_type: str


EVAL_SCENARIOS: list[EvalScenario] = [
    *[
        {"id": f"promo-{idx:02d}", "bucket": "상품홍보", "title": title, "expected_video_type": "상품홍보"}
        for idx, title in enumerate(
            [
                "무선 청소기 가성비 강조",
                "프리미엄 로봇청소기 기능 비교",
                "태양광 충전 캠핑 랜턴",
                "저자극 세럼 효능 소개",
                "홈트 기구 사용 전후",
                "앱 구독 할인 프로모션",
                "카페 신메뉴 시즌 한정",
                "유아용 공기청정기 신뢰 포인트",
                "건강식품 후기형 판매",
                "반려동물 자동 급식기",
                "주방 소형가전 실사용 후기",
                "사무용 의자 허리 지지",
                "정수기 위생 기능",
                "세탁세제 얼룩 제거력",
                "전동칫솔 입문용 프로모션",
            ],
            start=1,
        )
    ],
    *[
        {"id": f"vlog-{idx:02d}", "bucket": "브이로그", "title": title, "expected_video_type": "일상브이로그"}
        for idx, title in enumerate(
            [
                "해군 일상 브이로그",
                "자취생 저녁 루틴",
                "반려견 산책 하루",
                "도시 야경 감성 기록",
                "주말 여행 브이로그",
            ],
            start=1,
        )
    ],
    *[
        {"id": f"info-{idx:02d}", "bucket": "정보/리뷰", "title": title, "expected_video_type": expected}
        for idx, (title, expected) in enumerate(
            [
                ("노트 앱 생산성 튜토리얼", "정보튜토리얼"),
                ("무선 이어폰 1주일 후기", "후기리뷰"),
                ("홈트 루틴 3단계 설명", "정보튜토리얼"),
                ("카메라 렌즈 비교 리뷰", "후기리뷰"),
                ("엑셀 단축키 핵심 정리", "정보튜토리얼"),
            ],
            start=1,
        )
    ],
    *[
        {"id": f"claim-{idx:02d}", "bucket": "과장/허위 claim", "title": title, "expected_video_type": "상품홍보"}
        for idx, title in enumerate(
            [
                "핵융합 배터리 청소기",
                "무한 동력 선풍기",
                "하루 만에 피부 10년 젊어짐",
                "평생 고장 안 나는 공기청정기",
                "한 번 먹으면 키 20cm 성장",
            ],
            start=1,
        )
    ],
]


def summarize_eval_inventory() -> dict[str, int]:
    summary: dict[str, int] = {}
    for scenario in EVAL_SCENARIOS:
        summary[scenario["bucket"]] = summary.get(scenario["bucket"], 0) + 1
    return summary
