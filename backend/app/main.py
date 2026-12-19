"""FastAPI application for the self-hosted OpenFrame Studio open-weights video backend."""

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
from .config import Settings
from .demo_engine import DemoEngine
from .interpolation import binary_available
from .jobs import JobManager
from .ltx_engine import Ltx25Engine, probe_gpu_status
from .seedance_engine import Seedance25Engine
from .models import (
    NATIVE_FPS_OPTIONS,
    TARGET_FPS_OPTIONS,
    CapabilitiesResponse,
    GenerateRequest,
    GenerationPlan,
    InterpolationEngine,
    JobRecord,
    UploadImageResponse,
)
from .planner import build_generation_plan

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


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or Settings.from_env()
    cfg.ensure_dirs()
    if cfg.engine_mode == "demo":
        engine = DemoEngine(cfg)
    elif cfg.engine_mode == "seedance25":
        engine = Seedance25Engine(cfg)
    else:
        engine = Ltx25Engine(cfg)
    manager = JobManager(cfg, engine)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        manager.start()
        try:
            yield
        finally:
            manager.stop()

    app = FastAPI(
        title="OpenFrame Studio Backend",
        version=__version__,
        description=(
            "Self-hosted backend supporting open-weights Lightricks LTX-2.5 (ENGINE_MODE=ltx25) "
            "and Ark-compatible Seedance 2.5 via a named server env-var API key (ENGINE_MODE=seedance25), "
            "with 4-120s multi-segment chaining and optional FFmpeg / rife-ncnn-vulkan frame interpolation up to 144 fps."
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
        cuda_ok, gpu_name, vram_gb, diffusers_ok = probe_gpu_status()
        ffmpeg_ok = binary_available(cfg.ffmpeg_bin)
        ffprobe_ok = binary_available(cfg.ffprobe_bin)
        rife_ok = binary_available(cfg.rife_bin)
        seedance_key_set = cfg.resolve_seedance_api_key() is not None
        notes: list[str] = []
        if cfg.engine_mode == "demo":
            notes.append(
                "DEMO mode enabled: outputs are synthetic FFmpeg test patterns for connectivity testing, NOT AI videos."
            )
        elif cfg.engine_mode == "seedance25":
            if not seedance_key_set:
                notes.append(
                    f"Missing Seedance 2.5 API key: set environment variable '{cfg.seedance_api_key_env}' on the server."
                )
            else:
                notes.append(
                    f"Seedance 2.5 key detected via server env var '{cfg.seedance_api_key_env}' (value never exposed)."
                )
        else:
            if not cuda_ok:
                notes.append("CUDA GPU not detected; LTX-2.5 jobs will fail until run on a CUDA host.")
            if not diffusers_ok:
                notes.append("diffusers with LTX2Pipeline is not installed yet (see requirements-gpu.txt).")
        if not ffmpeg_ok:
            notes.append("FFmpeg not found on PATH; segment stitching and frame interpolation are unavailable.")
        if not rife_ok:
            notes.append("rife-ncnn-vulkan not found; use interpolation='ffmpeg' or install RIFE for GPU interpolation.")
        active_model_id = (
            "synthetic-demo-pattern"
            if cfg.engine_mode == "demo"
            else cfg.seedance_model_id
            if cfg.engine_mode == "seedance25"
            else cfg.model_id
        )
        return CapabilitiesResponse(
            engine_mode=cfg.engine_mode,
            model_id=active_model_id,
            is_demo_mode=(cfg.engine_mode == "demo"),
            auth_required=(cfg.auth_token is not None),
            cuda_available=cuda_ok,
            gpu_name=gpu_name,
            vram_gb=vram_gb,
            diffusers_available=diffusers_ok,
            seedance_base_url=cfg.seedance_base_url if cfg.engine_mode == "seedance25" else None,
            seedance_api_key_env=cfg.seedance_api_key_env if cfg.engine_mode == "seedance25" else None,
            seedance_api_key_configured=seedance_key_set if cfg.engine_mode == "seedance25" else False,
            ffmpeg_available=ffmpeg_ok,
            ffprobe_available=ffprobe_ok,
            rife_available=rife_ok,
            native_fps_options=list(NATIVE_FPS_OPTIONS),
            target_fps_options=list(TARGET_FPS_OPTIONS),
            min_duration_seconds=cfg.min_duration_seconds,
            max_duration_seconds=cfg.max_duration_seconds,
            max_chunk_seconds=cfg.max_chunk_seconds,
            notes=notes,
        )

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
        dest = cfg.upload_dir / image_id
        dest.write_bytes(data)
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
        _ = request  # FileResponse supports HTTP Range requests automatically via Starlette.
        video_path = manager.get_video_path(job_id)
        if not video_path:
            raise HTTPException(status_code=404, detail="Rendered video is not available for this job.")
        return FileResponse(
            path=video_path,
            media_type="video/mp4",
            filename=f"openframe_{job_id}.mp4",
        )

    return app


app = create_app()
