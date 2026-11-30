import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(
        default_factory=lambda: Path(os.getenv("DATA_DIR", Path(__file__).resolve().parents[1] / "data"))
    )
    whisper_model: str = field(default_factory=lambda: os.getenv("WHISPER_MODEL", "base"))
    whisper_language: str | None = field(
        default_factory=lambda: os.getenv("WHISPER_LANGUAGE", "").strip().lower() or None
    )
    ollama_url: str = field(default_factory=lambda: os.getenv("OLLAMA_URL", "http://127.0.0.1:11434"))
    ollama_model: str = field(default_factory=lambda: os.getenv("OLLAMA_MODEL", ""))
    source_contact: str = field(default_factory=lambda: os.getenv("SOURCE_CONTACT", ""))
    max_upload_bytes: int = 100 * 1024 * 1024
    max_duration_seconds: int = 30 * 60
