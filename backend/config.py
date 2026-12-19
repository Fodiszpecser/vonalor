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

DEFAULT_THRESHOLDS: Dict[str, float] = {
    "early_threshold_sec": -90.0,
    "hard_brake_mps2": -2.8,
    "hard_accel_mps2": 2.5,
    "high_lateral_g": 0.35,
}

DEFAULT_CONFIG: Dict[str, Any] = {
    "nvidia_api_key": "",
    "nvidia_base_url": "https://integrate.api.nvidia.com/v1",
    "nvidia_model": "nvidia/nemotron-3.5-lightning-30b-a3b",
    "reasoning_effort": "",
    "app_lang": "hu",
    "host": "0.0.0.0",
    "port": 8080,
    "udp_port": 9876,
    "layover_sec": 600,
    "thresholds": deepcopy(DEFAULT_THRESHOLDS),
}


def _env_defaults() -> Dict[str, Any]:
    load_dotenv(ENV_PATH)
    return {
        "nvidia_api_key": os.getenv("NVIDIA_API_KEY", ""),
        "nvidia_base_url": os.getenv("NVIDIA_BASE_URL", DEFAULT_CONFIG["nvidia_base_url"]),
        "nvidia_model": os.getenv("NVIDIA_MODEL", DEFAULT_CONFIG["nvidia_model"]),
        "reasoning_effort": os.getenv("REASONING_EFFORT", ""),
        "app_lang": os.getenv("APP_LANG", "hu"),
        "host": os.getenv("HOST", "0.0.0.0"),
        "port": int(os.getenv("PORT", "8080")),
        "udp_port": int(os.getenv("UDP_PORT", "9876")),
        "layover_sec": int(os.getenv("LAYOVER_SEC", str(DEFAULT_CONFIG.get("layover_sec", 600)))),
    }


def _coerce_config(raw: Dict[str, Any]) -> Dict[str, Any]:
    config = deepcopy(DEFAULT_CONFIG)
    config.update(_env_defaults())
    if isinstance(raw, dict):
        for key in DEFAULT_CONFIG:
            if key in raw and raw[key] is not None:
                config[key] = raw[key]
    thresholds = deepcopy(DEFAULT_THRESHOLDS)
    incoming = config.get("thresholds")
    if isinstance(incoming, dict):
        for key in thresholds:
            if incoming.get(key) is not None:
                try:
                    thresholds[key] = float(incoming[key])
                except (TypeError, ValueError):
                    pass
    config["thresholds"] = thresholds
    if config.get("app_lang") not in ("hu", "en"):
        config["app_lang"] = "hu"
    try:
        config["port"] = int(config["port"])
        config["udp_port"] = int(config["udp_port"])
    except (TypeError, ValueError):
        config["port"] = 8080
        config["udp_port"] = 9876
    return config


def load_config() -> Dict[str, Any]:
    raw: Dict[str, Any] = {}
    if CONFIG_PATH.exists():
        try:
            loaded = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                raw = loaded
        except Exception as exc:
            print(f"[config] could not read {CONFIG_PATH}: {exc}")
    return _coerce_config(raw)


def save_config(config: Dict[str, Any]) -> Dict[str, Any]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    clean = _coerce_config(config)
    CONFIG_PATH.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
    return clean


def public_config(config: Dict[str, Any]) -> Dict[str, Any]:
    safe = deepcopy(config)
    key = str(safe.get("nvidia_api_key") or "")
    safe["nvidia_api_key_configured"] = bool(key) and not key.startswith("PASTE_")
    safe["nvidia_api_key"] = "" if not key else ("*" * min(len(key), 8))
    return safe


def load_locale(lang: str) -> Dict[str, Any]:
    code = "en" if str(lang or "").lower() == "en" else "hu"
    path = BASE_DIR / "backend" / "locales" / f"{code}.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}
