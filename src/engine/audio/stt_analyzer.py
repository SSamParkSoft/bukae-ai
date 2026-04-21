"""
Audio Engine: STT Analyzer (Faster-Whisper)
===========================================
CTranslate2 기반의 고속 STT 엔진 `faster-whisper`를 활용하여
영상/오디오의 대사를 추출하고 "초당 발화 글자 수(CPS)" 지표를 계산합니다.

[비즈니스 요구사항]
- 숏폼 영상의 시청 유지율(Retention)을 결정짓는 '말하기 속도(Tempo)' 측정.
- 빠른 발화 속도는 시청자의 몰입을 높이므로 이를 Number(Float) 형태로 도출.

[기술 스펙]
- Model: "base" (메모리 부족 시 "tiny", 정확도 필요 시 "small" 전환)
- VRAM 제한: compute_type="float16" (또는 int8) 적용.
"""
import os
import time
from typing import Dict, Any, List

from faster_whisper import WhisperModel
from src.utils.runtime_logger import logger

# 싱글톤 모델 캐싱 관리: 하나의 Ray 워커에서는 한 번만 메모리에 올리도록 함.
_whisper_model = None

def _get_whisper_model() -> WhisperModel:
    global _whisper_model
    if _whisper_model is None:
        logger.info("[STTAnalyzer] Faster-Whisper 'large-v3-turbo' 모델 VRAM 적재 중... (FP16)")
        # float16 연산을 통해 RTX 2080 Ti(11GB) 환경에서 OOM 없이 최고 품질(large) 추론.
        _whisper_model = WhisperModel("large-v3-turbo", device="cuda", compute_type="float16")
    return _whisper_model


def preload_whisper_model() -> None:
    _get_whisper_model()

def analyze_speech(audio_path: str) -> Dict[str, Any]:
    """
    주어진 오디오 파일(.mp4, .wav 등)에서 대사를 추출하고 CPS(Characters Per Second) 지표를 계산합니다.
    
    :param audio_path: 추출 대상 미디어 파일의 절대 경로
    :return: 전사된 대그먼트 정보 및 CPS 수치 포함 딕셔너리
    """
    if not os.path.exists(audio_path):
        raise FileNotFoundError(f"[STTAnalyzer] 대화 분석 대상 파일을 찾을 수 없습니다: {audio_path}")

    model = _get_whisper_model()
    
    logger.info(f"[STTAnalyzer] 동영상/오디오 STT 전사 및 타임스탬프 분석 시작 -> {audio_path}")
    start_time = time.time()
    
    try:
        # 워드타임스탬프는 성능을 위해 OFF. 문장 단위(segment)로만 획득.
        segments, info = model.transcribe(audio_path, beam_size=5, word_timestamps=False, language="ko")
        
        logger.info(f"[STTAnalyzer] 언어 감지: {info.language} (확률: {info.language_probability:.2f})")

        total_characters = 0
        total_speech_duration = 0.0
        segment_results: List[Dict[str, Any]] = []
        # 대사 텍스트를 순서대로 이어 붙여 Gemini 분석에 공급할 Preview 구성
        transcript_parts: List[str] = []

        for segment in segments:
            text = segment.text.strip()
            if not text:
                continue
                
            char_count = len(text.replace(" ", "")) # 공백 제외한 순수 글자 수 카운팅
            duration = segment.end - segment.start
            
            total_characters += char_count
            total_speech_duration += duration
            transcript_parts.append(text)
            
            segment_results.append({
                "start": round(segment.start, 2),
                "end": round(segment.end, 2),
                "text": text
            })
            
        elapsed = time.time() - start_time
        logger.info(f"[STTAnalyzer] 변환 완료 (소요시간: {elapsed:.2f}초) -> 검출 세그먼트: {len(segment_results)}개")

        # 13대 지표: 발화 스피드 (CPS)
        # 발화된 총 시간이 0(주로 브이로그의 음악만 있는 구간 등)일 경우 방어 로직.
        cps = 0.0
        if total_speech_duration > 0:
            cps = round(total_characters / total_speech_duration, 2)

        # [신규] 평균 세그먼트 발화 길이 (TTS 판별 핵심 지표)
        # TTS 특징: 세그먼트가 짧고 균일함 (인간 목소리는 길고 불규칙)
        avg_segment_duration_sec = 0.0
        if segment_results:
            durations = [s["end"] - s["start"] for s in segment_results]
            avg_segment_duration_sec = round(sum(durations) / len(durations), 3)

        # [신규] 대사 미리보기 (Gemini 콘텐츠 카테고리 추론용)
        # 게임 용어, 음식 용어 등이 담겨있어 LLM이 영상 소재를 추론할 수 있게 됨.
        # 최대 500자로 절삭하여 토큰 낭비 방지.
        full_transcript = " ".join(transcript_parts)
        transcript_preview = full_transcript[:500] if len(full_transcript) > 500 else full_transcript
        
        logger.info(f"[STTAnalyzer] 대사 미리보기 생성 완료 ({len(full_transcript)}자 -> {len(transcript_preview)}자 절삭)")
        
        return {
            # 기존 필드 (변경 없음)
            "segments": segment_results,
            "total_characters": total_characters,
            "total_speech_duration": round(total_speech_duration, 2),
            "cps": cps,
            # 신규 필드 (하위 호환: orchestrator에서 .get()으로 취득)
            "transcript_preview": transcript_preview,
            "detected_language": info.language,
            "language_probability": round(info.language_probability, 4),
            "avg_segment_duration_sec": avg_segment_duration_sec,
        }

    except Exception as e:
        logger.error(f"[STTAnalyzer] Whisper 변환 중 런타임 오류 발생: {e}")
        raise e
