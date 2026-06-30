"""
settings.py

Pydantic-settings 를 활용하여 .env 환경변수를 타입-세이프하게 로드합니다.
"""
from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    # Supabase (Storage)
    supabase_url: str = ""
    supabase_key: str = ""
    supabase_service_role_key: str = ""
    supabase_bucket_name: str = "bukae-project-artifacts"
    supabase_signed_url_ttl_seconds: int = 900
    redis_url: str = ""

    # System
    log_level: str = "INFO"
    log_color: str = "auto"
    log_format: str = "console"
    temp_dir: str = "temp"
    prompt_bundle_version: str = "2026.03.enterprise.v1"
    model_route_version: str = "2026.03.enterprise.v1"
    temporal_enabled: bool = False
    temporal_target_host: str = "127.0.0.1:7233"
    temporal_namespace: str = "default"
    temporal_project_task_queue: str = "project-lifecycle"
    temporal_project_persistence_task_queue: str = "project-persistence"
    temporal_activity_start_to_close_seconds: int = 600
    temporal_persistence_activity_start_to_close_seconds: int = 15
    temporal_activity_retry_max_attempts: int = 3
    temporal_persistence_retry_max_attempts: int = 5
    temporal_activity_retry_initial_interval_seconds: int = 2
    temporal_persistence_retry_initial_interval_seconds: int = 1
    temporal_max_concurrent_activities: int = 16
    temporal_max_concurrent_workflow_tasks: int = 32
    temporal_max_concurrent_activity_task_polls: int = 4
    temporal_max_concurrent_workflow_task_polls: int = 4
    bukae_worker_thread_pool_max_workers: int = 24
    benchmark_activity_concurrency: int = 10
    generation_activity_concurrency: int = 2
    planning_activity_concurrency: int = 6
    source_materialization_concurrency: int = 5
    gemini_benchmark_concurrency: int = 10
    gemini_fast_concurrency: int = 6
    gemini_quality_concurrency: int = 3
    gemini_review_concurrency: int = 1
    gemini_default_concurrency: int = 3
    benchmark_progress_db_sink_enabled: bool = False
    bukae_api_internal_base_url: str = ""
    bukae_api_internal_token: str = ""
    benchmark_progress_db_sink_timeout_seconds: float = 2.0
    benchmark_analysis_engine: str = "gemini_direct"
    benchmark_analysis_model_name: str = "gemini-3.1-flash-lite"
    benchmark_analysis_max_output_tokens: int = 16000
    benchmark_analysis_thinking_level: str = "low"
    benchmark_analysis_thinking_budget: int = 1024
    benchmark_analysis_generate_max_attempts: int = 2
    benchmark_analysis_generate_retry_delay_seconds: float = 30.0
    benchmark_transcript_extraction_enabled: bool = True
    benchmark_transcript_extraction_model_name: str = ""
    benchmark_transcript_extraction_max_output_tokens: int = 12000
    benchmark_transcript_extraction_timeout_seconds: float = 45.0
    benchmark_transcript_extraction_chunked_enabled: bool = True
    benchmark_transcript_extraction_chunk_seconds: float = 20.0
    benchmark_transcript_extraction_chunk_overlap_seconds: float = 4.0
    benchmark_transcript_extraction_chunk_retry_max_attempts: int = 2
    benchmark_transcript_extraction_subrange_retry_seconds: float = 8.0
    benchmark_transcript_extraction_clip_min_duration_seconds: float = 40.0
    benchmark_transcript_extraction_clip_timeout_seconds: float = 30.0
    benchmark_subtitle_ocr_video_fps: float = 2.0
    benchmark_speech_transcription_provider: str = ""
    benchmark_short_video_speech_transcription_max_seconds: float = 10.0
    benchmark_faster_whisper_model_name: str = "large-v3"
    benchmark_faster_whisper_device: str = "cuda"
    benchmark_faster_whisper_compute_type: str = "float16"
    benchmark_faster_whisper_beam_size: int = 5
    benchmark_faster_whisper_batch_size: int = 8
    benchmark_faster_whisper_vad_filter: bool = True
    benchmark_speech_probe_max_duration_seconds: float = 180.0
    benchmark_speech_probe_unit_threshold: int = Field(
        default=7,
        validation_alias=AliasChoices(
            "MIN_SPEECH_UNIT_COUNT",
            "BENCHMARK_SPEECH_PROBE_UNIT_THRESHOLD",
            "BENCHMARK_SPEECH_PROBE_MIN_UNIT_COUNT",
        ),
    )
    benchmark_speech_probe_min_units_per_10_sec: float = Field(
        default=6.0,
        validation_alias=AliasChoices(
            "MIN_SPEECH_UNITS_PER_10_SEC",
            "BENCHMARK_SPEECH_PROBE_MIN_UNITS_PER_10_SEC",
        ),
    )
    benchmark_speech_probe_min_end_ratio: float = Field(
        default=0.55,
        validation_alias=AliasChoices(
            "MIN_SPEECH_END_RATIO",
            "BENCHMARK_SPEECH_PROBE_MIN_END_RATIO",
        ),
    )
    benchmark_speech_probe_max_avg_sec_per_unit: float = Field(
        default=1.5,
        validation_alias=AliasChoices(
            "MAX_AVG_SEC_PER_UNIT",
            "BENCHMARK_SPEECH_PROBE_MAX_AVG_SEC_PER_UNIT",
        ),
    )
    benchmark_source_max_duration_seconds: float = 180.0
    benchmark_source_duration_limit_tolerance_seconds: float = 1.0
    benchmark_source_duration_probe_timeout_seconds: float = 30.0
    benchmark_thumbnail_extract_timeout_seconds: float = 30.0
    benchmark_source_video_asset_enabled: bool = True
    benchmark_source_video_asset_max_upload_bytes: int = 45 * 1024 * 1024
    benchmark_source_video_asset_proxy_enabled: bool = True
    benchmark_source_video_asset_proxy_max_dimension: int = 720
    benchmark_source_video_asset_proxy_crf: int = 30
    benchmark_source_video_asset_proxy_timeout_seconds: float = 180.0
    benchmark_local_download_providers: str = "gallery-dl,yt-dlp"
    instagram_source_provider: str = "apify"
    apify_token: str = ""
    apify_instagram_actor_id: str = "apify/instagram-reel-scraper"
    apify_instagram_max_total_charge_usd: float = 0.05
    apify_instagram_timeout_seconds: float = 120.0
    apify_instagram_download_timeout_seconds: float = 180.0
    apify_instagram_include_transcript: bool = False
    apify_instagram_include_downloaded_video: bool = False
    workflow_lock_ttl_seconds: int = 900
    instagram_cookies_file: str = ""
    instagram_cookies_max_age_hours: float = 0.0
    tiktok_cookies_file: str = ""
    tiktok_cookies_max_age_hours: float = 0.0
    source_auth_health_interval_seconds: float = 300.0
    gemini_youtube_url_input_enabled: bool = True
    gemini_signed_url_input_enabled: bool = True
    gemini_inline_video_input_enabled: bool = True
    gemini_inline_video_max_bytes: int = 100 * 1024 * 1024
    
    # Gemini API
    vertex_ai_enabled: bool = False
    google_cloud_project: str = ""
    google_cloud_location: str = "global"
    gemini_api_key: str = ""
    gemini_model_name: str = "gemini-3.1-flash-lite"
    gemini_fast_model_name: str = "gemini-3.1-flash-lite"
    gemini_quality_model_name: str = "gemini-2.5-flash"
    gemini_review_model_name: str = "gemini-2.5-pro"
    gemini_request_timeout_seconds: float = 600.0
    gemini_slow_call_threshold_ms: int = 20000
    model_armor_enabled: bool = False
    planning_llm_enabled: bool = True
    benchmark_scene_summary_max_scenes: int = 12
    planning_llm_angle_count: int = 4
    planning_llm_review_route: str = "fast"
    planning_llm_repair_max: int = 0
    planning_llm_fast_finalize_enabled: bool = True
    planning_llm_force_product_promotion_fast_finalize: bool = True
    planning_llm_heavy_chain_enabled: bool = False
    planning_llm_finalize_readiness_enabled: bool = False
    slot_readiness_max_output_tokens: int = 8192
    slot_readiness_timeout_seconds: float = 90.0
    slot_readiness_retry_max_attempts: int = 2
    fast_pt1_question_timeout_seconds: float = 60.0
    fast_pt1_text_classification_timeout_seconds: float = 30.0
    generation_llm_guide_enabled: bool = False
    generation_guide_model_name: str = "gemini-3.1-flash-lite"
    generation_variant_max_count: int = 4
    generation_reference_captures_enabled: bool = True
    generation_reference_capture_max_per_scene: int = 4
    generation_reference_capture_seconds_per_image: float = 2.5
    generation_reference_capture_timeout_seconds: int = 30.0
    generation_reference_capture_ffmpeg_concurrency: int = 2
    generation_reference_capture_upload_concurrency: int = 4

    # Observability
    otel_service_name: str = "bukae-ai-agent"
    otel_exporter_otlp_endpoint: str = ""
    metrics_enabled: bool = False
    metrics_host: str = "127.0.0.1"
    metrics_port: int = 9808
    metrics_heartbeat_interval_seconds: float = 15.0
    ai_observability_sink_enabled: bool = True
    ai_observability_sink_timeout_seconds: float = 2.0

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        # .env 파일에 없는 변수는 시스템 환경 변수에서 로드 시도
        extra = "ignore" 

# 싱글톤 설정 객체
settings = Settings()
