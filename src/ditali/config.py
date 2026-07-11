from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

from platformdirs import user_cache_dir, user_config_dir

APP_NAME = "ditali"
DEFAULT_MODEL = "gemma3:12b"
DEFAULT_HOST = "http://localhost:11434"


class ConfigError(Exception):
    pass


@dataclass
class Config:
    model: str = DEFAULT_MODEL
    ollama_host: str = DEFAULT_HOST


def config_path() -> Path:
    return Path(user_config_dir(APP_NAME)) / "config.toml"


def cache_dir() -> Path:
    return Path(user_cache_dir(APP_NAME))


def load_config(path: Path | None = None) -> Config:
    path = path or config_path()
    if not path.exists():
        return Config()
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"File cấu hình lỗi cú pháp: {path} ({error})") from error
    return Config(
        model=data.get("model", DEFAULT_MODEL),
        ollama_host=data.get("ollama_host", DEFAULT_HOST),
    )
