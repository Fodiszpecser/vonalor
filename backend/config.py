from __future__ import annotations

import json
import os
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
CONFIG_PATH = DATA_DIR / "config.json"
PROFILE_PATH = DATA_DIR / "driver_profile.json"
DB_PATH = DATA_DIR / "sessions.db"
ENV_PATH = BASE_DIR / ".env"

DEFAULT_THRESHOLDS = {
    "early_threshold_sec": -90,
    "hard_brake_mps2": -2.8,
    "hard_accel_mps2": 2.5,
    "high_lateral_g": 0.35,
}

CONFIG_KEYS = [
    "nvidia_api_key",
    "nvidia_base_url",
    "nvidia_model",
    "reasoning_effort",
    "app_lang",
    "host",
    "port",
    "udp_port",
    "thresholds",
]


def _ensure_data_dir() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def _env_defaults() -> Dict[str, Any]:
    load_dotenv(ENV_PATH)
    return {
        "nvidia_api_key": os.getenv("NVIDIA_API_KEY", ""),
        "nvidia_base_url": os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1"),
        "nvidia_model": os.getenv("NVIDIA_MODEL", "moonshotai/kimi-k3.1-pro"),
        "reasoning_effort": os.getenv("REASONING_EFFORT", "low"),
        "app_lang": os.getenv("APP_LANG", "hu"),
        "host": os.getenv("HOST", "0.0.0.0"),
        "port": int(os.getenv("PORT", "8080")),
        "udp_port": int(os.getenv("UDP_PORT", "9876")),
        "thresholds": deepcopy(DEFAULT_THRESHOLDS),
    }


def _merge_config(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    merged = deepcopy(base)
    for key in CONFIG_KEYS:
        if key not in override:
            continue
        if key == "thresholds" and isinstance(override.get("thresholds"), dict):
            thresholds = deepcopy(merged.get("thresholds", {}))
            for t_key, t_val in override["thresholds"].items():
                if t_key in DEFAULT_THRESHOLDS:
                    thresholds[t_key] = t_val
            merged["thresholds"] = thresholds
        else:
            merged[key] = override[key]
    # ensure types/defaults
    merged["port"] = int(merged.get("port", 8080))
    merged["udp_port"] = int(merged.get("udp_port", 9876))
    merged["app_lang"] = "en" if str(merged.get("app_lang", "hu")).lower() == "en" else "hu"
    merged.setdefault("thresholds", deepcopy(DEFAULT_THRESHOLDS))
    for k, v in DEFAULT_THRESHOLDS.items():
        merged["thresholds"].setdefault(k, v)
    return merged


def load_config() -> Dict[str, Any]:
    _ensure_data_dir()
    defaults = _env_defaults()
    if CONFIG_PATH.exists():
        try:
            with CONFIG_PATH.open("r", encoding="utf-8") as f:
                stored = json.load(f)
            if not isinstance(stored, dict):
                stored = {}
        except Exception:
            stored = {}
        config = _merge_config(defaults, stored)
    else:
        config = defaults
        save_config(config)
    # Always keep file in sync with normalized shape
    save_config(config)
    return config


def save_config(config: Dict[str, Any]) -> Dict[str, Any]:
    _ensure_data_dir()
    normalized = _merge_config(_env_defaults(), config)
    with CONFIG_PATH.open("w", encoding="utf-8") as f:
        json.dump(normalized, f, ensure_ascii=False, indent=2)
    return normalized


def public_config(config: Dict[str, Any]) -> Dict[str, Any]:
    # Never expose the real key to the frontend; only whether it is set.
    key = str(config.get("nvidia_api_key", "") or "")
    configured = bool(key) and not key.startswith("PASTE_") and key != "nvapi-YOUR_KEY_HERE"
    return {
        "nvidia_api_key_set": configured,
        "nvidia_api_key_masked": _mask_key(key) if configured else "",
        "nvidia_base_url": config.get("nvidia_base_url", ""),
        "nvidia_model": config.get("nvidia_model", ""),
        "reasoning_effort": config.get("reasoning_effort", ""),
        "app_lang": config.get("app_lang", "hu"),
        "host": config.get("host", "0.0.0.0"),
        "port": config.get("port", 8080),
        "udp_port": config.get("udp_port", 9876),
        "thresholds": config.get("thresholds", deepcopy(DEFAULT_THRESHOLDS)),
    }


def _mask_key(key: str) -> str:
    if len(key) <= 10:
        return "*" * len(key)
    return key[:6] + "..." + key[-4:]
