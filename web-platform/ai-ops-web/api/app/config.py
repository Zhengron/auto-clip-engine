from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    environment: str = "development"
    offline_mode: bool = False
    # 语音转文字（ASR）— 预留能力，默认关闭。
    # 后期若有「素材自动生成字幕」需求，置 true 并接入云端/本地 ASR 即可。
    enable_transcribe: bool = False
    database_url: str = "sqlite:///app/data/db/douyin.db"
    nas_mount_path: str = "/nas"
    # Ollama 本地 LLM — 仅 offline_mode 时需要，默认走云端 API，可不部署
    ollama_base_url: str = "http://ollama:11434"
    cloud_llm_provider: str = "deepseek"
    cloud_llm_api_key: str = ""
    cloud_llm_api_url: str = "https://api.deepseek.com"
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    output_dir: str = "data/outputs"
    upload_dir: str = "data/uploads"
    max_upload_size_mb: int = 10240
    secret_key: str = "change-me-in-production"
    access_token_expire_minutes: int = 1440

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()
