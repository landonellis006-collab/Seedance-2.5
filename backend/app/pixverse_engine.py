"""PixVerse V7 engine (AIsphere PixVerse Platform OpenAPI v2).

Verified endpoints (https://docs.platform.pixverse.ai/):
- Upload image: POST {base_url}/openapi/v2/image/upload (multipart `image`) -> Resp.img_id
- T2V:          POST {base_url}/openapi/v2/video/text/generate
- I2V:          POST {base_url}/openapi/v2/video/img/generate
- Poll result:  GET  {base_url}/openapi/v2/video/result/{video_id}
                status: 5 = waiting, 1 = completed (Resp.url), 7 = moderation failed, 8 = failed
Auth headers:   API-KEY: {key}, Ai-trace-id: <fresh uuid4 per request>
"""

from __future__ import annotations

import logging
import mimetypes
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Callable

import httpx

from .config import Settings
from .http_utils import download_video_file, extract_error_message, sleep_interruptible
from .interpolation import extract_last_frame, interpolate_segment, stitch_segments
from .models import GenerateRequest, GenerationPlan, JobStatus

logger = logging.getLogger(__name__)
ProgressCallback = Callable[[JobStatus, float, str, int], None]


class PixVerseV7Engine:
    """Calls PixVerse V7 official OpenAPI v2 (3-60s clips, 480p-2k, 0.1s timestamps)."""

    def __init__(self, settings: Settings, http_client: httpx.Client | None = None) -> None:
        self.settings = settings
        self._injected_client = http_client

    def _headers(self, api_key: str, json_content: bool = True) -> dict[str, str]:
        headers = {
            "API-KEY": api_key,
            "Ai-trace-id": str(uuid.uuid4()),
        }
        if json_content:
            headers["Content-Type"] = "application/json"
        return headers

    def _upload_image(self, client: httpx.Client, base_url: str, api_key: str, image_path: Path) -> int:
        mime, _ = mimetypes.guess_type(image_path.name)
        if not mime or not mime.startswith("image/"):
            mime = "image/png"
        with image_path.open("rb") as fh:
            resp = client.post(
                f"{base_url}/openapi/v2/image/upload",
                headers=self._headers(api_key, json_content=False),
                files={"image": (image_path.name, fh, mime)},
                timeout=60.0,
            )
        if resp.status_code >= 400:
            raise RuntimeError(f"PixVerse image upload failed: {extract_error_message(resp)}")
        body = resp.json()
        if body.get("ErrCode", 0) != 0:
            raise RuntimeError(f"PixVerse image upload error {body.get('ErrCode')}: {body.get('ErrMsg')}")
        img_id = (body.get("Resp") or {}).get("img_id")
        if img_id is None:
            raise RuntimeError(f"PixVerse upload missing Resp.img_id: {body}")
        return int(img_id)

    def _run_with_client(
        self,
        client: httpx.Client,
        api_key: str,
        req: GenerateRequest,
        plan: GenerationPlan,
        output_path: Path,
        start_image_path: Path | None,
        progress_cb: ProgressCallback,
        cancel_event: threading.Event,
    ) -> Path:
        p_cfg = self.settings.get_provider("pixverse_v7")
        base_url = p_cfg.base_url.rstrip("/")
        model_id = p_cfg.model_id
        total_segments = len(plan.segments)
        processed_segments: list[Path] = []

        with tempfile.TemporaryDirectory(prefix="studio_pixverse_") as work_raw:
            work = Path(work_raw)
            prev_last_frame: Path | None = None

            for seg in plan.segments:
                if cancel_event.is_set():
                    raise InterruptedError("Generation cancelled by user.")

                seg_base = 0.05 + (seg.index / total_segments) * 0.8
                seg_span = 0.8 / total_segments
                seg_duration = max(3, min(60, int(round(seg.target_seconds))))

                frame_path = start_image_path if seg.index == 0 else prev_last_frame
                if frame_path is not None:
                    img_id = self._upload_image(client, base_url, api_key, frame_path)
                    endpoint = f"{base_url}/openapi/v2/video/img/generate"
                    payload: dict = {
                        "model": model_id,
                        "prompt": seg.prompt,
                        "duration": seg_duration,
                        "quality": plan.resolution_tier,
                        "img_id": img_id,
                        "generate_audio_switch": req.generate_audio,
                        "seed": seg.seed,
                    }
                else:
                    endpoint = f"{base_url}/openapi/v2/video/text/generate"
                    payload = {
                        "model": model_id,
                        "prompt": seg.prompt,
                        "duration": seg_duration,
                        "quality": plan.resolution_tier,
                        "aspect_ratio": plan.aspect_ratio,
                        "generate_audio_switch": req.generate_audio,
                        "seed": seg.seed,
                    }

                progress_cb(
                    JobStatus.GENERATING,
                    round(seg_base, 3),
                    f"Submitting PixVerse V7 task {seg.index + 1}/{total_segments} ({seg_duration}s {plan.resolution_tier})...",
                    seg.index + 1,
                )

                create_resp = client.post(
                    endpoint,
                    headers=self._headers(api_key, json_content=True),
                    json=payload,
                    timeout=60.0,
                )
                if create_resp.status_code >= 400:
                    raise RuntimeError(f"PixVerse V7 task creation failed: {extract_error_message(create_resp)}")

                body = create_resp.json()
                if body.get("ErrCode", 0) != 0:
                    raise RuntimeError(f"PixVerse V7 error {body.get('ErrCode')}: {body.get('ErrMsg')}")
                video_id = (body.get("Resp") or {}).get("video_id")
                if video_id is None:
                    raise RuntimeError(f"PixVerse V7 response missing Resp.video_id: {body}")

                poll_deadline = time.monotonic() + self.settings.task_timeout_seconds
                poll_count = 0
                video_url: str | None = None

                while True:
                    if cancel_event.is_set():
                        raise InterruptedError("Generation cancelled by user.")
                    if time.monotonic() > poll_deadline:
                        raise RuntimeError(f"PixVerse V7 task {video_id} timed out.")

                    poll_resp = client.get(
                        f"{base_url}/openapi/v2/video/result/{video_id}",
                        headers=self._headers(api_key, json_content=False),
                        timeout=30.0,
                    )
                    if poll_resp.status_code == 429:
                        sleep_interruptible(max(5.0, self.settings.poll_interval_seconds), cancel_event)
                        continue
                    if poll_resp.status_code >= 400:
                        raise RuntimeError(f"PixVerse V7 status check failed: {extract_error_message(poll_resp)}")

                    poll_body = poll_resp.json()
                    if poll_body.get("ErrCode", 0) != 0:
                        raise RuntimeError(f"PixVerse V7 poll error {poll_body.get('ErrCode')}: {poll_body.get('ErrMsg')}")

                    resp_obj = poll_body.get("Resp") or {}
                    status_code = resp_obj.get("status")
                    poll_count += 1
                    frac = min(0.55, 0.08 + poll_count * 0.03)
                    progress_cb(
                        JobStatus.GENERATING,
                        round(seg_base + seg_span * frac, 3),
                        f"PixVerse V7 task {seg.index + 1}/{total_segments}: status {status_code}...",
                        seg.index + 1,
                    )

                    if status_code == 1:
                        video_url = resp_obj.get("url")
                        if not video_url:
                            raise RuntimeError(f"PixVerse V7 task {video_id} completed without Resp.url.")
                        break
                    if status_code == 7:
                        raise RuntimeError(f"PixVerse V7 task {video_id} blocked by content moderation (status 7).")
                    if status_code == 8:
                        raise RuntimeError(f"PixVerse V7 task {video_id} generation failed (status 8).")

                    sleep_interruptible(self.settings.poll_interval_seconds, cancel_event)

                raw_seg = work / f"pixverse_seg_{seg.index:03d}.mp4"
                download_video_file(client, video_url, raw_seg, cancel_event, label="PixVerse V7")

                if seg.index < total_segments - 1:
                    prev_last_frame = extract_last_frame(
                        self.settings, raw_seg, work / f"pixverse_last_{seg.index:03d}.png", cancel_event
                    )

                if plan.target_fps > plan.native_fps:
                    progress_cb(
                        JobStatus.INTERPOLATING,
                        round(seg_base + seg_span * 0.72, 3),
                        f"Interpolating segment {seg.index + 1}/{total_segments} to {plan.target_fps} fps...",
                        seg.index + 1,
                    )
                    interp_seg = work / f"pixverse_seg_{seg.index:03d}_interp.mp4"
                    interpolate_segment(
                        self.settings, raw_seg, interp_seg, plan.native_fps, plan.target_fps, plan.interpolation, cancel_event
                    )
                    processed_segments.append(interp_seg)
                else:
                    processed_segments.append(raw_seg)

            progress_cb(
                JobStatus.STITCHING,
                0.92,
                f"Stitching {len(processed_segments)} PixVerse V7 segment(s) into {plan.target_fps} fps MP4...",
                total_segments,
            )
            stitch_segments(self.settings, processed_segments, output_path, plan.target_fps, req.generate_audio, cancel_event)

        return output_path

    def generate(
        self,
        req: GenerateRequest,
        plan: GenerationPlan,
        output_path: Path,
        start_image_path: Path | None,
        progress_cb: ProgressCallback,
        cancel_event: threading.Event,
    ) -> Path:
        env_name, api_key = self.settings.resolve_provider_api_key("pixverse_v7", req.api_key_env_override)
        if not api_key:
            raise RuntimeError(
                f"Environment variable '{env_name}' is not set on the server for PixVerse V7. "
                f"Export {env_name}=<your-key> on the backend host (never commit or paste secrets in chat)."
            )
        if self._injected_client is not None:
            return self._run_with_client(
                self._injected_client, api_key, req, plan, output_path, start_image_path, progress_cb, cancel_event
            )
        with httpx.Client() as client:
            return self._run_with_client(
                client, api_key, req, plan, output_path, start_image_path, progress_cb, cancel_event
            )
