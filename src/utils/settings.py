"""
settings.py

Pydantic-settings 를 활용하여 .env 환경변수를 타입-세이프하게 로드합니다.
"""
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    # Supabase (Storage)
    supabase_url: str = ""
    supabase_key: str = ""
    supabase_service_role_key: str = ""
    supabase_bucket_name: str = "bukae-project-artifacts"
    supabase_signed_url_ttl_seconds: int = 900

    # System
    log_level: str = "INFO"
    log_color: str = "auto"
    log_format: str = "console"
    temp_dir: str = "temp"
    video_transfer_tmp_dir: str = "/var/lib/bukae-video-tmp"
    video_transfer_concurrency: int = 10
    video_transfer_wait_seconds: float = 120.0
    video_transfer_min_free_bytes: int = 5 * 1024**3
    temporal_enabled: bool = False
    temporal_target_host: str = "127.0.0.1:7233"
    temporal_namespace: str = "default"
    temporal_max_concurrent_activities: int = 10
    temporal_max_concurrent_activity_task_polls: int = 4
    bukae_worker_thread_pool_max_workers: int = 10
    source_materialization_concurrency: int = 2
    source_materialization_instagram_concurrency: int = 10
    source_materialization_tiktok_concurrency: int = 4
    gemini_benchmark_concurrency: int = 10
    benchmark_analysis_engine: str = "gemini_direct"
    benchmark_analysis_model_name: str = "gemini-3.5-flash-lite"
    benchmark_analysis_max_output_tokens: int = 32768
    benchmark_analysis_thinking_level: str = "low"
    benchmark_analysis_generate_max_attempts: int = 2
    benchmark_analysis_generate_retry_delay_seconds: float = 30.0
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
    social_external_uri_instagram_enabled: bool = False
    social_external_uri_tiktok_enabled: bool = False
    apify_tiktok_token: str = ""
    apify_tiktok_actor_id: str = "clockworks/tiktok-scraper"
    apify_tiktok_timeout_seconds: float = 120.0
    apify_kvs_cleanup_timeout_seconds: float = 15.0
    social_local_rollback_concurrency: int = 1
    gemini_files_fallback_concurrency: int = 10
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
    openai_api_key: str = ""
    reference_ideation_model: str = "gpt-5.6-sol"
    reference_ideation_reasoning_effort: str = "low"
    youtube_data_api_key: str = ""
    gemini_model_name: str = "gemini-3.1-flash-lite"
    gemini_quality_model_name: str = "gemini-2.5-flash"

    # Observability
    metrics_enabled: bool = False
    metrics_host: str = "127.0.0.1"
    metrics_port: int = 9808
    metrics_heartbeat_interval_seconds: float = 15.0

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        # .env 파일에 없는 변수는 시스템 환경 변수에서 로드 시도
        extra = "ignore" 

# 싱글톤 설정 객체
settings = Settings()
