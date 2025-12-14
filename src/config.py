"""Configuration management using pydantic-settings."""
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # API
    api_host: str = "0.0.0.0"
    api_port: int = 8000

    # OpenAI
    openai_api_key: str
    openai_model: str = "gpt-4-turbo-preview"

    # S3
    s3_endpoint_url: str = "http://localhost:9000"
    s3_access_key: str
    s3_secret_key: str
    s3_bucket_name: str = "k8s-logs"
    s3_region: str = "us-east-1"

    # Storage
    duckdb_path: str = "./data/logs.duckdb"
    faiss_index_path: str = "./data/embeddings.faiss"

    # Processing
    embedding_model: str = "all-MiniLM-L6-v2"
    batch_size: int = 100

    class Config:
        env_file = ".env"
        case_sensitive = False


settings = Settings()
