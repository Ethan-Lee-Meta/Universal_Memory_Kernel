from __future__ import annotations
import os
from dataclasses import dataclass
from pathlib import Path

@dataclass(frozen=True)
class Settings:
    umk_root: Path
    auth_enabled: bool = False
    auth_token: str = ""
    vector_enabled: bool = True
    graph_enabled: bool = False
    temporal_enabled: bool = False
    deep_retrieve_enabled: bool = False
    cache_enabled: bool = True
    replay_enabled: bool = True
    metrics_enabled: bool = True
    activation_cache_enabled: bool = True

def _env_flag(name: str, default: bool = False) -> bool:
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in ("1", "true", "yes", "y", "on")

def load_settings() -> Settings:
    v = os.environ.get("UMK_ROOT", "").strip()
    if not v:
        raise RuntimeError("UMK_ROOT is required (must point to the server's UMK_ROOT directory).")
    auth_token = os.environ.get("UMK_API_TOKEN", "").strip()
    auth_enabled = _env_flag("UMK_AUTH_ENABLED", bool(auth_token))
    return Settings(
        umk_root=Path(v),
        auth_enabled=auth_enabled,
        auth_token=auth_token,
        vector_enabled=_env_flag("UMK_VECTOR_SEARCH_ENABLED", True),
        graph_enabled=_env_flag("UMK_GRAPH_ENABLED", False),
        temporal_enabled=_env_flag("UMK_TEMPORAL_ENABLED", False),
        deep_retrieve_enabled=_env_flag("UMK_DEEP_RETRIEVE_ENABLED", False),
        cache_enabled=_env_flag("UMK_CACHE_ENABLED", True),
        replay_enabled=_env_flag("UMK_REPLAY_ENABLED", True),
        metrics_enabled=_env_flag("UMK_METRICS_ENABLED", True),
        activation_cache_enabled=_env_flag("UMK_ACTIVATION_CACHE_ENABLED", True),
    )
