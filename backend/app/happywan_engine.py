"""HappyWan Prime engine (Alibaba Cloud Model Studio / QwenCloud DashScope async API)."""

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


class HappyWanPrimeEngine:
    """Calls Alibaba Cloud Model Studio HappyWan Prime async video-synthesis API.

    Create: POST {base_url}/api/v1/services/aigc/video-generation/video-synthesis
            with header `X-DashScope-Async: enable` and `Authorization: Bearer $KEY`
    Poll:   GET  {base_url}/api/v1/tasks/{task_id}
    """

    def __init__(self, settings: Settings, http_client: httpx.Client | None = None) -> None:
        self.settings = settings
        self._injected_client = http_client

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
        p_cfg = self.settings.get_provider("happywan_prime")
        base_url = p_cfg.base_url.rstrip("/")
        create_headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "X-DashScope-Async": "enable",
        }
        poll_headers = {"Authorization": f"Bearer {api_key}"}
        resolution_upper = plan.resolution_tier.upper()  # 480P / 720P / 1080P
        total_segments = len(plan.segments)
        processed_segments: list[Path] = []

        with tempfile.TemporaryDirectory(prefix="studio_happywan_") as work_raw:
            work = Path(work_raw)
            prev_last_frame_url: str | None = None
            prev_last_frame_path: Path | None = None

            for seg in plan.segments:
                if cancel_event.is_set():
                    raise InterruptedError("Generation cancelled by user.")

                seg_base = 0.05 + (seg.index / total_segments) * 0.8
                seg_span = 0.8 / total_segments
                seg_duration = max(2, min(45, int(round(seg.target_seconds))))

                input_obj: dict = {"prompt": seg.prompt}
                has_first_frame = False
                if seg.index == 0 and start_image_path is not None:
                    input_obj["media"] = [{"type": "first_frame", "url": file_to_data_url(start_image_path)}]
                    has_first_frame = True
                elif seg.index > 0:
                    if prev_last_frame_url:
                        input_obj["media"] = [{"type": "first_frame", "url": prev_last_frame_url}]
                        has_first_frame = True
                    elif prev_last_frame_path and prev_last_frame_path.exists():
                        input_obj["media"] = [{"type": "first_frame", "url": file_to_data_url(prev_last_frame_path)}]
                        has_first_frame = True

                parameters: dict = {
                    "reference_task_type": "auto",
                    "resolution": resolution_upper,
                    "ratio": "adaptive" if has_first_frame else plan.aspect_ratio,
                    "duration": seg_duration,
                    "audio": req.generate_audio,
                    "seed": seg.seed,
                }
                if seg.index < total_segments - 1:
                    parameters["return_last_frame"] = True

                payload = {
                    "model": p_cfg.model_id,
                    "input": input_obj,
                    "parameters": parameters,
                }

                progress_cb(
                    JobStatus.GENERATING,
                    round(seg_base, 3),
                    f"Submitting HappyWan Prime task {seg.index + 1}/{total_segments} ({seg_duration}s {resolution_upper})...",
                    seg.index + 1,
                )

                create_resp = client.post(
                    f"{base_url}/api/v1/services/aigc/video-generation/video-synthesis",
                    headers=create_headers,
                    json=payload,
                    timeout=60.0,
                )
                if create_resp.status_code >= 400:
                    raise RuntimeError(f"HappyWan Prime task creation failed: {extract_error_message(create_resp)}")

                body = create_resp.json()
                task_id = (body.get("output") or {}).get("task_id")
                if not task_id:
                    raise RuntimeError(f"HappyWan Prime response missing output.task_id: {body}")

                poll_deadline = time.monotonic() + self.settings.task_timeout_seconds
                poll_count = 0
                video_url: str | None = None
                next_last_frame_url: str | None = None

                while True:
                    if cancel_event.is_set():
                        raise InterruptedError("Generation cancelled by user.")
                    if time.monotonic() > poll_deadline:
                        raise RuntimeError(f"HappyWan Prime task {task_id} timed out.")

                    poll_resp = client.get(
                        f"{base_url}/api/v1/tasks/{task_id}",
                        headers=poll_headers,
                        timeout=30.0,
                    )
                    if poll_resp.status_code == 429:
                        sleep_interruptible(max(5.0, self.settings.poll_interval_seconds), cancel_event)
                        continue
                    if poll_resp.status_code >= 400:
                        raise RuntimeError(f"HappyWan Prime status check failed: {extract_error_message(poll_resp)}")

                    out_obj = poll_resp.json().get("output") or {}
                    status_str = str(out_obj.get("task_status", "")).upper()
                    poll_count += 1
                    frac = min(0.55, 0.08 + poll_count * 0.03)
                    progress_cb(
                        JobStatus.GENERATING,
                        round(seg_base + seg_span * frac, 3),
                        f"HappyWan Prime task {seg.index + 1}/{total_segments}: {status_str or 'POLLING'}...",
                        seg.index + 1,
                    )

                    if status_str == "SUCCEEDED":
                        video_url = (
                            out_obj.get("video_url")
                            or out_obj.get("output_video_url")
                            or out_obj.get("result_url")
                        )
                        next_last_frame_url = out_obj.get("last_frame_url")
                        if not video_url:
                            raise RuntimeError(f"HappyWan Prime task {task_id} succeeded without output.video_url.")
                        break
                    if status_str in {"FAILED", "CANCELED", "UNKNOWN"}:
                        msg = out_obj.get("message") or out_obj.get("code") or status_str
                        raise RuntimeError(f"HappyWan Prime task {task_id} ended '{status_str}': {msg}")

                    sleep_interruptible(self.settings.poll_interval_seconds, cancel_event)

                raw_seg = work / f"happywan_seg_{seg.index:03d}.mp4"
                download_video_file(client, video_url, raw_seg, cancel_event, label="HappyWan Prime")

                prev_last_frame_url = next_last_frame_url
                if seg.index < total_segments - 1 and not prev_last_frame_url:
                    prev_last_frame_path = extract_last_frame(
                        self.settings, raw_seg, work / f"happywan_last_{seg.index:03d}.png", cancel_event
                    )

                if plan.target_fps > plan.native_fps:
                    progress_cb(
                        JobStatus.INTERPOLATING,
                        round(seg_base + seg_span * 0.72, 3),
                        f"Interpolating segment {seg.index + 1}/{total_segments} to {plan.target_fps} fps...",
                        seg.index + 1,
                    )
                    interp_seg = work / f"happywan_seg_{seg.index:03d}_interp.mp4"
                    interpolate_segment(
                        self.settings, raw_seg, interp_seg, plan.native_fps, plan.target_fps, plan.interpolation, cancel_event
                    )
                    processed_segments.append(interp_seg)
                else:
                    processed_segments.append(raw_seg)

            progress_cb(
                JobStatus.STITCHING,
                0.92,
                f"Stitching {len(processed_segments)} HappyWan Prime segment(s) into {plan.target_fps} fps MP4...",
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
        env_name, api_key = self.settings.resolve_provider_api_key("happywan_prime", req.api_key_env_override)
        if not api_key:
            raise RuntimeError(
                f"Environment variable '{env_name}' is not set on the server for HappyWan Prime. "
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
