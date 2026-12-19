"""Seedance 2.5 engine targeting BytePlus ModelArk / Volcengine Ark-compatible APIs.

Reads the provider API key from the environment variable named by SEEDANCE_API_KEY_ENV
(default: ARK_API_KEY). The secret key is kept exclusively on the server and never
returned in API responses or logs.

Verified Ark endpoints:
- POST {SEEDANCE_BASE_URL}/contents/generations/tasks
- GET  {SEEDANCE_BASE_URL}/contents/generations/tasks/{task_id}
- DELETE {SEEDANCE_BASE_URL}/contents/generations/tasks/{task_id}  (queued cancel)
"""

from __future__ import annotations

import base64
import logging
import mimetypes
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable

import httpx

from .config import Settings
from .interpolation import interpolate_segment, stitch_segments
from .models import GenerateRequest, GenerationPlan, JobStatus
from .planner import map_seedance_ratio, map_seedance_resolution

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[JobStatus, float, str, int], None]


def _file_to_data_url(path: Path) -> str:
    mime, _ = mimetypes.guess_type(path.name)
    if not mime or not mime.startswith("image/"):
        mime = "image/png"
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def _extract_error_message(response: httpx.Response) -> str:
    try:
        data = response.json()
        err = data.get("error")
        if isinstance(err, dict):
            msg = err.get("message") or err.get("code") or str(err)
            return f"HTTP {response.status_code}: {msg}"
        if isinstance(data.get("message"), str):
            return f"HTTP {response.status_code}: {data['message']}"
    except Exception:
        pass
    return f"HTTP {response.status_code}: {response.text[:300]}"


class Seedance25Engine:
    """Calls an Ark-compatible Seedance 2.5 endpoint with last-frame chaining & interpolation."""

    def __init__(self, settings: Settings, http_client: httpx.Client | None = None) -> None:
        self.settings = settings
        self._injected_client = http_client

    def _get_api_key(self) -> str:
        key = self.settings.resolve_seedance_api_key()
        if not key:
            raise RuntimeError(
                f"Environment variable '{self.settings.seedance_api_key_env}' is not set on the server. "
                f"Export {self.settings.seedance_api_key_env}=<your-key> before starting the backend "
                "(do not commit or share the key value in chat)."
            )
        return key

    def _headers(self, api_key: str) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

    def _sleep_interruptible(self, seconds: float, cancel_event: threading.Event) -> None:
        deadline = time.monotonic() + max(0.0, seconds)
        while time.monotonic() < deadline:
            if cancel_event.is_set():
                raise InterruptedError("Generation cancelled by user.")
            time.sleep(min(0.25, max(0.0, deadline - time.monotonic())))

    def _cancel_remote_task(self, client: httpx.Client, base_url: str, headers: dict[str, str], task_id: str) -> None:
        try:
            client.delete(f"{base_url}/contents/generations/tasks/{task_id}", headers=headers, timeout=15.0)
        except Exception as exc:
            logger.debug("Best-effort Ark cancel for %s failed: %s", task_id, exc)

    def _download_video(self, client: httpx.Client, video_url: str, dest: Path, cancel_event: threading.Event) -> None:
        with client.stream("GET", video_url, timeout=180.0, follow_redirects=True) as resp:
            if resp.status_code >= 400:
                raise RuntimeError(f"Failed to download Seedance video (HTTP {resp.status_code}).")
            with dest.open("wb") as out:
                for chunk in resp.iter_bytes(chunk_size=1024 * 256):
                    if cancel_event.is_set():
                        raise InterruptedError("Generation cancelled during video download.")
                    if chunk:
                        out.write(chunk)
        if not dest.exists() or dest.stat().st_size == 0:
            raise RuntimeError("Downloaded Seedance video file was empty.")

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
        base_url = self.settings.seedance_base_url.rstrip("/")
        headers = self._headers(api_key)
        resolution = map_seedance_resolution(req.width, req.height)
        base_ratio = map_seedance_ratio(req.width, req.height)
        total_segments = len(plan.segments)
        processed_segments: list[Path] = []

        with tempfile.TemporaryDirectory(prefix="openframe_seedance_") as work_raw:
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
                            "image_url": {"url": _file_to_data_url(start_image_path)},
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
                    "model": self.settings.seedance_model_id,
                    "content": content,
                    "duration": seg_duration,
                    "resolution": resolution,
                    "ratio": "adaptive" if has_first_frame else base_ratio,
                    "generate_audio": req.generate_audio,
                    "watermark": self.settings.seedance_watermark,
                    "seed": seg.seed,
                }
                if seg.index < total_segments - 1:
                    payload["return_last_frame"] = True

                progress_cb(
                    JobStatus.GENERATING,
                    round(seg_base, 3),
                    f"Submitting Seedance 2.5 task {seg.index + 1}/{total_segments} ({seg_duration}s {resolution})...",
                    seg.index + 1,
                )

                create_resp = client.post(
                    f"{base_url}/contents/generations/tasks",
                    headers=headers,
                    json=payload,
                    timeout=60.0,
                )
                if create_resp.status_code >= 400:
                    raise RuntimeError(f"Seedance task creation failed: {_extract_error_message(create_resp)}")

                task_id = create_resp.json().get("id")
                if not task_id:
                    raise RuntimeError("Seedance API response did not include a task id.")

                poll_deadline = time.monotonic() + self.settings.seedance_timeout_seconds
                poll_count = 0
                video_url: str | None = None
                next_last_frame_url: str | None = None

                while True:
                    if cancel_event.is_set():
                        self._cancel_remote_task(client, base_url, headers, task_id)
                        raise InterruptedError("Generation cancelled by user.")
                    if time.monotonic() > poll_deadline:
                        raise RuntimeError(
                            f"Seedance task {task_id} timed out after {int(self.settings.seedance_timeout_seconds)}s."
                        )

                    poll_resp = client.get(
                        f"{base_url}/contents/generations/tasks/{task_id}",
                        headers=headers,
                        timeout=30.0,
                    )
                    if poll_resp.status_code == 429:
                        # Respect rate limits gently.
                        self._sleep_interruptible(max(5.0, self.settings.seedance_poll_interval_seconds), cancel_event)
                        continue
                    if poll_resp.status_code >= 400:
                        raise RuntimeError(f"Seedance status check failed: {_extract_error_message(poll_resp)}")

                    data = poll_resp.json()
                    remote_status = str(data.get("status", "")).lower()
                    poll_count += 1
                    frac = min(0.55, 0.08 + poll_count * 0.03)
                    progress_cb(
                        JobStatus.GENERATING,
                        round(seg_base + seg_span * frac, 3),
                        f"Seedance 2.5 task {seg.index + 1}/{total_segments}: {remote_status or 'polling'}...",
                        seg.index + 1,
                    )

                    if remote_status == "succeeded":
                        task_content = data.get("content") or {}
                        video_url = task_content.get("video_url")
                        next_last_frame_url = task_content.get("last_frame_url")
                        if not video_url:
                            raise RuntimeError(f"Seedance task {task_id} succeeded without content.video_url.")
                        break
                    if remote_status in {"failed", "cancelled", "expired"}:
                        err_info = data.get("error") or {}
                        err_msg = err_info.get("message") if isinstance(err_info, dict) else str(err_info)
                        raise RuntimeError(
                            f"Seedance task {task_id} ended with status '{remote_status}': {err_msg or 'no detail'}"
                        )

                    self._sleep_interruptible(self.settings.seedance_poll_interval_seconds, cancel_event)

                raw_seg_path = work / f"seedance_seg_{seg.index:03d}.mp4"
                self._download_video(client, video_url, raw_seg_path, cancel_event)
                prev_last_frame_url = next_last_frame_url

                if plan.target_fps > plan.native_fps:
                    progress_cb(
                        JobStatus.INTERPOLATING,
                        round(seg_base + seg_span * 0.7, 3),
                        f"Interpolating segment {seg.index + 1}/{total_segments} to {plan.target_fps} fps ({plan.interpolation.value})...",
                        seg.index + 1,
                    )
                    interp_seg_path = work / f"seedance_seg_{seg.index:03d}_interp.mp4"
                    interpolate_segment(
                        settings=self.settings,
                        input_path=raw_seg_path,
                        output_path=interp_seg_path,
                        native_fps=plan.native_fps,
                        target_fps=plan.target_fps,
                        engine=plan.interpolation,
                        cancel_event=cancel_event,
                    )
                    processed_segments.append(interp_seg_path)
                else:
                    processed_segments.append(raw_seg_path)

            progress_cb(
                JobStatus.STITCHING,
                0.92,
                f"Stitching {len(processed_segments)} Seedance 2.5 segment(s) into final {plan.target_fps} fps MP4...",
                total_segments,
            )
            stitch_segments(
                settings=self.settings,
                segment_paths=processed_segments,
                output_path=output_path,
                target_fps=plan.target_fps,
                has_audio=req.generate_audio,
                cancel_event=cancel_event,
            )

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
        api_key = self._get_api_key()
        if self._injected_client is not None:
            return self._run_with_client(
                self._injected_client,
                api_key,
                req,
                plan,
                output_path,
                start_image_path,
                progress_cb,
                cancel_event,
            )
        with httpx.Client() as client:
            return self._run_with_client(
                client,
                api_key,
                req,
                plan,
                output_path,
                start_image_path,
                progress_cb,
                cancel_event,
            )
