"""Environment-driven multi-provider configuration for Seedance 2.6, HappyWan Prime,
Kling 4.5 Preview, PixVerse V7, optional AI Director chatbot agent, and opt-in demo mode.

Secrets are NEVER hardcoded, stored, or returned by the API — only environment variable
*names* are configurable (and persisted in data/provider_keys.json if customized via UI).
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

ProviderId = Literal["seedance26", "happywan_prime", "kling_4_5", "pixverse_v7", "demo"]
VALID_PROVIDERS: tuple[ProviderId, ...] = (
    "seedance26",
    "happywan_prime",
    "kling_4_5",
    "pixverse_v7",
    "demo",
)
REAL_VIDEO_PROVIDERS: tuple[ProviderId, ...] = (
    "seedance26",
    "happywan_prime",
    "kling_4_5",
    "pixverse_v7",
)

KEY_ENV_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{1,63}$")
FORBIDDEN_ENV_NAMES = frozenset(
    {
        "PATH",
        "HOME",
        "USER",
        "SHELL",
        "PWD",
        "OLDPWD",
        "TERM",
        "LANG",
        "LC_ALL",
        "PYTHONPATH",
        "LD_LIBRARY_PATH",
        "SERVER_AUTH_TOKEN",
        "CORS_ORIGINS",
    }
)


def validate_key_env_name(name: str) -> str:
    cleaned = name.strip()
    if not KEY_ENV_NAME_RE.match(cleaned):
        raise ValueError(
            "API key environment variable name must start with a letter/underscore "
            "and contain only letters, digits, and underscores (2-64 chars)."
        )
    if cleaned.upper() in FORBIDDEN_ENV_NAMES:
        raise ValueError(f"Environment variable name '{cleaned}' is reserved and cannot be used.")
    return cleaned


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
class ProviderDefaults:
    provider: ProviderId
    display_name: str
    vendor: str
    base_url: str
    model_id: str
    api_key_env: str
    min_chunk_seconds: int
    max_chunk_seconds: int
    resolutions: tuple[str, ...]
    supports_last_frame_chain: bool
    watermark: bool = False


@dataclass
class Settings:
    host: str = "0.0.0.0"
    port: int = 8000
    default_provider: ProviderId = "seedance26"
    enable_demo_provider: bool = False

    # Directories for metadata, uploads, and rendered MP4 outputs
    data_dir: Path = field(default_factory=lambda: Path("data"))
    output_dir: Path = field(default_factory=lambda: Path("outputs"))
    upload_dir: Path = field(default_factory=lambda: Path("uploads"))

    # External binaries used for stitching and optional frame interpolation
    ffmpeg_bin: str = "ffmpeg"
    ffprobe_bin: str = "ffprobe"
    rife_bin: str = "rife-ncnn-vulkan"
    rife_model: str = "rife-v4.6"

    # Polling & guardrails
    poll_interval_seconds: float = 5.0
    task_timeout_seconds: float = 900.0
    min_duration_seconds: int = 4
    max_duration_seconds: int = 120
    max_upload_mb: int = 20
    max_jobs_retained: int = 100

    # Optional server bearer token (leave blank for LAN/Tailscale use)
    auth_token: str | None = None
    cors_origins: tuple[str, ...] = ("*",)

    # AI Director Chatbot Agent settings (OpenAI-compatible /chat/completions).
    # Falls back to built-in local storyboard planner when the named key env var is unset.
    chatbot_base_url: str = "https://api.openai.com/v1"
    chatbot_model: str = "gpt-4o-mini"
    chatbot_api_key_env: str = "OPENAI_API_KEY"

    # Per-provider configs keyed by ProviderId
    providers: dict[ProviderId, ProviderDefaults] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.providers:
            self.providers = {
                "seedance26": ProviderDefaults(
                    provider="seedance26",
                    display_name="Seedance 2.6",
                    vendor="ByteDance (ModelArk / Ark)",
                    base_url="https://ark.ap-southeast.bytepluses.com/api/v3",
                    model_id="dreamina-seedance-2-6-261215",
                    api_key_env="ARK_API_KEY",
                    min_chunk_seconds=4,
                    max_chunk_seconds=30,
                    resolutions=("720p", "1080p", "4k"),
                    supports_last_frame_chain=True,
                ),
                "happywan_prime": ProviderDefaults(
                    provider="happywan_prime",
                    display_name="HappyWan Prime",
                    vendor="Alibaba Cloud Model Studio",
                    base_url="https://ap-southeast-1.maas.qwencloudapi.com",
                    model_id="happywan-prime",
                    api_key_env="DASHSCOPE_API_KEY",
                    min_chunk_seconds=2,
                    max_chunk_seconds=45,
                    resolutions=("480p", "720p", "1080p"),
                    supports_last_frame_chain=True,
                ),
                "kling_4_5": ProviderDefaults(
                    provider="kling_4_5",
                    display_name="Kling 4.5",
                    vendor="Kuaishou Kling AI",
                    base_url="https://api-singapore.klingai.com",
                    model_id="kling-4.5-preview",
                    api_key_env="KLING_API_KEY",
                    min_chunk_seconds=3,
                    max_chunk_seconds=45,
                    resolutions=("480p", "1080p"),
                    supports_last_frame_chain=True,
                ),
                "pixverse_v7": ProviderDefaults(
                    provider="pixverse_v7",
                    display_name="PixVerse V7",
                    vendor="AIsphere PixVerse",
                    base_url="https://app-api.pixverse.ai",
                    model_id="v7",
                    api_key_env="PIXVERSE_API_KEY",
                    min_chunk_seconds=3,
                    max_chunk_seconds=60,
                    resolutions=("480p", "720p", "1080p", "2k"),
                    supports_last_frame_chain=True,
                ),
                "demo": ProviderDefaults(
                    provider="demo",
                    display_name="Demo Pattern",
                    vendor="Local FFmpeg (synthetic)",
                    base_url="local://ffmpeg",
                    model_id="synthetic-demo-pattern",
                    api_key_env="",
                    min_chunk_seconds=4,
                    max_chunk_seconds=60,
                    resolutions=("480p", "720p", "1080p"),
                    supports_last_frame_chain=False,
                ),
            }

    @classmethod
    def from_env(cls) -> "Settings":
        # Backwards-compat: accept DEFAULT_PROVIDER or legacy ENGINE_MODE (and seedance25 alias).
        raw_default = (os.getenv("DEFAULT_PROVIDER") or os.getenv("ENGINE_MODE") or "seedance26").strip().lower()
        if raw_default == "seedance25":
            raw_default = "seedance26"
        if raw_default not in VALID_PROVIDERS:
            raise ValueError(
                f"Unsupported DEFAULT_PROVIDER '{raw_default}'. Use one of {VALID_PROVIDERS}."
            )
        enable_demo = _env_bool("ENABLE_DEMO_PROVIDER", raw_default == "demo")
        token = os.getenv("SERVER_AUTH_TOKEN", "").strip() or None
        origins_raw = os.getenv("CORS_ORIGINS", "*").strip()
        origins = tuple(o.strip() for o in origins_raw.split(",") if o.strip()) or ("*",)

        poll_raw = os.getenv("POLL_INTERVAL_SECONDS") or os.getenv("SEEDANCE_POLL_INTERVAL_SECONDS") or "5.0"
        timeout_raw = os.getenv("TASK_TIMEOUT_SECONDS") or os.getenv("SEEDANCE_TIMEOUT_SECONDS") or "900.0"

        providers: dict[ProviderId, ProviderDefaults] = {
            "seedance26": ProviderDefaults(
                provider="seedance26",
                display_name="Seedance 2.6",
                vendor="ByteDance (ModelArk / Ark)",
                base_url=os.getenv(
                    "SEEDANCE_BASE_URL", "https://ark.ap-southeast.bytepluses.com/api/v3"
                ).strip().rstrip("/"),
                model_id=os.getenv("SEEDANCE_MODEL_ID", "dreamina-seedance-2-6-261215").strip(),
                api_key_env=validate_key_env_name(os.getenv("SEEDANCE_API_KEY_ENV", "ARK_API_KEY")),
                min_chunk_seconds=4,
                max_chunk_seconds=30,
                resolutions=("720p", "1080p", "4k"),
                supports_last_frame_chain=True,
                watermark=_env_bool("SEEDANCE_WATERMARK", False),
            ),
            "happywan_prime": ProviderDefaults(
                provider="happywan_prime",
                display_name="HappyWan Prime",
                vendor="Alibaba Cloud Model Studio",
                base_url=os.getenv(
                    "HAPPYWAN_BASE_URL", "https://ap-southeast-1.maas.qwencloudapi.com"
                ).strip().rstrip("/"),
                model_id=os.getenv("HAPPYWAN_MODEL_ID", "happywan-prime").strip(),
                api_key_env=validate_key_env_name(os.getenv("HAPPYWAN_API_KEY_ENV", "DASHSCOPE_API_KEY")),
                min_chunk_seconds=2,
                max_chunk_seconds=45,
                resolutions=("480p", "720p", "1080p"),
                supports_last_frame_chain=True,
            ),
            "kling_4_5": ProviderDefaults(
                provider="kling_4_5",
                display_name="Kling 4.5",
                vendor="Kuaishou Kling AI",
                base_url=os.getenv("KLING_BASE_URL", "https://api-singapore.klingai.com").strip().rstrip("/"),
                model_id=os.getenv("KLING_MODEL_ID", "kling-4.5-preview").strip(),
                api_key_env=validate_key_env_name(os.getenv("KLING_API_KEY_ENV", "KLING_API_KEY")),
                min_chunk_seconds=3,
                max_chunk_seconds=45,
                resolutions=("480p", "1080p"),
                supports_last_frame_chain=True,
                watermark=_env_bool("KLING_WATERMARK", False),
            ),
            "pixverse_v7": ProviderDefaults(
                provider="pixverse_v7",
                display_name="PixVerse V7",
                vendor="AIsphere PixVerse",
                base_url=os.getenv("PIXVERSE_BASE_URL", "https://app-api.pixverse.ai").strip().rstrip("/"),
                model_id=os.getenv("PIXVERSE_MODEL_ID", "v7").strip(),
                api_key_env=validate_key_env_name(os.getenv("PIXVERSE_API_KEY_ENV", "PIXVERSE_API_KEY")),
                min_chunk_seconds=3,
                max_chunk_seconds=60,
                resolutions=("480p", "720p", "1080p", "2k"),
                supports_last_frame_chain=True,
            ),
            "demo": ProviderDefaults(
                provider="demo",
                display_name="Demo Pattern",
                vendor="Local FFmpeg (synthetic)",
                base_url="local://ffmpeg",
                model_id="synthetic-demo-pattern",
                api_key_env="",
                min_chunk_seconds=4,
                max_chunk_seconds=60,
                resolutions=("480p", "720p", "1080p"),
                supports_last_frame_chain=False,
            ),
        }

        cfg = cls(
            host=os.getenv("HOST", "0.0.0.0").strip(),
            port=_env_int("PORT", 8000),
            default_provider=raw_default,  # type: ignore[arg-type]
            enable_demo_provider=enable_demo,
            data_dir=Path(os.getenv("DATA_DIR", "data")),
            output_dir=Path(os.getenv("OUTPUT_DIR", "outputs")),
            upload_dir=Path(os.getenv("UPLOAD_DIR", "uploads")),
            ffmpeg_bin=os.getenv("FFMPEG_BIN", "ffmpeg").strip(),
            ffprobe_bin=os.getenv("FFPROBE_BIN", "ffprobe").strip(),
            rife_bin=os.getenv("RIFE_BIN", "rife-ncnn-vulkan").strip(),
            rife_model=os.getenv("RIFE_MODEL", "rife-v4.6").strip(),
            poll_interval_seconds=max(1.0, float(poll_raw.strip())),
            task_timeout_seconds=max(30.0, float(timeout_raw.strip())),
            min_duration_seconds=_env_int("MIN_DURATION_SECONDS", 4),
            max_duration_seconds=_env_int("MAX_DURATION_SECONDS", 120),
            max_upload_mb=_env_int("MAX_UPLOAD_MB", 20),
            max_jobs_retained=_env_int("MAX_JOBS_RETAINED", 100),
            auth_token=token,
            cors_origins=origins,
            chatbot_base_url=os.getenv("CHATBOT_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/"),
            chatbot_model=os.getenv("CHATBOT_MODEL", "gpt-4o-mini").strip(),
            chatbot_api_key_env=validate_key_env_name(os.getenv("CHATBOT_API_KEY_ENV", "OPENAI_API_KEY")),
            providers=providers,
        )
        cfg.load_provider_key_overrides()
        return cfg

    def _overrides_path(self) -> Path:
        return self.data_dir / "provider_keys.json"

    def load_provider_key_overrides(self) -> None:
        path = self._overrides_path()
        if not path.exists():
            return
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return
        if not isinstance(raw, dict):
            return
        for key, item in raw.items():
            if not isinstance(item, dict):
                continue
            if key == "chatbot":
                env_name = item.get("api_key_env")
                if isinstance(env_name, str) and env_name.strip():
                    try:
                        self.chatbot_api_key_env = validate_key_env_name(env_name)
                    except ValueError:
                        pass
                if isinstance(item.get("base_url"), str) and item["base_url"].strip():
                    self.chatbot_base_url = item["base_url"].strip().rstrip("/")
                if isinstance(item.get("model_id"), str) and item["model_id"].strip():
                    self.chatbot_model = item["model_id"].strip()
                continue
            if key in self.providers and key != "demo":
                cur = self.providers[key]  # type: ignore[index]
                new_env = cur.api_key_env
                if isinstance(item.get("api_key_env"), str) and item["api_key_env"].strip():
                    try:
                        new_env = validate_key_env_name(item["api_key_env"])
                    except ValueError:
                        pass
                new_url = (
                    item["base_url"].strip().rstrip("/")
                    if isinstance(item.get("base_url"), str) and item["base_url"].strip()
                    else cur.base_url
                )
                new_model = (
                    item["model_id"].strip()
                    if isinstance(item.get("model_id"), str) and item["model_id"].strip()
                    else cur.model_id
                )
                self.providers[key] = ProviderDefaults(  # type: ignore[index]
                    provider=cur.provider,
                    display_name=cur.display_name,
                    vendor=cur.vendor,
                    base_url=new_url,
                    model_id=new_model,
                    api_key_env=new_env,
                    min_chunk_seconds=cur.min_chunk_seconds,
                    max_chunk_seconds=cur.max_chunk_seconds,
                    resolutions=cur.resolutions,
                    supports_last_frame_chain=cur.supports_last_frame_chain,
                    watermark=cur.watermark,
                )

    def update_provider_config(
        self,
        target: str,
        api_key_env: str,
        base_url: str | None = None,
        model_id: str | None = None,
    ) -> None:
        """Persist a custom API key env-var *name* (plus optional base URL / model ID). Never stores secrets."""
        clean_env = validate_key_env_name(api_key_env)
        if target == "chatbot":
            self.chatbot_api_key_env = clean_env
            if base_url and base_url.strip():
                self.chatbot_base_url = base_url.strip().rstrip("/")
            if model_id and model_id.strip():
                self.chatbot_model = model_id.strip()
        elif target in self.providers and target != "demo":
            cur = self.providers[target]  # type: ignore[index]
            self.providers[target] = ProviderDefaults(  # type: ignore[index]
                provider=cur.provider,
                display_name=cur.display_name,
                vendor=cur.vendor,
                base_url=base_url.strip().rstrip("/") if base_url and base_url.strip() else cur.base_url,
                model_id=model_id.strip() if model_id and model_id.strip() else cur.model_id,
                api_key_env=clean_env,
                min_chunk_seconds=cur.min_chunk_seconds,
                max_chunk_seconds=cur.max_chunk_seconds,
                resolutions=cur.resolutions,
                supports_last_frame_chain=cur.supports_last_frame_chain,
                watermark=cur.watermark,
            )
        else:
            raise ValueError(f"Unknown provider target '{target}'.")

        self.ensure_dirs()
        path = self._overrides_path()
        data: dict[str, dict[str, str]] = {}
        if path.exists():
            try:
                existing = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(existing, dict):
                    data = existing
            except Exception:
                pass
        if target == "chatbot":
            data["chatbot"] = {
                "api_key_env": self.chatbot_api_key_env,
                "base_url": self.chatbot_base_url,
                "model_id": self.chatbot_model,
            }
        else:
            cfg = self.providers[target]  # type: ignore[index]
            data[target] = {
                "api_key_env": cfg.api_key_env,
                "base_url": cfg.base_url,
                "model_id": cfg.model_id,
            }
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.replace(path)

    def get_provider(self, provider: ProviderId) -> ProviderDefaults:
        return self.providers[provider]

    def resolve_provider_api_key(self, provider: ProviderId, override_env: str | None = None) -> tuple[str, str | None]:
        """Return (env_var_name, secret_value_or_none) for a provider."""
        if provider == "demo":
            return "", "demo"
        if override_env and override_env.strip():
            env_name = validate_key_env_name(override_env)
        else:
            env_name = self.providers[provider].api_key_env
        val = os.getenv(env_name, "").strip() or None
        return env_name, val

    def resolve_chatbot_api_key(self) -> tuple[str, str | None]:
        env_name = self.chatbot_api_key_env
        val = os.getenv(env_name, "").strip() or None
        return env_name, val

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.upload_dir.mkdir(parents=True, exist_ok=True)
