from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "sqlite:///./aptos_pricing.db"
    redis_url: str = "redis://localhost:6379/0"
    replica_id: str = "replica-local"
    admin_api_key: str = "aptos-admin-secret"
    reservation_ttl_seconds: int = 900
    solver_max_nodes: int = 50000
    solver_time_budget_ms: float = 25.0
    version_poll_interval_seconds: float = 1.0
    audit_wal_path: str = "./quote_audit_wal.jsonl"

    model_config = {"env_file": ".env", "extra": "ignore"}


settings = Settings()
