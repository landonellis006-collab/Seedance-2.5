"""Seedance 2.6 engine (BytePlus ModelArk / Volcengine Ark-compatible API)."""

from __future__ import annotations

import logging
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable

import httpx

from .config import Settings
from .http_utils import (
    download_video_file,
    extract_error_message,
    file_to_data_url,
    sleep_interruptible,
)
from .interpolation import extract_last_frame, interpolate_segment, stitch_segments
from .models import GenerateRequest, GenerationPlan, JobStatus

logger = logging.getLogger(__name__)
ProgressCallback = Callable[[JobStatus, float, str, int], None]


class Seedance26Engine:
    """POST /contents/generations/tasks, GET /contents/generations/tasks/{id}, DELETE to cancel.

    Supports Flagship (dreamina-seedance-2-6-261215: 720p/1080p/4k) and Flash
    (dreamina-seedance-2-6-flash-261215: 720p/1080p) with native last-frame chaining
    plus automatic FFmpeg last-frame fallback if a proxy omits last_frame_url.
    """

    def __init__(self, settings: Settings, http_client: httpx.Client | None = None) -> None:
        self.settings = settings
        self._injected_client = http_client

    def _cancel_remote_task(self, client: httpx.Client, base_url: str, headers: dict[str, str], task_id: str) -> None:
        try:
            client.delete(f"{base_url}/contents/generations/tasks/{task_id}", headers=headers, timeout=15.0)
        except Exception as exc:
            logger.debug("Best-effort Seedance cancel for %s failed: %s", task_id, exc)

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
        p_cfg = self.settings.get_provider("seedance26")
        base_url = p_cfg.base_url.rstrip("/")
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        total_segments = len(plan.segments)
        processed_segments: list[Path] = []

        with tempfile.TemporaryDirectory(prefix="studio_seedance26_") as work_raw:
            work = Path(work_raw)
            prev_last_frame_url: str | None = None

            for seg in plan.segments:
                if cancel_event.is_set():
                    raise InterruptedError("Generation cancelled by user.")

                seg_base = 0.05 + (seg.index / total_segments) * 0.8
                seg_span = 0.8 / total_segments
                seg_duration = max(4, min(30, int(round(seg.target_seconds))))

                content: list[dict] = [{"type": "text", "text": seg.prompt}]
                has_first_frame = False
                if seg.index == 0 and start_image_path is not None:
                    content.append(
                        {
                            "type": "image_url",
                            "image_url": {"url": file_to_data_url(start_image_path)},
                            "role": "first_frame",
                        }
                    )
                    has_first_frame = True
                elif seg.index > 0 and prev_last_frame_url:
                    content.append(
                        {
                            "type": "image_url",
                            "image_url": {"url": prev_last_frame_url},
                            "role": "first_frame",
                        }
                    )
                    has_first_frame = True

                # BytePlus requires ratio="adaptive" when passing first_frame images.
                payload: dict = {
                    "model": p_cfg.model_id,
                    "content": content,
                    "duration": seg_duration,
                    "resolution": plan.resolution_tier,
                    "ratio": "adaptive" if has_first_frame else plan.aspect_ratio,
                    "generate_audio": req.generate_audio,
                    "watermark": p_cfg.watermark,
                    "seed": seg.seed,
                }
                if seg.index < total_segments - 1:
                    payload["return_last_frame"] = True

                progress_cb(
                    JobStatus.GENERATING,
                    round(seg_base, 3),
                    f"Submitting Seedance 2.6 task {seg.index + 1}/{total_segments} ({seg_duration}s {plan.resolution_tier})...",
                    seg.index + 1,
                )

                create_resp = client.post(
                    f"{base_url}/contents/generations/tasks",
                    headers=headers,
                    json=payload,
                    timeout=60.0,
                )
                if create_resp.status_code >= 400:
                    raise RuntimeError(f"Seedance 2.6 task creation failed: {extract_error_message(create_resp)}")

                task_id = create_resp.json().get("id")
                if not task_id:
                    raise RuntimeError("Seedance 2.6 response did not include a task id.")

                poll_deadline = time.monotonic() + self.settings.task_timeout_seconds
                poll_count = 0
                video_url: str | None = None
                next_last_frame_url: str | None = None

                while True:
                    if cancel_event.is_set():
                        self._cancel_remote_task(client, base_url, headers, task_id)
                        raise InterruptedError("Generation cancelled by user.")
                    if time.monotonic() > poll_deadline:
                        raise RuntimeError(f"Seedance 2.6 task {task_id} timed out.")

                    poll_resp = client.get(
                        f"{base_url}/contents/generations/tasks/{task_id}",
                        headers=headers,
                        timeout=30.0,
                    )
                    if poll_resp.status_code == 429:
                        sleep_interruptible(max(5.0, self.settings.poll_interval_seconds), cancel_event)
                        continue
                    if poll_resp.status_code >= 400:
                        raise RuntimeError(f"Seedance 2.6 status check failed: {extract_error_message(poll_resp)}")

                    data = poll_resp.json()
                    remote_status = str(data.get("status", "")).lower()
                    poll_count += 1
                    frac = min(0.55, 0.08 + poll_count * 0.03)
                    progress_cb(
                        JobStatus.GENERATING,
                        round(seg_base + seg_span * frac, 3),
                        f"Seedance 2.6 task {seg.index + 1}/{total_segments}: {remote_status or 'polling'}...",
                        seg.index + 1,
                    )

                    if remote_status == "succeeded":
                        task_content = data.get("content") or {}
                        video_url = task_content.get("video_url")
                        next_last_frame_url = task_content.get("last_frame_url")
                        if not video_url:
                            raise RuntimeError(f"Seedance 2.6 task {task_id} succeeded without content.video_url.")
                        break
                    if remote_status in {"failed", "cancelled", "expired"}:
                        err_info = data.get("error") or {}
                        err_msg = err_info.get("message") if isinstance(err_info, dict) else str(err_info)
                        raise RuntimeError(f"Seedance 2.6 task {task_id} ended '{remote_status}': {err_msg or 'no detail'}")

                    sleep_interruptible(self.settings.poll_interval_seconds, cancel_event)

                raw_seg = work / f"seedance26_seg_{seg.index:03d}.mp4"
                download_video_file(client, video_url, raw_seg, cancel_event, label="Seedance 2.6")
                if seg.index < total_segments - 1:
                    if next_last_frame_url:
                        prev_last_frame_url = next_last_frame_url
                    else:
                        frame_png = work / f"seedance26_last_{seg.index:03d}.png"
                        extract_last_frame(self.settings, raw_seg, frame_png, cancel_event=cancel_event)
                        prev_last_frame_url = file_to_data_url(frame_png)

                if plan.target_fps > plan.native_fps:
                    progress_cb(
                        JobStatus.INTERPOLATING,
                        round(seg_base + seg_span * 0.72, 3),
                        f"Interpolating segment {seg.index + 1}/{total_segments} to {plan.target_fps} fps...",
                        seg.index + 1,
                    )
                    interp_seg = work / f"seedance26_seg_{seg.index:03d}_interp.mp4"
                    interpolate_segment(
                        self.settings, raw_seg, interp_seg, plan.native_fps, plan.target_fps, plan.interpolation, cancel_event
                    )
                    processed_segments.append(interp_seg)
                else:
                    processed_segments.append(raw_seg)

            progress_cb(
                JobStatus.STITCHING,
                0.92,
                f"Stitching {len(processed_segments)} Seedance 2.6 segment(s) into {plan.target_fps} fps MP4...",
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
        env_name, api_key = self.settings.resolve_provider_api_key("seedance26", req.api_key_env_override)
        if not api_key:
            raise RuntimeError(
                f"Environment variable '{env_name}' is not set on the server for Seedance 2.6. "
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
