import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
_preset = "baseline"


def set_preset(name: str) -> None:
    """Задаёт активный пресет конфигурации для процесса."""
    global _preset
    _preset = name


def _merge(base: dict, overlay: dict) -> dict:
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge(base[key], value)
        else:
            base[key] = value
    return base


def load_config(preset: str | None = None) -> dict:
    """Собирает конфиг из conf/config.yaml, пресета и окружения."""
    preset = preset or _preset
    cfg = yaml.safe_load((ROOT / "conf" / "config.yaml").read_text(encoding="utf-8"))
    if preset != "baseline":
        overlay = yaml.safe_load(
            (ROOT / "conf" / "preset" / f"{preset}.yaml").read_text(encoding="utf-8"))
        _merge(cfg, overlay or {})
    if os.environ.get("LLM_MODEL"):
        cfg["model"]["name"] = os.environ["LLM_MODEL"]
    if os.environ.get("EMBEDDING_MODEL"):
        cfg["embeddings"]["name"] = os.environ["EMBEDDING_MODEL"]
    return cfg