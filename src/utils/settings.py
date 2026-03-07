"""
settings.py

Pydantic-settings 를 활용하여 .env 환경변수를 타입-세이프하게 로드합니다.
"""
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    # RabbitMQ
    amqp_url: str = "amqp://guest:guest@localhost:5672//"
    rabbitmq_exchange_name: str = "studio.exchange"
    rabbitmq_agent_source_queue: str = "agent.source.queue"
    rabbitmq_agent_status_queue: str = "agent.status.queue"
    rabbitmq_agent_status_routing_key: str = "agent.status.update"

    # Supabase (Storage)
    supabase_url: str = ""
    supabase_key: str = ""
    supabase_bucket_name: str = "bukae-agent-sources"

    # System
    log_level: str = "INFO"
    temp_dir: str = "temp"
    api_server_base_url: str = "http://localhost:8080"
    
    # Apify SDK
    apify_api_token: str = ""

    # Cookie files for downloading
    instagram_cookies_file: str = ""
    tiktok_cookies_file: str = ""

    # Gemini API
    gemini_api_key: str = ""

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        # .env 파일에 없는 변수는 시스템 환경 변수에서 로드 시도
        extra = "ignore" 

# 싱글톤 설정 객체
settings = Settings()
