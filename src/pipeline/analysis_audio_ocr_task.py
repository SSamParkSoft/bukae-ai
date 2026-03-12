"""
Audio & NLP Pipeline: Analysis Task (Ray Actor)
===============================================
오디오 추출기, Faster-Whisper(STT), Silero-VAD(공백 탐지), EasyOCR(자막 배치 분배) 세 가지 모델을
단일 Ray 백그라운드 태스크 안에서 '순차(Sequential) 실행'으로 묶습니다.

[비즈니스 요구사항]
- GPU 메모리 누수를 방지하기 위해 이 세 가지 VRAM 킬러(Killer) 모델을 오직 1개의 GPU 컨테이너 안에서만 돌림.

[동작 스펙]
- @ray.remote(num_gpus=1): 이 함수 호출 시 사용할 GPU를 할당. (Vision Task와 동시 수행 가능성 보장)
"""
import os
import ray
import tempfile
from typing import Dict, Any
from moviepy.editor import VideoFileClip

from src.utils.status_logger import logger
from src.utils.settings import settings
from src.engine.audio.stt_analyzer import analyze_speech, preload_whisper_model
from src.engine.audio.vad_analyzer import analyze_silence, preload_vad_model
from src.engine.audio.voice_classifier import classify_voice_type
from src.engine.nlp.ocr_analyzer import analyze_text_layout


def execute_audio_ocr_analysis(job_id: str, video_path: str) -> Dict[str, Any]:
    logger.info(f"[{job_id}] 🎧 Audio & NLP Analysis Actor 할당 및 실행 시작 (Target: {video_path})")
    
    if not os.path.exists(video_path):
        err_msg = f"Audio/NLP 분석용 타겟 비디오가 존재하지 않습니다: {video_path}"
        logger.error(f"[{job_id}] {err_msg}")
        raise FileNotFoundError(err_msg)
        
    try:
        logger.info(f"[{job_id}] 🎧 1. 오디오 트랙 분리 시작...")
        
        with tempfile.TemporaryDirectory() as temp_dir_path:
            audio_path = os.path.join(temp_dir_path, f"{job_id}_extracted_temp.wav")
            
            with VideoFileClip(video_path) as video:
                if video.audio is None:
                    logger.warning(f"[{job_id}] 비디오 트랙에 오디오가 존재하지 않습니다. (무음 영상)")
                    speech_data = {"cps": 0.0, "total_characters": 0, "total_speech_duration": 0.0}
                    silence_data = {"silence_ratio": 1.0}
                else:
                     video.audio.write_audiofile(audio_path, codec='pcm_s16le', verbose=False, logger=None)
                     
                     logger.info(f"[{job_id}] 🎧 2. Faster-Whisper 분석 시작...")
                     speech_data = analyze_speech(audio_path=audio_path)
                     
                     logger.info(f"[{job_id}] 🎧 3. Silero-VAD 분석 시작...")
                     silence_data = analyze_silence(audio_path=audio_path, threshold=0.5)

            logger.info(f"[{job_id}] 📝 4. EasyOCR 레이아웃 분석 시작...")
            ocr_data = analyze_text_layout(video_path=video_path, sample_fps=settings.ocr_sample_fps)
            
            voice_result = classify_voice_type(
                silence_ratio=silence_data.get("silence_ratio", 1.0),
                cps=speech_data.get("cps", 0.0),
                segments=speech_data.get("segments", []),
                avg_segment_duration_sec=speech_data.get("avg_segment_duration_sec", 0.0),
                language_probability=speech_data.get("language_probability", 0.0),
            )
            logger.info(
                f"[{job_id}] 🎙️ Voice Type 판별 완료: {voice_result['voice_type']} "
                f"(신뢰도: {voice_result['confidence']:.2f}) | {voice_result['reason']}"
            )

            audio_nlp_metrics = {
                 "cps": speech_data.get("cps", 0.0),
                 "silence_ratio": silence_data.get("silence_ratio", 1.0),
                 "speech_intervals": silence_data.get("speech_intervals", []),
                 "transcript_segments": speech_data.get("segments", []),
                 "text_top_ratio": ocr_data.get("top_text_ratio", 0.0),
                 "text_mid_ratio": ocr_data.get("mid_text_ratio", 0.0),
                 "text_bottom_ratio": ocr_data.get("bottom_text_ratio", 0.0),
                 "detected_texts": ocr_data.get("detected_texts", []),
                 "text_events": ocr_data.get("text_events", []),
                 "unique_detected_text_count": ocr_data.get("unique_detected_text_count", 0),
                 "transcript_preview": speech_data.get("transcript_preview", ""),
                 "detected_language": speech_data.get("detected_language", ""),
                 "language_probability": speech_data.get("language_probability", 0.0),
                 "avg_segment_duration_sec": speech_data.get("avg_segment_duration_sec", 0.0),
                 "voice_type": voice_result.get("voice_type", "unknown"),
                 "voice_type_confidence": voice_result.get("confidence", 0.0),
                 "voice_type_reason": voice_result.get("reason", ""),
            }
            
            logger.info(f"[{job_id}] 🎧 Audio & NLP Analysis 완료 -> CPS: {audio_nlp_metrics['cps']}, "
                        f"Silence: {audio_nlp_metrics['silence_ratio']}, Text(Top): {audio_nlp_metrics['text_top_ratio']}")
                        
            return audio_nlp_metrics
        
    except Exception as e:
        logger.error(f"[{job_id}] ❌ Audio/NLP Analysis 중 치명적 오류 발생: {str(e)}")
        raise e

@ray.remote(num_gpus=1, max_retries=1)
def run_audio_ocr_analysis(job_id: str, video_path: str) -> Dict[str, Any]:
    """
    Ray 클러스터 워커 노드에서 실행되는 Audio & NLP 통합 분석 파이프라인.
    
    :param job_id: 로깅용 현재 작업 ID
    :param video_path: 분석 대상 원본 비디오 (mp4) 경로
    :return: 발화 속도(CPS), 침묵 비율(Silence Ratio), 텍스트 레이아웃 정보 딕셔너리
    """
    return execute_audio_ocr_analysis(job_id, video_path)


@ray.remote(num_gpus=1, max_restarts=1, max_task_retries=1)
class AudioOcrAnalysisActor:
    def __init__(self):
        preload_whisper_model()
        preload_vad_model()

    def warmup(self) -> bool:
        return True

    def analyze(self, job_id: str, video_path: str) -> Dict[str, Any]:
        return execute_audio_ocr_analysis(job_id, video_path)
