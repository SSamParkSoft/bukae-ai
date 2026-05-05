"""
settings.py

Pydantic-settings 를 활용하여 .env 환경변수를 타입-세이프하게 로드합니다.
"""
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    # Supabase (Storage)
    supabase_url: str = ""
    supabase_key: str = ""
    supabase_bucket_name: str = "bukae-agent-sources"
    redis_url: str = ""

    # System
    log_level: str = "INFO"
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
    benchmark_progress_db_sink_enabled: bool = False
    bukae_api_internal_base_url: str = ""
    bukae_api_internal_token: str = ""
    benchmark_progress_db_sink_timeout_seconds: float = 2.0
    benchmark_analysis_engine: str = "gemini_direct"
    workflow_lock_ttl_seconds: int = 900
    instagram_cookies_file: str = ""
    tiktok_cookies_file: str = ""
    gemini_file_processing_timeout_seconds: float = 120.0
    gemini_file_processing_poll_seconds: float = 2.0
    
    # Gemini API
    vertex_ai_enabled: bool = False
    google_cloud_project: str = ""
    google_cloud_location: str = "global"
    gemini_api_key: str = ""
    gemini_model_name: str = "gemini-3.1-flash-lite-preview"
    gemini_fast_model_name: str = "gemini-3.1-flash-lite-preview"
    gemini_quality_model_name: str = "gemini-2.5-flash"
    gemini_review_model_name: str = "gemini-2.5-pro"
    gemini_request_timeout_seconds: float = 600.0
    gemini_slow_call_threshold_ms: int = 20000
    model_armor_enabled: bool = False
    planning_llm_enabled: bool = True
    generation_llm_enabled: bool = False
    benchmark_deep_dive_llm_enabled: bool = True
    benchmark_deep_dive_grounding_enabled: bool = True
    benchmark_deep_dive_model_name: str = "gemini-3-flash-preview"
    benchmark_deep_dive_timeout_seconds: float = 600.0
    benchmark_deep_dive_cache_enabled: bool = True
    benchmark_scene_summary_max_scenes: int = 12
    planning_llm_angle_count: int = 4
    planning_llm_review_route: str = "fast"
    planning_llm_repair_max: int = 0
    planning_llm_fast_finalize_enabled: bool = True
    planning_llm_force_product_promotion_fast_finalize: bool = True
    planning_llm_heavy_chain_enabled: bool = False
    planning_llm_compact_critic_enabled: bool = True
    planning_llm_finalize_readiness_enabled: bool = False
    fast_pt1_question_timeout_seconds: float = 60.0
    fast_pt1_text_classification_timeout_seconds: float = 30.0
    generation_variant_max_count: int = 4
    generator_corrective_rewrite_max: int = 1
    reviewer_repair_loop_max: int = 0
    generation_polish_route: str = "fast"
    generation_targeted_polish_route: str = "fast"
    generation_review_route: str = "fast"
    generation_repair_route: str = "fast"

    # Observability
    otel_service_name: str = "bukae-ai-agent"
    otel_exporter_otlp_endpoint: str = ""

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        # .env 파일에 없는 변수는 시스템 환경 변수에서 로드 시도
        extra = "ignore" 

# 싱글톤 설정 객체
settings = Settings()
