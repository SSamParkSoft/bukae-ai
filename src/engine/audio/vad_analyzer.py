"""
Audio Engine: VAD Analyzer (Silero-VAD)
=======================================
음성 구간 탐지기(Voice Activity Detection)인 Silero-VAD 모델을 사용해 
오디오의 공백 구간(Silence)을 찾아 영상의 '오디오 리듬감(Pacing)'을 도출합니다.

[비즈니스 요구사항]
- 숏폼 벤치마크 13대 지표: "전체 영상 중 아무 말도 하지 않는 '공백'의 비율은 몇 %인가?"
- 루프물 숏폼은 공백을 극단적으로 줄이므로(0% 지향), 이 공백 점유율(silence_ratio)이 가장 핵심적인 오디오 지표입니다.

[기술 스펙]
- Model: snakers4/silero-vad (Torch Hub에서 동적 다운로드 및 메모리 로드)
- Sampling Rate(SR): 16000Hz 고정 필수
- Tensor 기반 프레임-청크 확률 산출 방식 사용
"""
import os
import time
import torch
import torchaudio
import soundfile
from typing import Dict, Any, List

# 리눅스 시스템 레벨 libsox 누락으로 인한 런타임 오류 방지 (순수 파이썬 CFFI 백엔드 강제)
torchaudio.set_audio_backend("soundfile")

from src.utils.runtime_logger import logger

# 싱글톤 모델 캐싱 관리: VAD 모델 역시 한 번만 메모리에 상주시킴.
_vad_model, _utils = None, None

def _get_vad_model():
    """Silero-VAD 모델 및 유틸리티 함수들을 Torch Hub로부터 한 번만 로드합니다."""
    global _vad_model, _utils
    if _vad_model is None or _utils is None:
        logger.info("[VADAnalyzer] Silero-VAD 모델 Torch Hub 로딩 중...")
        # PyTorch Hub를 통해 메모리에 적재 (로컬 캐시 ~/.cache/torch/hub 우선 사용)
        _vad_model, _utils = torch.hub.load(repo_or_dir='snakers4/silero-vad',
                                          model='silero_vad',
                                          force_reload=False,
                                          onnx=False)
    return _vad_model, _utils


def preload_vad_model() -> None:
    _get_vad_model()

def analyze_silence(audio_path: str, threshold: float = 0.5) -> Dict[str, Any]:
    """
    오디오의 음성 유무를 분석해 침묵/공백(Silence) 구간 리스트와 비율(%)을 반환합니다.
    
    :param audio_path: `.wav` 또는 호환되는 오디오 포맷의 절대 경로
    :param threshold: 음성으로 판별할 확률(0.0~1.0) 커트라인. (기본 0.5: 50% 이상만 음성으로 허용)
    :return: 13대 지표 파라미터가 포함된 공백 분석 결과 딕셔너리
    """
    if not os.path.exists(audio_path):
        raise FileNotFoundError(f"[VADAnalyzer] 침묵 분석 대상 파일을 찾을 수 없습니다: {audio_path}")

    model, utils = _get_vad_model()
    (get_speech_timestamps,
     save_audio,
     read_audio,
     VADIterator,
     collect_chunks) = utils
     
    # Silero-VAD는 오직 16kHz만 받으므로 torchaudio 파싱시 sampling_rate 고정
    SAMPLING_RATE = 16000
    
    logger.info(f"[VADAnalyzer] VAD 분석 시작 (Sampling Rate: {SAMPLING_RATE}Hz) -> {audio_path}")
    start_time = time.time()
    
    try:
        # 오디오 텐서 변환 (1D Tensor 반환됨)
        wav_tensor = read_audio(audio_path, sampling_rate=SAMPLING_RATE)
        
        # 음성이 포함된 구간(Speech Timestamps) 리스트 추출
        # 반환 형태 예시: [{'start': 15000, 'end': 28000}, ...] -> 여기서 숫자는 샘플 인덱스
        speech_timestamps = get_speech_timestamps(wav_tensor, model, sampling_rate=SAMPLING_RATE, threshold=threshold)
        
        # 전체 길이 (샘플 수 기준) 및 전체 초(sec) 길이 계산
        total_samples = len(wav_tensor)
        total_duration_sec = total_samples / SAMPLING_RATE
        
        # 총 "발화(Speech)" 구간의 샘플 수 합산
        speech_samples = 0
        speech_intervals_sec = []
        for stamp in speech_timestamps:
            speech_samples += (stamp['end'] - stamp['start'])
            # 샘플 번호를 초 단위 구간으로 가공하여 참고용 덧붙임
            speech_intervals_sec.append({
                "start": round(stamp['start'] / SAMPLING_RATE, 2),
                "end": round(stamp['end'] / SAMPLING_RATE, 2)
            })
            
        # 13대 지표 - 공백 구간 비율 (1 - 음성비율)
        if total_samples > 0:
             speech_ratio = speech_samples / total_samples
             silence_ratio = 1.0 - speech_ratio
        else:
             silence_ratio = 1.0
             
        # 반올림 렌더링
        silence_ratio = round(silence_ratio, 4)
        
        elapsed = time.time() - start_time
        logger.info(f"[VADAnalyzer] VAD 완료 (소요: {elapsed:.2f}초) -> "
                    f"총길이 {total_duration_sec:.2f}초, 공백 비율: {silence_ratio * 100:.1f}%")

        return {
            "total_duration_sec": round(total_duration_sec, 2),
            "speech_intervals": speech_intervals_sec, # 긍정 지점
            "silence_ratio": silence_ratio # 13대 타겟 지표
        }

    except Exception as e:
        logger.error(f"[VADAnalyzer] Silero-VAD 분석 중 런타임 오류 발생: {e}")
        raise e
