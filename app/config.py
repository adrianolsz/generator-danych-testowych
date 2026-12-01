"""Konfiguracja z zmiennych środowiskowych (wszystkie opcjonalne)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    data_dir: Path = Path(os.getenv("DATA_DIR", Path(__file__).resolve().parent.parent / "data"))
    # Logowanie (HTTP Basic Auth) włącza się, gdy ustawione są obie zmienne – zalecane na VPS.
    auth_user: str = os.getenv("APP_USER", "")
    auth_password: str = os.getenv("APP_PASSWORD", "")
    max_records: int = int(os.getenv("MAX_RECORDS", "10000"))
    max_file_mb: int = int(os.getenv("MAX_FILE_MB", "100"))

    @property
    def auth_enabled(self) -> bool:
        return bool(self.auth_user and self.auth_password)


settings = Settings()
