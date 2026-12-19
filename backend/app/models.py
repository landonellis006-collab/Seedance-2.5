"""Pydantic schemas shared between FastAPI routes, planner, engines, and the Android client."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field, field_validator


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
    "static frame, deformed anatomy, compression artifacts"
)


class GenerateRequest(BaseModel):
    prompt: str = Field(..., min_length=3, max_length=2500)
    negative_prompt: str = Field(default=DEFAULT_NEGATIVE_PROMPT, max_length=1500)
    # Optional per-segment scene prompts for multi-segment videos (4-120s).
    segment_prompts: list[str] = Field(default_factory=list, max_length=30)

    duration_seconds: int = Field(default=8, ge=4, le=120)
    chunk_seconds: int = Field(default=10, ge=4, le=30)

    width: int = Field(default=960, ge=256, le=2048)
    height: int = Field(default=544, ge=256, le=2048)
    native_fps: int = Field(default=24)
    target_fps: int = Field(default=60)
    interpolation: InterpolationEngine = Field(default=InterpolationEngine.FFMPEG)

    # LTX-2.5 two-stage mode runs stage 1 at half resolution then x2 latent upsample + refine.
    two_stage_upscale: bool = Field(default=False)
    generate_audio: bool = Field(default=True)
    seed: int | None = Field(default=None, ge=0, le=2_147_483_647)

    # Only used when the user explicitly opts into the non-distilled dev transformer on the server.
    num_inference_steps: int = Field(default=30, ge=8, le=60)
    guidance_scale: float = Field(default=3.0, ge=1.0, le=10.0)

    # Uploaded start image identifier returned by POST /api/v1/uploads/image.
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
    engine_mode: Literal["ltx25", "seedance25", "demo"]
    model_id: str
    requested_width: int
    requested_height: int
    aligned_width: int
    aligned_height: int
    stage1_width: int
    stage1_height: int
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
    engine_mode: Literal["ltx25", "seedance25", "demo"]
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


class CapabilitiesResponse(BaseModel):
    status: Literal["ok"] = "ok"
    app: str = "OpenFrame Studio Backend"
    engine_mode: Literal["ltx25", "seedance25", "demo"]
    model_id: str
    is_demo_mode: bool
    auth_required: bool
    cuda_available: bool
    gpu_name: str | None = None
    vram_gb: float | None = None
    diffusers_available: bool
    seedance_base_url: str | None = None
    seedance_api_key_env: str | None = None
    seedance_api_key_configured: bool = False
    ffmpeg_available: bool
    ffprobe_available: bool
    rife_available: bool
    native_fps_options: list[int]
    target_fps_options: list[int]
    min_duration_seconds: int
    max_duration_seconds: int
    max_chunk_seconds: int
    notes: list[str] = Field(default_factory=list)
