from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

ModelTier = Literal["low", "mid", "high", "diffusion", "ultra", "router"]
BASE_MODEL_TIERS: tuple[ModelTier, ...] = ("low", "mid", "high")
BETA_MODEL_TIERS: tuple[ModelTier, ...] = ("diffusion", "ultra", "router")
MODEL_TIERS: tuple[ModelTier, ...] = ("diffusion",) + BASE_MODEL_TIERS + ("ultra", "router")
QUOTA_MODEL_TIERS: tuple[ModelTier, ...] = ("high", "ultra")
DEFAULT_MODEL_TIER: ModelTier = "mid"
HIGH_TIER_DAILY_LIMIT = 20
DEFAULT_BASE_URL = "https://rinkoai.com/v1"
DEFAULT_MODEL = "gpt-5.5"
DIFFUSION_BASE_URL = "https://api.inceptionlabs.ai/v1"
DIFFUSION_MODEL = "mercury-2"


def load_local_env() -> None:
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text().splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_local_env()


@dataclass(frozen=True)
class ModelTierConfig:
    tier: ModelTier
    api_key: str | None
    base_url: str
    model: str

    @property
    def configured(self) -> bool:
        return bool(self.api_key)


def normalize_model_tier(value: str | None, beta_enabled: bool = False) -> ModelTier:
    allowed = MODEL_TIERS if beta_enabled else BASE_MODEL_TIERS
    if value in allowed:
        return value
    return DEFAULT_MODEL_TIER


def is_quota_model_tier(tier: ModelTier) -> bool:
    return tier in QUOTA_MODEL_TIERS


def visible_model_tiers(beta_enabled: bool) -> tuple[ModelTier, ...]:
    return MODEL_TIERS if beta_enabled else BASE_MODEL_TIERS


def get_model_config(tier: ModelTier) -> ModelTierConfig:
    upper = tier.upper()
    api_key = os.getenv(f"ALTLIFE_MODEL_{upper}_API_KEY") or os.getenv(f"ALTLIFE_MODEL_{upper}_KEY")
    base_url = os.getenv(f"ALTLIFE_MODEL_{upper}_BASE_URL") or os.getenv(f"ALTLIFE_MODEL_{upper}_URL")
    model = os.getenv(f"ALTLIFE_MODEL_{upper}_MODEL") or os.getenv(f"ALTLIFE_MODEL_{upper}_NAME")

    if tier in ("mid", "high", "ultra", "router"):
        api_key = api_key or os.getenv("OPENAI_API_KEY")
        base_url = base_url or os.getenv("OPENAI_BASE_URL")
        model = model or os.getenv("OPENAI_MODEL")

    if tier == "diffusion":
        api_key = api_key or os.getenv("INCEPTION_API_KEY")

    try:
        from . import store

        override = store.get_model_config_override(tier)
    except Exception:
        override = None
    if override and not override.get("enabled"):
        api_key = None
    elif override:
        api_key = override.get("api_key") or api_key
        base_url = override.get("base_url") or base_url
        model = override.get("model") or model

    default_base = DIFFUSION_BASE_URL if tier == "diffusion" else DEFAULT_BASE_URL
    default_model = DIFFUSION_MODEL if tier == "diffusion" else DEFAULT_MODEL

    return ModelTierConfig(
        tier=tier,
        api_key=api_key,
        base_url=base_url or default_base,
        model=model or default_model,
    )
