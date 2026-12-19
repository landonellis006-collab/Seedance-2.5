"""Kling 4.5 Preview engine (Kuaishou Kling AI REST API).

Verified endpoints (https://kling.ai/document-api/api/video/4-5-preview/):
- T2V:  POST {base_url}/text-to-video/{model_id}
- I2V:  POST {base_url}/image-to-video/{model_id}
        body: { contents: [{type: "prompt", text}, {type: "first_frame", url, id: "frame_1"}], settings: {duration, resolution} }
- Poll: GET  {base_url}/tasks?task_ids={task_id}
        response: { code: 0, data: [{ id, status: "succeeded", outputs: [{ type: "video", url }] }] }
"""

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


class Kling45Engine:
    """Calls Kuaishou Kling 4.5 Preview API with FFmpeg last-frame chaining for 4-120s videos."""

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
        p_cfg = self.settings.get_provider("kling_4_5")
        base_url = p_cfg.base_url.rstrip("/")
        model_id = p_cfg.model_id
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        total_segments = len(plan.segments)
        processed_segments: list[Path] = []

        with tempfile.TemporaryDirectory(prefix="studio_kling_") as work_raw:
            work = Path(work_raw)
            prev_last_frame: Path | None = None

            for seg in plan.segments:
                if cancel_event.is_set():
                    raise InterruptedError("Generation cancelled by user.")

                seg_base = 0.05 + (seg.index / total_segments) * 0.8
                seg_span = 0.8 / total_segments
                seg_duration = max(3, min(45, int(round(seg.target_seconds))))

                frame_path = start_image_path if seg.index == 0 else prev_last_frame
                if frame_path is not None:
                    endpoint = f"{base_url}/image-to-video/{model_id}"
                    payload: dict = {
                        "contents": [
                            {"type": "prompt", "text": seg.prompt},
                            {
                                "type": "first_frame",
                                "url": file_to_data_url(frame_path),
                                "id": "frame_1",
                            },
                        ],
                        "settings": {
                            "duration": seg_duration,
                            "resolution": plan.resolution_tier,
                        },
                        "options": {
                            "watermark_info": {"enabled": p_cfg.watermark},
                        },
                    }
                else:
                    endpoint = f"{base_url}/text-to-video/{model_id}"
                    payload = {
                        "prompt": seg.prompt,
                        "settings": {
                            "duration": seg_duration,
                            "resolution": plan.resolution_tier,
                            "aspect_ratio": plan.aspect_ratio,
                        },
                        "options": {
                            "watermark_info": {"enabled": p_cfg.watermark},
                        },
                    }

                progress_cb(
                    JobStatus.GENERATING,
                    round(seg_base, 3),
                    f"Submitting Kling 4.5 task {seg.index + 1}/{total_segments} ({seg_duration}s {plan.resolution_tier})...",
                    seg.index + 1,
                )

                create_resp = client.post(endpoint, headers=headers, json=payload, timeout=60.0)
                if create_resp.status_code >= 400:
                    raise RuntimeError(f"Kling 4.5 task creation failed: {extract_error_message(create_resp)}")

                body = create_resp.json()
                if body.get("code") not in (0, None):
                    raise RuntimeError(f"Kling 4.5 error {body.get('code')}: {body.get('message')}")
                task_id = (body.get("data") or {}).get("id")
                if not task_id:
                    raise RuntimeError(f"Kling 4.5 response missing data.id: {body}")

                poll_deadline = time.monotonic() + self.settings.task_timeout_seconds
                poll_count = 0
                video_url: str | None = None

                while True:
                    if cancel_event.is_set():
                        raise InterruptedError("Generation cancelled by user.")
                    if time.monotonic() > poll_deadline:
                        raise RuntimeError(f"Kling 4.5 task {task_id} timed out.")

                    poll_resp = client.get(
                        f"{base_url}/tasks",
                        params={"task_ids": task_id},
                        headers=headers,
                        timeout=30.0,
                    )
                    if poll_resp.status_code == 429:
                        sleep_interruptible(max(5.0, self.settings.poll_interval_seconds), cancel_event)
                        continue
                    if poll_resp.status_code >= 400:
                        raise RuntimeError(f"Kling 4.5 status check failed: {extract_error_message(poll_resp)}")

                    poll_body = poll_resp.json()
                    tasks = poll_body.get("data") or []
                    item = tasks[0] if isinstance(tasks, list) and tasks else {}
                    remote_status = str(item.get("status", "")).lower()
                    poll_count += 1
                    frac = min(0.55, 0.08 + poll_count * 0.03)
                    progress_cb(
                        JobStatus.GENERATING,
                        round(seg_base + seg_span * frac, 3),
                        f"Kling 4.5 task {seg.index + 1}/{total_segments}: {remote_status or 'polling'}...",
                        seg.index + 1,
                    )

                    if remote_status == "succeeded":
                        outputs = item.get("outputs") or []
                        for out in outputs:
                            if isinstance(out, dict) and out.get("type") == "video" and out.get("url"):
                                video_url = out["url"]
                                break
                        if not video_url and outputs and isinstance(outputs[0], dict):
                            video_url = outputs[0].get("url")
                        if not video_url:
                            raise RuntimeError(f"Kling 4.5 task {task_id} succeeded without video url.")
                        break
                    if remote_status in {"failed", "cancelled", "expired"}:
                        raise RuntimeError(
                            f"Kling 4.5 task {task_id} ended '{remote_status}': {item.get('message') or poll_body.get('message') or 'no detail'}"
                        )

                    sleep_interruptible(self.settings.poll_interval_seconds, cancel_event)

                raw_seg = work / f"kling_seg_{seg.index:03d}.mp4"
                download_video_file(client, video_url, raw_seg, cancel_event, label="Kling 4.5")

                if seg.index < total_segments - 1:
                    prev_last_frame = extract_last_frame(
                        self.settings, raw_seg, work / f"kling_last_{seg.index:03d}.png", cancel_event
                    )

                if plan.target_fps > plan.native_fps:
                    progress_cb(
                        JobStatus.INTERPOLATING,
                        round(seg_base + seg_span * 0.72, 3),
                        f"Interpolating segment {seg.index + 1}/{total_segments} to {plan.target_fps} fps...",
                        seg.index + 1,
                    )
                    interp_seg = work / f"kling_seg_{seg.index:03d}_interp.mp4"
                    interpolate_segment(
                        self.settings, raw_seg, interp_seg, plan.native_fps, plan.target_fps, plan.interpolation, cancel_event
                    )
                    processed_segments.append(interp_seg)
                else:
                    processed_segments.append(raw_seg)

            progress_cb(
                JobStatus.STITCHING,
                0.92,
                f"Stitching {len(processed_segments)} Kling 4.5 segment(s) into {plan.target_fps} fps MP4...",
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
        env_name, api_key = self.settings.resolve_provider_api_key("kling_4_5", req.api_key_env_override)
        if not api_key:
            raise RuntimeError(
                f"Environment variable '{env_name}' is not set on the server for Kling 4.5. "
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
