"""Central configuration. Every tunable value comes from environment variables (.env)."""
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SUPPORTED_PROVIDERS = ("gemini", "openai", "mock")


class ConfigError(Exception):
    """Raised when required configuration is missing or invalid."""


def _resolve(path_str: str) -> Path:
    path = Path(path_str)
    return path if path.is_absolute() else PROJECT_ROOT / path


@dataclass(frozen=True)
class Settings:
    provider: str
    openai_api_key: Optional[str]
    openai_model: str
    gemini_api_key: Optional[str]
    gemini_model: str
    data_dir: Path
    output_dir: Path
    log_dir: Path
    max_workers: int
    max_retries: int
    requests_per_minute: int
    max_chars: int
    company_name: str
    signature: str

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv(PROJECT_ROOT / ".env")
        company = os.getenv("COMPANY_NAME", "NovaTech Retail")
        return cls(
            provider=os.getenv("LLM_PROVIDER", "gemini").strip().lower(),
            openai_api_key=os.getenv("OPENAI_API_KEY") or None,
            openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            gemini_api_key=os.getenv("GEMINI_API_KEY") or None,
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
            data_dir=_resolve(os.getenv("DATA_DIR", "data")),
            output_dir=_resolve(os.getenv("OUTPUT_DIR", "output")),
            log_dir=_resolve(os.getenv("LOG_DIR", "logs")),
            max_workers=int(os.getenv("MAX_WORKERS", "2")),
            max_retries=int(os.getenv("MAX_RETRIES", "5")),
            requests_per_minute=int(os.getenv("REQUESTS_PER_MINUTE", "10")),
            max_chars=int(os.getenv("MAX_DOC_CHARS", "20000")),
            company_name=company,
            signature=os.getenv("SUPPORT_SIGNATURE", f"Customer Care Team\n{company}"),
        )

    def validate(self) -> None:
        if self.provider not in SUPPORTED_PROVIDERS:
            raise ConfigError(
                f"LLM_PROVIDER='{self.provider}' is invalid. Choose one of {SUPPORTED_PROVIDERS}."
            )
        if self.provider == "gemini" and not self.gemini_api_key:
            raise ConfigError("GEMINI_API_KEY is not set. Add it to your .env file.")
        if self.provider == "openai" and not self.openai_api_key:
            raise ConfigError("OPENAI_API_KEY is not set. Add it to your .env file.")
        if not self.data_dir.is_dir():
            raise ConfigError(f"Data folder not found: {self.data_dir}")
        if self.max_workers < 1:
            raise ConfigError("MAX_WORKERS must be at least 1.")
