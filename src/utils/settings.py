"""
settings.py

Pydantic-settings 를 활용하여 .env 환경변수를 타입-세이프하게 로드합니다.
"""
from functools import cached_property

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
    benchmark_analysis_engine: str = "legacy_quant"
    workflow_lock_ttl_seconds: int = 900
    analysis_parallel_enabled: bool = True
    analysis_actor_pool_enabled: bool = True
    analysis_actor_warmup_enabled: bool = True
    analysis_worker_mode: str = "production"
    analysis_gpu_reserve_count: int = 0
    analysis_vision_actor_count_override: int = 0
    analysis_audio_actor_count_override: int = 0
    analysis_clip_actor_count_override: int = 0
    ai_gpu_ids: str = "0,1,2"
    ai_experiment_gpu_ids: str = "3"
    ai_gpu_topology_profile: str = "balanced"
    
    # Apify SDK
    apify_api_token: str = ""

    # Cookie files for downloading
    instagram_cookies_file: str = ""
    tiktok_cookies_file: str = ""
    youtube_cookies_file: str = ""

    # Benchmark analysis media publication
    enable_benchmark_source_video_publication: bool = True
    enable_benchmark_thumbnail_publication: bool = True
    enable_benchmark_thumbnail_analysis: bool = True
    enable_benchmark_scene_capture_publication: bool = True
    enable_benchmark_comment_body_analysis: bool = False
    benchmark_scene_capture_max_count: int = 24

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
    generation_llm_enabled: bool = True
    benchmark_deep_dive_llm_enabled: bool = True
    benchmark_deep_dive_grounding_enabled: bool = True
    benchmark_deep_dive_model_name: str = "gemini-3-flash-preview"
    benchmark_deep_dive_timeout_seconds: float = 600.0
    benchmark_deep_dive_cache_enabled: bool = True
    benchmark_scene_summary_max_scenes: int = 12
    planning_llm_angle_count: int = 4
    planning_llm_review_route: str = "fast"
    planning_llm_repair_max: int = 1
    planning_llm_fast_finalize_enabled: bool = True
    fast_pt1_question_timeout_seconds: float = 60.0
    fast_pt1_text_classification_timeout_seconds: float = 30.0
    generation_variant_max_count: int = 4
    generator_corrective_rewrite_max: int = 1
    reviewer_repair_loop_max: int = 2
    generation_polish_route: str = "fast"
    generation_targeted_polish_route: str = "fast"
    generation_review_route: str = "fast"
    generation_repair_route: str = "fast"

    # Observability
    otel_service_name: str = "bukae-ai-agent"
    otel_exporter_otlp_endpoint: str = ""

    # Analysis quality tuning
    scene_detection_threshold: float = 27.0
    scene_detection_fallback_profile: str = "balanced"
    yolo_model_name: str = "yolov8n.pt"
    yolo_sample_fps: int = 2
    yolo_batch_size: int = 16
    yolo_tracking_enabled: bool = False
    yolo_tracker: str = "bytetrack.yaml"
    ocr_engine: str = "easyocr"
    ocr_sample_fps: float = 1.0
    clip_model_name: str = "openai/clip-vit-base-patch32"
    clip_batch_size: int = 8
    local_vlm_enabled: bool = False
    local_vlm_model_name: str = ""
    local_vlm_max_keyframes_per_scene: int = 6
    gemini_vision_max_frames: int = 10
    framebank_enabled: bool = False
    framebank_profile: str = "balanced"
    framebank_hook_fps: float = 8.0
    framebank_transition_fps: float = 6.0
    framebank_body_fps: float = 2.0
    framebank_cta_fps: float = 4.0
    framebank_max_frames: int = 180
    framebank_cut_boundary_max_per_cut: int = 2
    framebank_jpeg_quality: int = 86
    framebank_max_width: int = 720

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        # .env 파일에 없는 변수는 시스템 환경 변수에서 로드 시도
        extra = "ignore" 

    @staticmethod
    def _parse_gpu_ids(raw_value: str) -> list[int]:
        if not raw_value:
            return []
        return [int(item.strip()) for item in raw_value.split(",") if item.strip()]

    @cached_property
    def production_gpu_ids(self) -> list[int]:
        return self._parse_gpu_ids(self.ai_gpu_ids)

    @cached_property
    def experiment_gpu_ids(self) -> list[int]:
        return self._parse_gpu_ids(self.ai_experiment_gpu_ids)

    @cached_property
    def visible_gpu_ids(self) -> list[int]:
        ordered_ids: list[int] = []
        for gpu_id in self.production_gpu_ids + self.experiment_gpu_ids:
            if gpu_id not in ordered_ids:
                ordered_ids.append(gpu_id)
        return ordered_ids

    @property
    def worker_visible_gpu_ids(self) -> list[int]:
        if self.analysis_worker_mode == "experiment":
            return self.experiment_gpu_ids
        if self.analysis_worker_mode == "production":
            return self.production_gpu_ids
        return self.visible_gpu_ids

    @property
    def effective_analysis_gpu_reserve_count(self) -> int:
        requested = max(0, int(self.analysis_gpu_reserve_count or 0))
        visible_count = len(self.worker_visible_gpu_ids)
        if self.analysis_worker_mode != "production":
            return 0
        if visible_count <= 1:
            return 0
        return min(requested, max(0, visible_count - 1))

    @property
    def analysis_schedulable_gpu_count(self) -> int:
        visible_count = len(self.worker_visible_gpu_ids)
        reserve_count = self.effective_analysis_gpu_reserve_count
        if visible_count <= 0:
            return 0
        return max(1, visible_count - reserve_count)

    @property
    def analysis_schedulable_gpu_ids(self) -> list[int]:
        visible_ids = list(self.worker_visible_gpu_ids)
        schedulable_count = self.analysis_schedulable_gpu_count
        if schedulable_count <= 0:
            return []
        return visible_ids[:schedulable_count]

    @property
    def analysis_reserved_gpu_ids(self) -> list[int]:
        visible_ids = list(self.worker_visible_gpu_ids)
        schedulable_ids = set(self.analysis_schedulable_gpu_ids)
        return [gpu_id for gpu_id in visible_ids if gpu_id not in schedulable_ids]

    @property
    def ray_visible_gpu_csv(self) -> str:
        return ",".join(str(gpu_id) for gpu_id in self.worker_visible_gpu_ids)

    @property
    def ray_num_gpus(self) -> int:
        return len(self.worker_visible_gpu_ids)

# 싱글톤 설정 객체
settings = Settings()
