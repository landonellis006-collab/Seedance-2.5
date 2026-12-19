"""Pydantic schemas shared across FastAPI routes, planner, all 4 video engines, agent, and Android."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from .config import ProviderId


class InterpolationEngine(str, Enum):
    NONE = "none"
    FFMPEG = "ffmpeg"
    RIFE = "rife"


class JobStatus(str, Enum):
    QUEUED = "queued"
    LOADING_MODEL = "loading_model"
    GENERATING = "generating"
    INTERPOLATING = "interpolating"
    STITCHING = "stitching"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


NATIVE_FPS_OPTIONS = (24, 25)
TARGET_FPS_OPTIONS = (24, 25, 48, 50, 60, 120, 144)

DEFAULT_NEGATIVE_PROMPT = (
    "blurry, distorted, low quality, flickering, watermark, text overlay, "
    "deformed anatomy, compression artifacts"
)


class GenerateRequest(BaseModel):
    provider: ProviderId | None = None
    # Optional env-var *name* override for this job (e.g. MY_SEEDANCE_KEY). Secret stays on server.
    api_key_env_override: str | None = Field(default=None, max_length=64)

    prompt: str = Field(..., min_length=3, max_length=20000)
    negative_prompt: str = Field(default=DEFAULT_NEGATIVE_PROMPT, max_length=2000)
    segment_prompts: list[str] = Field(default_factory=list, max_length=40)

    duration_seconds: int = Field(default=10, ge=4, le=120)
    # Per-segment cap; clamped to each model's single-pass max (30s Seedance, 45s HappyWan/Kling, 60s PixVerse).
    chunk_seconds: int = Field(default=30, ge=4, le=60)

    width: int = Field(default=1280, ge=256, le=3840)
    height: int = Field(default=720, ge=256, le=3840)
    native_fps: int = Field(default=24)
    target_fps: int = Field(default=60)
    interpolation: InterpolationEngine = Field(default=InterpolationEngine.FFMPEG)

    generate_audio: bool = Field(default=True)
    seed: int | None = Field(default=None, ge=0, le=2_147_483_647)
    start_image_id: str | None = Field(default=None, max_length=128)

    @field_validator("prompt")
    @classmethod
    def strip_prompt(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Prompt must contain at least 3 non-whitespace characters.")
        return cleaned

    @field_validator("native_fps")
    @classmethod
    def validate_native_fps(cls, value: int) -> int:
        if value not in NATIVE_FPS_OPTIONS:
            raise ValueError(f"native_fps must be one of {NATIVE_FPS_OPTIONS}.")
        return value

    @field_validator("target_fps")
    @classmethod
    def validate_target_fps(cls, value: int) -> int:
        if value not in TARGET_FPS_OPTIONS:
            raise ValueError(f"target_fps must be one of {TARGET_FPS_OPTIONS}.")
        return value

    @field_validator("segment_prompts")
    @classmethod
    def strip_segment_prompts(cls, values: list[str]) -> list[str]:
        return [v.strip() for v in values if v and v.strip()]


class SegmentPlan(BaseModel):
    index: int
    prompt: str
    target_seconds: float
    num_frames: int
    actual_seconds: float
    seed: int
    uses_previous_last_frame: bool
    uses_uploaded_start_image: bool


class GenerationPlan(BaseModel):
    provider: ProviderId
    provider_display_name: str
    model_id: str
    api_key_env: str
    api_key_configured: bool
    resolution_tier: str
    aspect_ratio: str
    output_width: int
    output_height: int
    requested_duration_seconds: int
    actual_native_duration_seconds: float
    native_fps: int
    target_fps: int
    interpolation: InterpolationEngine
    interpolation_factor: float
    total_native_frames: int
    estimated_output_frames: int
    segments: list[SegmentPlan]
    warnings: list[str] = Field(default_factory=list)


class JobRecord(BaseModel):
    id: str
    status: JobStatus
    provider: ProviderId
    provider_display_name: str
    model_id: str
    prompt: str
    progress: float = Field(default=0.0, ge=0.0, le=1.0)
    stage_message: str = "Queued"
    current_segment: int = 0
    total_segments: int = 1
    output_width: int
    output_height: int
    native_fps: int
    target_fps: int
    interpolation: InterpolationEngine
    duration_seconds: float
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    started_at: str | None = None
    finished_at: str | None = None
    error: str | None = None
    output_file: str | None = None
    output_size_bytes: int | None = None
    has_video: bool = False
    is_synthetic_demo: bool = False
    plan: GenerationPlan


class UploadImageResponse(BaseModel):
    image_id: str
    filename: str
    size_bytes: int
    content_type: str


class ProviderInfo(BaseModel):
    id: ProviderId
    display_name: str
    vendor: str
    base_url: str
    model_id: str
    api_key_env: str
    api_key_configured: bool
    min_chunk_seconds: int
    max_chunk_seconds: int
    resolutions: list[str]
    supports_last_frame_chain: bool
    is_demo: bool = False


class ProviderConfigUpdate(BaseModel):
    target: Literal["seedance26", "happywan_prime", "kling_4_5", "pixverse_v7", "chatbot"]
    api_key_env: str = Field(..., min_length=2, max_length=64)
    base_url: str | None = Field(default=None, max_length=300)
    model_id: str | None = Field(default=None, max_length=128)


class CapabilitiesResponse(BaseModel):
    status: Literal["ok"] = "ok"
    app: str = "Open Generative Video Models Backend"
    default_provider: ProviderId
    auth_required: bool
    providers: list[ProviderInfo]
    chatbot_base_url: str
    chatbot_model: str
    chatbot_api_key_env: str
    chatbot_api_key_configured: bool
    ffmpeg_available: bool
    ffprobe_available: bool
    rife_available: bool
    native_fps_options: list[int]
    target_fps_options: list[int]
    min_duration_seconds: int
    max_duration_seconds: int
    notes: list[str] = Field(default_factory=list)


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=8000)


class AgentChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(..., min_length=1, max_length=30)
    # Force a specific model or pass None to let the director pick from the prompt.
    preferred_provider: ProviderId | None = None
    default_duration_seconds: int = Field(default=60, ge=4, le=120)
    default_target_fps: int = Field(default=60)
    default_interpolation: InterpolationEngine = Field(default=InterpolationEngine.FFMPEG)


class AgentStoryboardPlan(BaseModel):
    title: str
    provider: ProviderId
    provider_display_name: str
    api_key_env: str
    api_key_configured: bool
    duration_seconds: int
    chunk_seconds: int
    width: int
    height: int
    resolution_label: str
    aspect_ratio: str
    native_fps: int = 24
    target_fps: int = 60
    interpolation: InterpolationEngine = InterpolationEngine.FFMPEG
    generate_audio: bool = True
    global_prompt: str
    segment_prompts: list[str]


class AgentChatResponse(BaseModel):
    mode: Literal["llm", "local_planner"]
    reply: str
    model_used: str
    plan: AgentStoryboardPlan | None = None
