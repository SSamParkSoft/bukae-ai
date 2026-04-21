"""
Vision+NLP Engine: Content Category Classifier (Keyword-based)
==============================================================
STT 대사 텍스트(transcript_preview)와 OCR로 읽은 화면 텍스트를 종합하여
영상의 콘텐츠 카테고리를 자동으로 분류합니다.

[분류 카테고리]
게임 / 음식·먹방 / 스포츠·운동 / 여행·일상 / 상품홍보 / 뷰티·패션 / 교육·정보 / 콘서트·공연 / 미분류

[비즈니스 요구사항]
- 유저가 아무 정보도 입력하지 않아도 LLM이 영상 소재를 인식할 수 있게 해줌.
- 기존 video_type 분류(7종) 보다 더 구체적인 서브 카테고리 정보를 Skeleton에 추가.
- 예) 롤(LoL) 영상 → content_category="게임" → Gemini가 video_type="엔터테인먼트" 도출.

[기술 특이사항]
- 외부 라이브러리 추가 없이 순수 Python으로 동작합니다.
- 키워드는 대소문자 무관 검색 (lower() 처리).
- 신뢰도(confidence)는 매칭된 키워드 수에 비례해 계산합니다.
"""
import re
from typing import List, Dict, Any, Tuple, Optional

from src.utils.runtime_logger import logger


# ---------------------------------------------------------------------------
# 카테고리별 키워드 사전
# 정확도 향상을 위해 단독 등장 시에도 유의미한 고유 키워드를 우선 배치합니다.
# 튜닝 포인트: 신규 카테고리 추가 or 기존 리스트 확장만 하면 됩니다.
# ---------------------------------------------------------------------------
_CATEGORY_KEYWORDS: List[Tuple[str, List[str]]] = [
    # 게임 카테고리 — LOL, 배그, 발로란트, 오버워치 등의 용어 포함
    ("게임", [
        "정글", "솔랭", "솔큐", "갱킹", "갱", "딜", "탱킹", "힐", "오더",
        "바론", "드래곤", "용", "나시", "타워", "미드", "서폿", "원딜",
        "cs", "킬뎃", "킬", "데스", "어시", "스택", "스킬", "쿨타임",
        "맵핵", "포지셔닝", "이니시", "궁", "플레이어", "챔피언", "소환사",
        "배그", "발로", "오버워치", "스크림", "클러치", "에임", "헤드샷",
        "게임", "gaming", "gameplay", "game",
    ]),
    # 음식·먹방 카테고리
    ("음식·먹방", [
        "먹방", "맛집", "레시피", "재료", "한입", "소스", "굽기", "조림",
        "볶음", "찌개", "국밥", "라멘", "스테이크", "파스타", "초밥",
        "카페", "디저트", "케이크", "빵", "커피", "라떼", "맛있", "맛없",
        "식당", "리뷰", "후기", "메뉴", "주문", "요리", "cooking", "food",
    ]),
    # 스포츠·운동 카테고리
    ("스포츠·운동", [
        "헬스", "운동", "다이어트", "체중", "근육", "세트", "반복",
        "벤치프레스", "스쿼트", "데드리프트", "풀업", "런닝", "달리기",
        "수영", "클라이밍", "필라테스", "요가", "pt", "퍼스널트레이닝",
        "살", "체지방", "몸무게", "workout", "fitness", "gym",
    ]),
    # 여행·일상 카테고리
    ("여행·일상", [
        "여행", "해외", "국내", "관광", "숙소", "호텔", "펜션", "풍경",
        "일상", "브이로그", "vlog", "하루", "일기", "일과", "루틴",
        "반려동물", "강아지", "고양이", "pet", "아이", "가족",
    ]),
    # 상품홍보 카테고리
    ("상품홍보", [
        "제품", "상품", "할인", "특가", "구매", "쇼핑", "스펙",
        "사용법", "언박싱", "unboxing", "리뷰", "비교", "추천",
        "링크", "구매링크", "쿠폰", "이벤트", "아이템",
    ]),
    # 뷰티·패션 카테고리
    ("뷰티·패션", [
        "메이크업", "스킨케어", "화장품", "립", "파운데이션", "선크림",
        "패션", "ootd", "코디", "옷", "브랜드", "아우터", "니트",
        "hair", "헤어", "네일", "beauty", "makeup", "fashion",
    ]),
    # 교육·정보 카테고리
    ("교육·정보", [
        "공부", "시험", "학습", "강의", "강좌", "예습", "복습",
        "영어", "수학", "과학", "역사", "취업", "면접", "이력서",
        "투자", "주식", "부동산", "경제", "재테크", "정보", "방법",
        "튜토리얼", "tutorial", "how to", "팁", "tip",
    ]),
    # 콘서트·공연 카테고리
    ("콘서트·공연", [
        "콘서트", "공연", "무대", "라이브", "생공연", "밴드", "가수",
        "보컬", "댄서", "댄스", "춤", "떼창", "앵콜", "관객",
        "페스티벌", "stage", "concert", "performance", "live", "festival",
    ]),
]

_CLIP_SCORE_MULTIPLIER = 2.5


def classify_content_category(
    transcript_preview: str = "",
    ocr_texts: Optional[List[str]] = None,
    clip_category: str = "미분류",
    clip_confidence: float = 0.0,
) -> Dict[str, Any]:
    """
    STT 대사 미리보기(transcript_preview)와 OCR 텍스트를 종합하여
    콘텐츠 카테고리를 자동 분류합니다.

    :param transcript_preview: STT로 추출된 대사 요약 (최대 500자)
    :param ocr_texts: OCR 엔진이 화면에서 읽어낸 텍스트 리스트
    :param clip_category: CLIP이 추론한 카테고리 라벨
    :param clip_confidence: CLIP 카테고리 신뢰도 (0.0 ~ 1.0)
    :return: content_category, detected_keywords, category_confidence 딕셔너리
    """
    if ocr_texts is None:
        ocr_texts = []

    # 비교 대상 전체 텍스트 (STT + OCR) 소문자 통합
    combined_text = (transcript_preview + " " + " ".join(ocr_texts)).lower()

    if not combined_text.strip():
        logger.info("[ContentClassifier] 입력 텍스트 없음 → 미분류 반환")
        return {
            "content_category": "미분류",
            "detected_keywords": [],
            "category_confidence": 0.0,
        }

    # 카테고리별 키워드 매칭 점수 계산
    best_category = "미분류"
    best_score = 0.0
    best_matched_keywords: List[str] = []
    best_transcript_keywords: List[str] = []
    best_ocr_keywords: List[str] = []
    best_clip_boost = 0.0

    transcript_text = transcript_preview.lower()
    ocr_text = " ".join(ocr_texts).lower()

    clip_to_category = {
        "게임": "게임",
        "음식·먹방": "음식·먹방",
        "스포츠·운동": "스포츠·운동",
        "여행·일상": "여행·일상",
        "상품홍보": "상품홍보",
        "뷰티·패션": "뷰티·패션",
        "교육·정보": "교육·정보",
        "콘서트·공연": "콘서트·공연",
    }
    normalized_clip_category = clip_to_category.get(clip_category, "미분류")
    clip_confidence = max(0.0, min(float(clip_confidence), 1.0))

    for category, keywords in _CATEGORY_KEYWORDS:
        matched: List[str] = []
        transcript_matches: List[str] = []
        ocr_matches: List[str] = []
        for keyword in keywords:
            if _keyword_matches(keyword, combined_text):
                matched.append(keyword)
            if _keyword_matches(keyword, transcript_text):
                transcript_matches.append(keyword)
            if _keyword_matches(keyword, ocr_text):
                ocr_matches.append(keyword)

        # 매칭 점수: 고유 키워드 매칭 수 기준
        score = float(len(matched))
        clip_boost = 0.0
        if normalized_clip_category == category:
            # High-confidence CLIP should beat weak generic keywords such as "추천/링크".
            clip_boost = round(clip_confidence * _CLIP_SCORE_MULTIPLIER, 4)
            score += clip_boost

        if score > best_score:
            best_score = score
            best_category = category
            best_matched_keywords = matched
            best_transcript_keywords = transcript_matches
            best_ocr_keywords = ocr_matches
            best_clip_boost = clip_boost

    # 최소 1개 이상 키워드가 매칭된 경우에만 카테고리 확정
    # 0개 매칭 시 "미분류" 유지
    if best_score == 0:
        logger.info("[ContentClassifier] 매칭되는 키워드 없음 → 미분류 반환")
        return {
            "content_category": "미분류",
            "detected_keywords": [],
            "category_confidence": 0.0,
            "matched_transcript_keywords": [],
            "matched_ocr_keywords": [],
            "signal_sources": [],
            "clip_category": normalized_clip_category,
            "clip_confidence": clip_confidence,
            "clip_boost": 0.0,
        }

    # 신뢰도: 매칭 키워드 수에 비례해 로그 스케일로 계산 (최대 0.95 캡)
    # 1개 → 0.55, 3개 → 0.75, 5개 → 0.85, 10개 → 0.95
    confidence = min(0.95, 0.5 + best_score * 0.05)

    logger.info(
        f"[ContentClassifier] 카테고리 분류 완료 → '{best_category}' "
        f"(매칭 점수 {best_score:.2f}, clip_boost={best_clip_boost:.2f}, "
        f"키워드: {best_matched_keywords[:5]}..., 신뢰도: {confidence:.2f})"
    )

    return {
        "content_category": best_category,
        "detected_keywords": best_matched_keywords,
        "category_confidence": round(confidence, 2),
        "matched_transcript_keywords": best_transcript_keywords,
        "matched_ocr_keywords": best_ocr_keywords,
        "signal_sources": [
            source for source, keywords in (
                ("transcript", best_transcript_keywords),
                ("ocr", best_ocr_keywords),
                ("clip", [normalized_clip_category] if best_clip_boost > 0 else []),
            )
            if keywords
        ],
        "clip_category": normalized_clip_category,
        "raw_clip_category": clip_category,
        "clip_confidence": clip_confidence,
        "clip_boost": round(best_clip_boost, 4),
    }


def _keyword_matches(keyword: str, text: str) -> bool:
    keyword_lower = keyword.lower().strip()
    if not keyword_lower or not text:
        return False
    if _is_short_ascii_keyword(keyword_lower):
        pattern = rf"(?<![a-z0-9]){re.escape(keyword_lower)}(?![a-z0-9])"
        return re.search(pattern, text) is not None
    return keyword_lower in text


def _is_short_ascii_keyword(keyword: str) -> bool:
    return len(keyword) <= 2 and keyword.isascii() and keyword.isalpha()
