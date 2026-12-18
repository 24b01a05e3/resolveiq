"""Application settings, read from environment variables (never hardcoded secrets)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    """Minimal .env loader so python-dotenv is not a hard dependency."""
    env_file = BACKEND_DIR / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip())


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    database_url: str = field(default_factory=lambda: os.getenv("DATABASE_URL", "sqlite:///./data/resolveiq.db"))
    llm_provider: str = field(default_factory=lambda: os.getenv("LLM_PROVIDER", "mock").lower())
    llm_timeout_seconds: float = field(default_factory=lambda: float(os.getenv("LLM_TIMEOUT_SECONDS", "30")))
    anthropic_api_key: str = field(default_factory=lambda: os.getenv("ANTHROPIC_API_KEY", ""))
    anthropic_model: str = field(default_factory=lambda: os.getenv("ANTHROPIC_MODEL", "claude-opus-5-5"))
    ollama_base_url: str = field(default_factory=lambda: os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"))
    ollama_model: str = field(default_factory=lambda: os.getenv("OLLAMA_MODEL", "llama3.1"))
    vector_backend: str = field(default_factory=lambda: os.getenv("VECTOR_BACKEND", "auto").lower())
    vector_dir: str = field(default_factory=lambda: os.getenv("VECTOR_DIR", "./data/vector"))
    embedding_backend: str = field(default_factory=lambda: os.getenv("EMBEDDING_BACKEND", "auto").lower())
    embedding_model: str = field(default_factory=lambda: os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2"))
    hindsight_url: str = field(default_factory=lambda: os.getenv("HINDSIGHT_URL", "http://localhost:8888"))
    hindsight_api_key: str = field(default_factory=lambda: os.getenv("HINDSIGHT_API_KEY", ""))
    hindsight_bank: str = field(default_factory=lambda: os.getenv("HINDSIGHT_BANK", "resolveiq-incidents"))
    hindsight_timeout: float = field(default_factory=lambda: float(os.getenv("HINDSIGHT_TIMEOUT", "60")))
    hindsight_reflect: bool = field(default_factory=lambda: _bool("HINDSIGHT_REFLECT", True))
    # Queue retains on the Hindsight server: its worker waits out LLM rate limits
    # (e.g. free-tier tokens-per-minute) instead of failing the request.
    hindsight_retain_async: bool = field(default_factory=lambda: _bool("HINDSIGHT_RETAIN_ASYNC", True))
    # Used only for the dashboard's "estimated cost saved" figure (rupees per minute of downtime).
    cost_per_minute_inr: float = field(default_factory=lambda: float(os.getenv("COST_PER_MINUTE_INR", "5000")))
    max_upload_bytes: int = field(default_factory=lambda: int(os.getenv("MAX_UPLOAD_BYTES", "2000000")))
    seed_on_startup: bool = field(default_factory=lambda: _bool("SEED_ON_STARTUP", True))
    max_correction_retries: int = 2

    def resolve_path(self, p: str) -> Path:
        path = Path(p)
        return path if path.is_absolute() else (BACKEND_DIR / path)


_load_dotenv()
settings = Settings()


def reload_settings() -> Settings:
    global settings
    settings = Settings()
    return settings
