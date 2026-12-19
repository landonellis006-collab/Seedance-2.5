"""FastAPI backend for Seedance 2.5, HappyWan Prime, Kling 4.5, PixVerse V7, and AI Director Agent."""

from __future__ import annotations

import logging
import re
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, Header, HTTPException, Request, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from . import __version__
from .agent import run_director_agent
from .config import REAL_VIDEO_PROVIDERS, Settings, validate_key_env_name
from .interpolation import binary_available
from .jobs import JobManager
from .models import (
    NATIVE_FPS_OPTIONS,
    TARGET_FPS_OPTIONS,
    AgentChatRequest,
    AgentChatResponse,
    CapabilitiesResponse,
    GenerateRequest,
    GenerationPlan,
    InterpolationEngine,
    JobRecord,
    ProviderConfigUpdate,
    ProviderInfo,
    UploadImageResponse,
)
from .planner import build_generation_plan
from .providers import MultiProviderRouter

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

ALLOWED_IMAGE_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}
SAFE_IMAGE_ID_RE = re.compile(r"^[a-f0-9]{16}\.(jpg|png|webp)$")


def _build_capabilities(cfg: Settings) -> CapabilitiesResponse:
    ffmpeg_ok = binary_available(cfg.ffmpeg_bin)
    ffprobe_ok = binary_available(cfg.ffprobe_bin)
    rife_ok = binary_available(cfg.rife_bin)
    chat_env, chat_val = cfg.resolve_chatbot_api_key()

    provider_list: list[ProviderInfo] = []
    visible_ids = list(REAL_VIDEO_PROVIDERS) + (["demo"] if cfg.enable_demo_provider else [])
    configured_count = 0

    for pid in visible_ids:
        p = cfg.get_provider(pid)
        env_name, secret_val = cfg.resolve_provider_api_key(pid)
        is_set = secret_val is not None
        if pid != "demo" and is_set:
            configured_count += 1
        provider_list.append(
            ProviderInfo(
                id=p.provider,
                display_name=p.display_name,
                vendor=p.vendor,
                base_url=p.base_url,
                model_id=p.model_id,
                api_key_env=env_name,
                api_key_configured=is_set,
                min_chunk_seconds=p.min_chunk_seconds,
                max_chunk_seconds=p.max_chunk_seconds,
                resolutions=list(p.resolutions),
                supports_last_frame_chain=p.supports_last_frame_chain,
                is_demo=(pid == "demo"),
            )
        )

    notes: list[str] = [
        f"{configured_count}/4 video model API key env vars configured on this server (values never exposed)."
    ]
    if chat_val is None:
        notes.append(
            f"AI Director Agent uses the built-in local planner (export '{chat_env}' to enable an LLM endpoint)."
        )
    if not ffmpeg_ok:
        notes.append("FFmpeg not found on PATH; segment stitching and frame interpolation are unavailable.")
    if not rife_ok:
        notes.append("rife-ncnn-vulkan not found; use interpolation='ffmpeg' or install RIFE for GPU interpolation.")

    return CapabilitiesResponse(
        default_provider=cfg.default_provider,
        auth_required=(cfg.auth_token is not None),
        providers=provider_list,
        chatbot_base_url=cfg.chatbot_base_url,
        chatbot_model=cfg.chatbot_model,
        chatbot_api_key_env=chat_env,
        chatbot_api_key_configured=(chat_val is not None),
        ffmpeg_available=ffmpeg_ok,
        ffprobe_available=ffprobe_ok,
        rife_available=rife_ok,
        native_fps_options=list(NATIVE_FPS_OPTIONS),
        target_fps_options=list(TARGET_FPS_OPTIONS),
        min_duration_seconds=cfg.min_duration_seconds,
        max_duration_seconds=cfg.max_duration_seconds,
        notes=notes,
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or Settings.from_env()
    cfg.ensure_dirs()
    router = MultiProviderRouter(cfg)
    manager = JobManager(cfg, router)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        manager.start()
        try:
            yield
        finally:
            manager.stop()

    app = FastAPI(
        title="Seedance 2.5 Studio Backend",
        version=__version__,
        description=(
            "Multi-model backend & AI Director Agent for Seedance 2.5, HappyWan Prime, Kling 4.5, "
            "and PixVerse V7 using user-named API key environment variables, with 4-120s chaining "
            "and FFmpeg / rife-ncnn-vulkan interpolation up to 144 fps."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.state.settings = cfg
    app.state.job_manager = manager

    def verify_optional_token(authorization: str | None = Header(default=None)) -> None:
        if not cfg.auth_token:
            return
        expected = f"Bearer {cfg.auth_token}"
        if authorization != expected:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or missing server bearer token.",
            )

    def resolve_start_image(image_id: str | None) -> Path | None:
        if not image_id:
            return None
        if not SAFE_IMAGE_ID_RE.match(image_id):
            raise HTTPException(status_code=400, detail="Invalid start_image_id format.")
        path = (cfg.upload_dir / image_id).resolve()
        if path.parent != cfg.upload_dir.resolve() or not path.exists():
            raise HTTPException(status_code=404, detail="Uploaded start image not found.")
        return path

    @app.get("/health", response_model=CapabilitiesResponse)
    def health() -> CapabilitiesResponse:
        return _build_capabilities(cfg)

    @app.put(
        "/api/v1/providers/config",
        response_model=CapabilitiesResponse,
        dependencies=[Depends(verify_optional_token)],
    )
    def update_provider_config(update: ProviderConfigUpdate) -> CapabilitiesResponse:
        try:
            validate_key_env_name(update.api_key_env)
            cfg.update_provider_config(
                target=update.target,
                api_key_env=update.api_key_env,
                base_url=update.base_url,
                model_id=update.model_id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return _build_capabilities(cfg)

    @app.post(
        "/api/v1/agent/chat",
        response_model=AgentChatResponse,
        dependencies=[Depends(verify_optional_token)],
    )
    def agent_chat(req: AgentChatRequest) -> AgentChatResponse:
        if req.preferred_provider == "demo" and not cfg.enable_demo_provider:
            raise HTTPException(status_code=400, detail="Demo provider is disabled on this server.")
        return run_director_agent(req, cfg)

    @app.post("/api/v1/plan", response_model=GenerationPlan, dependencies=[Depends(verify_optional_token)])
    def plan_generation(req: GenerateRequest) -> GenerationPlan:
        try:
            return build_generation_plan(req, cfg)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post(
        "/api/v1/uploads/image",
        response_model=UploadImageResponse,
        dependencies=[Depends(verify_optional_token)],
    )
    async def upload_start_image(file: UploadFile = File(...)) -> UploadImageResponse:
        content_type = (file.content_type or "").lower()
        ext = ALLOWED_IMAGE_TYPES.get(content_type)
        if not ext:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported image type '{content_type}'. Use JPEG, PNG, or WebP.",
            )
        max_bytes = cfg.max_upload_mb * 1024 * 1024
        data = await file.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"Image exceeds max upload size of {cfg.max_upload_mb} MB.",
            )
        if not data:
            raise HTTPException(status_code=400, detail="Uploaded image is empty.")

        image_id = f"{uuid.uuid4().hex[:16]}{ext}"
        (cfg.upload_dir / image_id).write_bytes(data)
        return UploadImageResponse(
            image_id=image_id,
            filename=file.filename or image_id,
            size_bytes=len(data),
            content_type=content_type,
        )

    @app.post(
        "/api/v1/jobs",
        response_model=JobRecord,
        status_code=status.HTTP_202_ACCEPTED,
        dependencies=[Depends(verify_optional_token)],
    )
    def submit_job(req: GenerateRequest) -> JobRecord:
        if req.interpolation == InterpolationEngine.RIFE and req.target_fps > req.native_fps:
            if not binary_available(cfg.rife_bin):
                raise HTTPException(
                    status_code=400,
                    detail="rife-ncnn-vulkan is not installed on this server. Select interpolation='ffmpeg' or 'none'.",
                )
        start_image_path = resolve_start_image(req.start_image_id)
        try:
            return manager.create_job(req, start_image_path=start_image_path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/v1/jobs", response_model=list[JobRecord], dependencies=[Depends(verify_optional_token)])
    def list_jobs() -> list[JobRecord]:
        return manager.list_jobs()

    @app.get("/api/v1/jobs/{job_id}", response_model=JobRecord, dependencies=[Depends(verify_optional_token)])
    def get_job(job_id: str) -> JobRecord:
        rec = manager.get_job(job_id)
        if not rec:
            raise HTTPException(status_code=404, detail="Job not found.")
        return rec

    @app.post(
        "/api/v1/jobs/{job_id}/cancel",
        response_model=JobRecord,
        dependencies=[Depends(verify_optional_token)],
    )
    def cancel_job(job_id: str) -> JobRecord:
        rec = manager.cancel_job(job_id)
        if not rec:
            raise HTTPException(status_code=404, detail="Job not found.")
        return rec

    @app.delete("/api/v1/jobs/{job_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(verify_optional_token)])
    def delete_job(job_id: str) -> None:
        if not manager.delete_job(job_id):
            raise HTTPException(status_code=404, detail="Job not found.")

    @app.get("/api/v1/jobs/{job_id}/video", dependencies=[Depends(verify_optional_token)])
    def download_video(job_id: str, request: Request):
        _ = request
        video_path = manager.get_video_path(job_id)
        if not video_path:
            raise HTTPException(status_code=404, detail="Rendered video is not available for this job.")
        return FileResponse(
            path=video_path,
            media_type="video/mp4",
            filename=f"seedance_studio_{job_id}.mp4",
        )

    return app


app = create_app()
