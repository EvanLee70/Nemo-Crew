from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
from typing import Mapping

from dotenv import dotenv_values, load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
ENV_PATH = PROJECT_ROOT / ".env"


def _path_setting(value: str, base_dir: Path) -> Path:
    path = Path(value).expanduser()
    return path.resolve() if path.is_absolute() else (base_dir / path).resolve()


@dataclass(frozen=True)
class Settings:
    openai_api_key: str
    crew_model: str
    products_dir: Path
    db_path: Path
    telegram_bot_token: str
    api_base: str

    @property
    def healthcheck_url(self) -> str:
        return f"{self.api_base}/api/health"

    @classmethod
    def from_env(
        cls,
        dotenv_path: str | Path | None = None,
        environ: Mapping[str, str] | None = None,
    ) -> "Settings":
        config_path = Path(dotenv_path) if dotenv_path else ENV_PATH
        if environ is None:
            load_dotenv(config_path)
            values = dict(os.environ)
        else:
            values = {
                key: value
                for key, value in dotenv_values(config_path).items()
                if value is not None
            }
            values.update(environ)
        base_dir = config_path.parent.resolve()
        return cls(
            openai_api_key=values.get("OPENAI_API_KEY", ""),
            crew_model=values.get("CREW_MODEL", "gpt-4o-mini"),
            products_dir=_path_setting(
                values.get("PRODUCTS_DIR", "products"),
                base_dir,
            ),
            db_path=_path_setting(
                values.get("NEMO_CREW_DB", "data/nemo_crew.db"),
                base_dir,
            ),
            telegram_bot_token=values.get("TELEGRAM_BOT_TOKEN", ""),
            api_base=values.get("NEMO_CREW_API", "http://127.0.0.1:8000").rstrip("/"),
        )


settings = Settings.from_env()

PRODUCTS_DIR = settings.products_dir


def _model() -> str:
    return settings.crew_model
