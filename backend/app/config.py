"""Environment-driven configuration for the OpenFrame Studio backend."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

EngineMode = Literal["ltx25", "demo"]


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    host: str = "0.0.0.0"
    port: int = 8000
    engine_mode: EngineMode = "ltx25"
    # Self-hosted LTX-2.5 settings (used when ENGINE_MODE=ltx25)
    model_id: str = "Lightricks/LTX-2.5-Diffusers"
    torch_dtype: str = "bfloat16"
    device: str = "cuda"
    enable_cpu_offload: bool = True
    enable_vae_tiling: bool = True
    use_dev_transformer: bool = False

    # Seedance 2.5 Ark-compatible API settings (used when ENGINE_MODE=seedance25)
    seedance_base_url: str = "https://ark.ap-southeast.bytepluses.com/api/v3"
    seedance_model_id: str = "dreamina-seedance-2-5-260628"
    # Name of the environment variable holding your provider API key (never commit the secret itself).
    seedance_api_key_env: str = "ARK_API_KEY"
    seedance_watermark: bool = False
    seedance_poll_interval_seconds: float = 5.0
    seedance_timeout_seconds: float = 900.0

    # Directories for job metadata, uploads, and rendered MP4 outputs
    data_dir: Path = field(default_factory=lambda: Path("data"))
    output_dir: Path = field(default_factory=lambda: Path("outputs"))
    upload_dir: Path = field(default_factory=lambda: Path("uploads"))

    # External binaries used for stitching and optional frame interpolation
    ffmpeg_bin: str = "ffmpeg"
    ffprobe_bin: str = "ffprobe"
    rife_bin: str = "rife-ncnn-vulkan"
    rife_model: str = "rife-v4.6"

    # Server guardrails
    max_duration_seconds: int = 120
    min_duration_seconds: int = 4
    max_chunk_seconds: int = 20
    max_upload_mb: int = 20
    max_jobs_retained: int = 100
    # Optional bearer token if the user exposes their self-hosted server on the internet.
    # Leave empty for zero-auth LAN/Tailscale usage.
    auth_token: str | None = None
    cors_origins: tuple[str, ...] = ("*",)

    def resolve_seedance_api_key(self) -> str | None:
        key_name = self.seedance_api_key_env.strip()
        if not key_name:
            return None
        val = os.getenv(key_name, "").strip()
        return val or None

    @classmethod
    def from_env(cls) -> "Settings":
        mode_raw = os.getenv("ENGINE_MODE", "ltx25").strip().lower()
        if mode_raw not in {"ltx25", "seedance25", "demo"}:
            raise ValueError(
                f"Unsupported ENGINE_MODE '{mode_raw}'. Use 'ltx25', 'seedance25', or 'demo'."
            )
        default_chunk_max = 30 if mode_raw == "seedance25" else 20
        token = os.getenv("SERVER_AUTH_TOKEN", "").strip() or None
        origins_raw = os.getenv("CORS_ORIGINS", "*").strip()
        origins = tuple(o.strip() for o in origins_raw.split(",") if o.strip()) or ("*",)
        poll_raw = os.getenv("SEEDANCE_POLL_INTERVAL_SECONDS", "5.0").strip()
        timeout_raw = os.getenv("SEEDANCE_TIMEOUT_SECONDS", "900.0").strip()
        return cls(
            host=os.getenv("HOST", "0.0.0.0").strip(),
            port=_env_int("PORT", 8000),
            engine_mode=mode_raw,  # type: ignore[arg-type]
            model_id=os.getenv("LTX_MODEL_ID", "Lightricks/LTX-2.5-Diffusers").strip(),
            torch_dtype=os.getenv("LTX_TORCH_DTYPE", "bfloat16").strip(),
            device=os.getenv("LTX_DEVICE", "cuda").strip(),
            enable_cpu_offload=_env_bool("LTX_CPU_OFFLOAD", True),
            enable_vae_tiling=_env_bool("LTX_VAE_TILING", True),
            use_dev_transformer=_env_bool("LTX_USE_DEV_TRANSFORMER", False),
            seedance_base_url=os.getenv(
                "SEEDANCE_BASE_URL", "https://ark.ap-southeast.bytepluses.com/api/v3"
            ).strip().rstrip("/"),
            seedance_model_id=os.getenv(
                "SEEDANCE_MODEL_ID", "dreamina-seedance-2-5-260628"
            ).strip(),
            seedance_api_key_env=os.getenv("SEEDANCE_API_KEY_ENV", "ARK_API_KEY").strip(),
            seedance_watermark=_env_bool("SEEDANCE_WATERMARK", False),
            seedance_poll_interval_seconds=max(1.0, float(poll_raw or "5.0")),
            seedance_timeout_seconds=max(30.0, float(timeout_raw or "900.0")),
            data_dir=Path(os.getenv("DATA_DIR", "data")),
            output_dir=Path(os.getenv("OUTPUT_DIR", "outputs")),
            upload_dir=Path(os.getenv("UPLOAD_DIR", "uploads")),
            ffmpeg_bin=os.getenv("FFMPEG_BIN", "ffmpeg").strip(),
            ffprobe_bin=os.getenv("FFPROBE_BIN", "ffprobe").strip(),
            rife_bin=os.getenv("RIFE_BIN", "rife-ncnn-vulkan").strip(),
            rife_model=os.getenv("RIFE_MODEL", "rife-v4.6").strip(),
            max_duration_seconds=_env_int("MAX_DURATION_SECONDS", 120),
            min_duration_seconds=_env_int("MIN_DURATION_SECONDS", 4),
            max_chunk_seconds=_env_int("MAX_CHUNK_SECONDS", default_chunk_max),
            max_upload_mb=_env_int("MAX_UPLOAD_MB", 20),
            max_jobs_retained=_env_int("MAX_JOBS_RETAINED", 100),
            auth_token=token,
            cors_origins=origins,
        )

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.upload_dir.mkdir(parents=True, exist_ok=True)
