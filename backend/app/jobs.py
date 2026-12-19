"""Thread-safe sequential GPU job queue with persistent JSON metadata and cancellation."""

from __future__ import annotations

import json
import logging
import queue
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

from .config import Settings
from .models import GenerateRequest, GenerationPlan, JobRecord, JobStatus
from .planner import build_generation_plan

logger = logging.getLogger(__name__)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class VideoEngine(Protocol):
    def generate(
        self,
        req: GenerateRequest,
        plan: GenerationPlan,
        output_path: Path,
        start_image_path: Path | None,
        progress_cb,
        cancel_event: threading.Event,
    ) -> Path: ...


class JobManager:
    """Runs video generation jobs sequentially on a worker thread (optimal for single GPU VRAM)."""

    def __init__(self, settings: Settings, engine: VideoEngine) -> None:
        self.settings = settings
        self.engine = engine
        self.settings.ensure_dirs()
        self._store_path = self.settings.data_dir / "jobs.json"

        self._lock = threading.RLock()
        self._jobs: dict[str, JobRecord] = {}
        self._requests: dict[str, GenerateRequest] = {}
        self._cancel_events: dict[str, threading.Event] = {}
        self._work_queue: queue.Queue[tuple[str, Path | None] | None] = queue.Queue()
        self._stop_event = threading.Event()
        self._worker: threading.Thread | None = None

        self._load_existing()

    def start(self) -> None:
        with self._lock:
            if self._worker is not None and self._worker.is_alive():
                return
            self._stop_event.clear()
            self._worker = threading.Thread(target=self._worker_loop, name="openframe-worker", daemon=True)
            self._worker.start()

    def stop(self) -> None:
        self._stop_event.set()
        with self._lock:
            for ev in self._cancel_events.values():
                ev.set()
        self._work_queue.put(None)
        if self._worker is not None:
            self._worker.join(timeout=5)

    def _load_existing(self) -> None:
        if not self._store_path.exists():
            return
        try:
            raw = json.loads(self._store_path.read_text(encoding="utf-8"))
            for item in raw:
                record = JobRecord.model_validate(item)
                # Jobs left running during a previous crash cannot be resumed seamlessly.
                if record.status in {
                    JobStatus.QUEUED,
                    JobStatus.LOADING_MODEL,
                    JobStatus.GENERATING,
                    JobStatus.INTERPOLATING,
                    JobStatus.STITCHING,
                }:
                    record.status = JobStatus.FAILED
                    record.error = "Server restarted before job completed."
                    record.stage_message = "Interrupted by restart"
                    record.updated_at = _utc_now()
                if record.output_file:
                    out = self.settings.output_dir / record.output_file
                    record.has_video = out.exists() and out.stat().st_size > 0
                self._jobs[record.id] = record
        except Exception as exc:
            logger.warning("Failed to load existing job store %s: %s", self._store_path, exc)

    def _persist(self) -> None:
        ordered = sorted(self._jobs.values(), key=lambda j: j.created_at, reverse=True)
        # Keep store bounded.
        if len(ordered) > self.settings.max_jobs_retained:
            for stale in ordered[self.settings.max_jobs_retained :]:
                self._jobs.pop(stale.id, None)
                self._requests.pop(stale.id, None)
                self._cancel_events.pop(stale.id, None)
                if stale.output_file:
                    (self.settings.output_dir / stale.output_file).unlink(missing_ok=True)
            ordered = ordered[: self.settings.max_jobs_retained]

        payload = [j.model_dump(mode="json") for j in ordered]
        tmp = self._store_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(self._store_path)

    def create_job(self, req: GenerateRequest, start_image_path: Path | None = None) -> JobRecord:
        plan = build_generation_plan(req, self.settings)
        job_id = uuid.uuid4().hex[:12]
        record = JobRecord(
            id=job_id,
            status=JobStatus.QUEUED,
            provider=plan.provider,
            provider_display_name=plan.provider_display_name,
            model_id=plan.model_id,
            prompt=req.prompt,
            progress=0.0,
            stage_message=f"Queued for {plan.provider_display_name}",
            current_segment=0,
            total_segments=len(plan.segments),
            output_width=plan.output_width,
            output_height=plan.output_height,
            native_fps=plan.native_fps,
            target_fps=plan.target_fps,
            interpolation=plan.interpolation,
            duration_seconds=plan.actual_native_duration_seconds,
            is_synthetic_demo=(plan.provider == "demo"),
            plan=plan,
        )
        with self._lock:
            self._jobs[job_id] = record
            self._requests[job_id] = req
            self._cancel_events[job_id] = threading.Event()
            self._persist()
        self._work_queue.put((job_id, start_image_path))
        return record.model_copy(deep=True)

    def list_jobs(self) -> list[JobRecord]:
        with self._lock:
            ordered = sorted(self._jobs.values(), key=lambda j: j.created_at, reverse=True)
            return [j.model_copy(deep=True) for j in ordered]

    def get_job(self, job_id: str) -> JobRecord | None:
        with self._lock:
            rec = self._jobs.get(job_id)
            return rec.model_copy(deep=True) if rec else None

    def get_video_path(self, job_id: str) -> Path | None:
        with self._lock:
            rec = self._jobs.get(job_id)
            if not rec or not rec.output_file:
                return None
            path = self.settings.output_dir / rec.output_file
            return path if path.exists() and path.stat().st_size > 0 else None

    def cancel_job(self, job_id: str) -> JobRecord | None:
        with self._lock:
            rec = self._jobs.get(job_id)
            if not rec:
                return None
            if rec.status in {JobStatus.SUCCEEDED, JobStatus.FAILED, JobStatus.CANCELLED}:
                return rec.model_copy(deep=True)
            ev = self._cancel_events.get(job_id)
            if ev:
                ev.set()
            if rec.status == JobStatus.QUEUED:
                rec.status = JobStatus.CANCELLED
                rec.stage_message = "Cancelled before starting"
                rec.finished_at = _utc_now()
            else:
                rec.stage_message = "Cancelling..."
            rec.updated_at = _utc_now()
            self._persist()
            return rec.model_copy(deep=True)

    def delete_job(self, job_id: str) -> bool:
        with self._lock:
            rec = self._jobs.pop(job_id, None)
            if not rec:
                return False
            ev = self._cancel_events.pop(job_id, None)
            if ev:
                ev.set()
            self._requests.pop(job_id, None)
            if rec.output_file:
                (self.settings.output_dir / rec.output_file).unlink(missing_ok=True)
            self._persist()
            return True

    def _update_progress(
        self,
        job_id: str,
        status: JobStatus,
        progress: float,
        message: str,
        current_segment: int,
    ) -> None:
        with self._lock:
            rec = self._jobs.get(job_id)
            if not rec:
                return
            rec.status = status
            rec.progress = max(0.0, min(1.0, progress))
            rec.stage_message = message
            rec.current_segment = current_segment
            rec.updated_at = _utc_now()
            self._persist()

    def _worker_loop(self) -> None:
        while not self._stop_event.is_set():
            item = self._work_queue.get()
            if item is None:
                self._work_queue.task_done()
                break
            job_id, start_image_path = item
            try:
                self._execute_job(job_id, start_image_path)
            except Exception as exc:  # pragma: no cover - defensive guard for worker thread
                logger.exception("Unhandled error in job worker for %s: %s", job_id, exc)
            finally:
                self._work_queue.task_done()

    def _execute_job(self, job_id: str, start_image_path: Path | None) -> None:
        with self._lock:
            rec = self._jobs.get(job_id)
            req = self._requests.get(job_id)
            cancel_event = self._cancel_events.get(job_id)
            if not rec or not req or not cancel_event:
                return
            if rec.status == JobStatus.CANCELLED or cancel_event.is_set():
                return
            rec.started_at = _utc_now()
            rec.updated_at = rec.started_at
            plan = rec.plan
            self._persist()

        output_filename = f"{job_id}.mp4"
        output_path = self.settings.output_dir / output_filename

        def progress_cb(status: JobStatus, progress: float, message: str, current_segment: int) -> None:
            self._update_progress(job_id, status, progress, message, current_segment)

        try:
            self.engine.generate(
                req=req,
                plan=plan,
                output_path=output_path,
                start_image_path=start_image_path,
                progress_cb=progress_cb,
                cancel_event=cancel_event,
            )
            size = output_path.stat().st_size if output_path.exists() else 0
            with self._lock:
                rec = self._jobs.get(job_id)
                if rec:
                    rec.status = JobStatus.SUCCEEDED
                    rec.progress = 1.0
                    rec.stage_message = "Completed"
                    rec.current_segment = rec.total_segments
                    rec.output_file = output_filename
                    rec.output_size_bytes = size
                    rec.has_video = size > 0
                    rec.finished_at = _utc_now()
                    rec.updated_at = rec.finished_at
                    self._persist()
        except InterruptedError as exc:
            output_path.unlink(missing_ok=True)
            with self._lock:
                rec = self._jobs.get(job_id)
                if rec:
                    rec.status = JobStatus.CANCELLED
                    rec.stage_message = str(exc) or "Cancelled"
                    rec.finished_at = _utc_now()
                    rec.updated_at = rec.finished_at
                    self._persist()
        except Exception as exc:
            output_path.unlink(missing_ok=True)
            logger.exception("Job %s failed: %s", job_id, exc)
            with self._lock:
                rec = self._jobs.get(job_id)
                if rec:
                    rec.status = JobStatus.FAILED
                    rec.error = str(exc)
                    rec.stage_message = "Failed"
                    rec.finished_at = _utc_now()
                    rec.updated_at = rec.finished_at
                    self._persist()
