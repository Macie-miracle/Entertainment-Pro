import os
import secrets
from functools import cached_property, lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="VE_", env_file=BACKEND_DIR / ".env", extra="ignore")

    data_dir: Path = BACKEND_DIR / "data"
    models_dir: Path | None = None
    database_url: str | None = None
    # Encrypts stored provider keys. Generated into data_dir on first run when unset.
    secret_key: str | None = None
    cookie_secure: bool = False
    allow_signup: bool = True
    session_days: int = 30

    max_upload_mb: int = 1000
    storage_quota_mb: int = 0  # for each person; 0 means as much as the disk holds
    max_tts_characters: int = 50_000
    max_audio_minutes: int = 180
    max_active_jobs: int = 20
    default_cloud_budget_usd: float = 5.0

    # Optional free cloud speech for the Khmer tools, shared by everyone who uses this server. Each needs its key and
    # the owner's word that it can't be billed: the providers' speech APIs don't say which plan a key belongs to.
    free_azure_key: SecretStr | None = None
    free_azure_region: str = ""
    free_azure_tier: str = ""  # must be F0
    free_gemini_key: SecretStr | None = None
    free_gemini_billing: str = ""  # must be "none": the key's Google project has no billing account
    free_elevenlabs_key: SecretStr | None = None  # the plan is checked with ElevenLabs before every use

    model_threads: int = max(1, min(4, os.cpu_count() or 1))
    job_stale_seconds: int = 120
    job_max_attempts: int = 3
    provider_timeout_seconds: float = 300

    @property
    def db_url(self) -> str:
        return self.database_url or f"sqlite:///{self.data_dir / 'app.db'}"

    @property
    def model_root(self) -> Path:
        return self.models_dir or self.data_dir / "models"

    @property
    def media_root(self) -> Path:
        return self.data_dir / "media"

    @property
    def voices_root(self) -> Path:
        """Recordings that cloned voices are made from. Kept apart from media: nothing here can be downloaded."""
        return self.data_dir / "voices"

    @property
    def listening_root(self) -> Path:
        return self.data_dir / "listening"

    @property
    def work_root(self) -> Path:
        return self.data_dir / "work"

    @cached_property
    def app_secret(self) -> str:
        if self.secret_key:
            if len(self.secret_key) < 32:
                raise RuntimeError("VE_SECRET_KEY must be at least 32 characters")
            return self.secret_key
        path = self.data_dir / "secret.key"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        try:
            # O_EXCL: the API and the worker may both start first.
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(secrets.token_urlsafe(48))
        except FileExistsError:
            pass
        value = path.read_text().strip()
        if len(value) < 32:
            raise RuntimeError(f"{path} is empty or damaged; set VE_SECRET_KEY")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
