"""
Audio Engine: Voice Type Classifier (Rule-based Heuristic)
=========================================================
STT 분석 결과(CPS, 세그먼트 정보, 침묵 비율 등)를 기반으로
음성 트랙이 어떤 유형인지를 규칙 기반으로 판별합니다.

[판별 대상 3가지]
1. tts        - TTS(Text-to-Speech) 합성음 나레이션
               특징: 세그먼트가 짧고 균일함, 발화 사이 간격이 거의 없음, 언어 확률 극도로 높음
2. human_voice - 실제 발화자(퍼블리셔/크리에이터)의 목소리
               특징: 세그먼트 길이가 다양하고 불규칙, 침묵이 자연스럽게 섞임
3. bgm_only    - 배경음악만 있고 발화가 거의 없는 영상
               특징: CPS가 0이거나 극도로 낮음, silence_ratio가 매우 높음

[비즈니스 요구사항]
- TTS임을 알면 "직접 목소리가 들어가나요?" 질문을 생략할 수 있어 인터뷰 효율이 높아짐.
- BGM+무발화라면 나레이션 스타일 질문이 필수로 요구됨.

[기술 특이사항]
- 외부 라이브러리 추가 없이 STT/VAD 결과만으로 동작합니다.
- 각 판별 근거를 reason 문자열로 로그에 남겨 디버깅을 돕습니다.
"""
from typing import List, Dict, Any

from src.utils.runtime_logger import logger


# TTS 판별에 필요한 기준값 상수 (튜닝 가능)
_TTS_MAX_AVG_SEGMENT_SEC = 2.0     # TTS 세그먼트 평균 최대 길이(초): 이보다 짧으면 TTS 가능
_TTS_MAX_STDDEV_SEC = 0.6           # TTS 세그먼트 표준편차 최대치: 이보다 작으면 TTS 가능 (균일성)
_TTS_MAX_SILENCE_RATIO = 0.25       # TTS 침묵 비율 최대치: 이보다 낮으면 TTS 가능 (거의 쉬지 않음)
_TTS_MIN_LANG_PROB = 0.96           # TTS 언어 인식 최소 확률: 이보다 높으면 TTS 가능 (정확한 발음)
_BGM_MIN_SILENCE_RATIO = 0.75       # 무발화 BGM 기준: 침묵 비율이 이보다 높으면 BGM 전용
_BGM_MAX_CPS = 0.5                  # 무발화 BGM 기준: CPS가 이보다 낮아야 BGM 전용


def classify_voice_type(
    silence_ratio: float,
    cps: float,
    segments: List[Dict[str, Any]],
    avg_segment_duration_sec: float,
    language_probability: float,
) -> Dict[str, Any]:
    """
    STT/VAD 분석 결과를 입력받아 음성 유형을 Rule-based로 판별합니다.

    :param silence_ratio: 전체 영상 중 침묵 비율 (0.0 ~ 1.0)
    :param cps: 초당 발화 글자 수 (Characters Per Second)
    :param segments: STT 세그먼트 리스트 (start, end, text)
    :param avg_segment_duration_sec: 평균 STT 세그먼트 발화 지속 시간 (초)
    :param language_probability: Whisper 언어 감지 확률 (0.0 ~ 1.0)
    :return: voice_type, confidence, reason을 포함한 딕셔너리
    """
    # 1단계: BGM 전용(무발화) 판별 — CPS가 거의 없고 침묵 비율이 압도적으로 높을 때
    if cps <= _BGM_MAX_CPS and silence_ratio >= _BGM_MIN_SILENCE_RATIO:
        reason = (
            f"CPS={cps} (기준≤{_BGM_MAX_CPS}), "
            f"silence_ratio={silence_ratio:.2f} (기준≥{_BGM_MIN_SILENCE_RATIO}) "
            "→ 발화가 거의 없는 BGM 전용 영상으로 판별"
        )
        logger.info(f"[VoiceClassifier] bgm_only 판별: {reason}")
        return {"voice_type": "bgm_only", "confidence": 0.90, "reason": reason}

    # 2단계: TTS 판별 — 4가지 조건 중 2개 이상 충족 시 TTS로 분류
    if cps > 0 and segments:
        # TTS 조건 평가 리스트
        tts_signals: List[str] = []

        # 조건 A: 평균 세그먼트 길이가 짧음 (TTS는 짧은 단위로 끊어냄)
        if avg_segment_duration_sec < _TTS_MAX_AVG_SEGMENT_SEC:
            tts_signals.append(
                f"avg_seg={avg_segment_duration_sec:.2f}초 < {_TTS_MAX_AVG_SEGMENT_SEC}초 (짧은 세그먼트)"
            )

        # 조건 B: 세그먼트 길이의 표준편차가 낮음 (TTS는 리듬이 기계처럼 균일함)
        if len(segments) >= 3:
            durations = [s["end"] - s["start"] for s in segments]
            mean_dur = sum(durations) / len(durations)
            variance = sum((d - mean_dur) ** 2 for d in durations) / len(durations)
            stddev = variance ** 0.5
            if stddev < _TTS_MAX_STDDEV_SEC:
                tts_signals.append(
                    f"stddev={stddev:.3f}초 < {_TTS_MAX_STDDEV_SEC}초 (균일한 리듬)"
                )

        # 조건 C: 침묵 비율이 매우 낮음 (TTS는 거의 끊임없이 발화함)
        if silence_ratio < _TTS_MAX_SILENCE_RATIO:
            tts_signals.append(
                f"silence={silence_ratio:.2f} < {_TTS_MAX_SILENCE_RATIO} (거의 무호흡 발화)"
            )

        # 조건 D: 언어 감지 확률이 극도로 높음 (TTS는 발음이 완벽해 모델이 확신함)
        if language_probability >= _TTS_MIN_LANG_PROB:
            tts_signals.append(
                f"lang_prob={language_probability:.3f} ≥ {_TTS_MIN_LANG_PROB} (완벽한 발음 정확도)"
            )

        # 2개 이상 조건 충족 시 TTS로 판별
        if len(tts_signals) >= 2:
            confidence = min(0.95, 0.6 + len(tts_signals) * 0.1)  # 최대 0.95로 캡
            reason = f"TTS 판별 조건 {len(tts_signals)}개 충족: {' | '.join(tts_signals)}"
            logger.info(f"[VoiceClassifier] tts 판별: {reason}")
            return {"voice_type": "tts", "confidence": round(confidence, 2), "reason": reason}

    # 3단계: 위 조건 불충족 → 인간 목소리로 판별
    reason = (
        f"TTS/BGM 조건 미충족 → 인간 목소리로 추정 "
        f"(CPS={cps}, silence={silence_ratio:.2f}, avg_seg={avg_segment_duration_sec:.2f}초)"
    )
    logger.info(f"[VoiceClassifier] human_voice 판별: {reason}")
    return {"voice_type": "human_voice", "confidence": 0.75, "reason": reason}
