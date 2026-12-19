"""API integration tests for FastAPI routes, job lifecycle, uploads, auth, and range downloads."""

from __future__ import annotations

import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import JobStatus


class StubEngine:
    """Fast deterministic engine used strictly inside API unit tests."""

    def __init__(self, delay_seconds: float = 0.0) -> None:
        self.delay_seconds = delay_seconds

    def generate(self, req, plan, output_path: Path, start_image_path, progress_cb, cancel_event):
        for seg in plan.segments:
            if cancel_event.is_set():
                raise InterruptedError("Cancelled in stub")
            progress_cb(
                JobStatus.GENERATING,
                (seg.index + 0.5) / max(1, len(plan.segments)),
                f"Stub segment {seg.index + 1}/{len(plan.segments)}",
                seg.index + 1,
            )
            if self.delay_seconds > 0:
                deadline = time.monotonic() + self.delay_seconds
                while time.monotonic() < deadline:
                    if cancel_event.is_set():
                        raise InterruptedError("Cancelled in stub")
                    time.sleep(0.02)
        output_path.write_bytes(b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isomstubdata")
        return output_path


def _make_client(tmp_path: Path, auth_token: str | None = None, delay: float = 0.0):
    settings = Settings(
        engine_mode="demo",
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "outputs",
        upload_dir=tmp_path / "uploads",
        auth_token=auth_token,
        rife_bin="/nonexistent/rife-binary",
    )
    app = create_app(settings)
    app.state.job_manager.engine = StubEngine(delay_seconds=delay)
    return TestClient(app)


def test_health_endpoint(tmp_path: Path):
    with _make_client(tmp_path) as client:
        res = client.get("/health")
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "ok"
        assert body["engine_mode"] == "demo"
        assert body["is_demo_mode"] is True
        assert body["auth_required"] is False
        assert 144 in body["target_fps_options"]
        assert body["max_duration_seconds"] == 120


def test_plan_endpoint_and_validation(tmp_path: Path):
    with _make_client(tmp_path) as client:
        res = client.post(
            "/api/v1/plan",
            json={
                "prompt": "A serene snowy mountain valley at twilight with drifting snow",
                "duration_seconds": 30,
                "chunk_seconds": 10,
                "width": 960,
                "height": 540,
                "native_fps": 24,
                "target_fps": 144,
                "interpolation": "ffmpeg",
            },
        )
        assert res.status_code == 200
        plan = res.json()
        assert plan["aligned_height"] == 544
        assert len(plan["segments"]) == 3
        assert plan["target_fps"] == 144

        bad = client.post(
            "/api/v1/plan",
            json={"prompt": "hi", "duration_seconds": 10},
        )
        assert bad.status_code == 422

        bad_dur = client.post(
            "/api/v1/plan",
            json={"prompt": "Valid prompt text", "duration_seconds": 180},
        )
        assert bad_dur.status_code == 422


def test_upload_image_and_job_lifecycle(tmp_path: Path):
    with _make_client(tmp_path) as client:
        bad_upload = client.post(
            "/api/v1/uploads/image",
            files={"file": ("note.txt", b"hello", "text/plain")},
        )
        assert bad_upload.status_code == 400

        upload = client.post(
            "/api/v1/uploads/image",
            files={"file": ("frame.png", b"\x89PNG\r\n\x1a\nfake", "image/png")},
        )
        assert upload.status_code == 200
        image_id = upload.json()["image_id"]

        rife_err = client.post(
            "/api/v1/jobs",
            json={
                "prompt": "RIFE unavailable test prompt",
                "duration_seconds": 4,
                "native_fps": 24,
                "target_fps": 144,
                "interpolation": "rife",
            },
        )
        assert rife_err.status_code == 400

        submit = client.post(
            "/api/v1/jobs",
            json={
                "prompt": "A fox trotting across sunlit pine needles",
                "duration_seconds": 8,
                "native_fps": 24,
                "target_fps": 60,
                "interpolation": "ffmpeg",
                "start_image_id": image_id,
            },
        )
        assert submit.status_code == 202
        job_id = submit.json()["id"]

        final = None
        for _ in range(50):
            poll = client.get(f"/api/v1/jobs/{job_id}")
            assert poll.status_code == 200
            data = poll.json()
            if data["status"] == "succeeded":
                final = data
                break
            time.sleep(0.05)

        assert final is not None
        assert final["has_video"] is True
        assert final["plan"]["segments"][0]["uses_uploaded_start_image"] is True

        dl = client.get(f"/api/v1/jobs/{job_id}/video")
        assert dl.status_code == 200
        assert dl.headers["content-type"] == "video/mp4"
        assert dl.content.startswith(b"\x00\x00\x00\x18ftypmp42")

        listing = client.get("/api/v1/jobs")
        assert listing.status_code == 200
        assert any(j["id"] == job_id for j in listing.json())

        delete = client.delete(f"/api/v1/jobs/{job_id}")
        assert delete.status_code == 204
        assert client.get(f"/api/v1/jobs/{job_id}").status_code == 404
        assert client.get(f"/api/v1/jobs/{job_id}/video").status_code == 404


def test_cancel_running_job(tmp_path: Path):
    with _make_client(tmp_path, delay=0.5) as client:
        submit = client.post(
            "/api/v1/jobs",
            json={"prompt": "Slow cancellation test prompt", "duration_seconds": 8},
        )
        assert submit.status_code == 202
        job_id = submit.json()["id"]

        time.sleep(0.08)
        cancel = client.post(f"/api/v1/jobs/{job_id}/cancel")
        assert cancel.status_code == 200

        state = None
        for _ in range(40):
            poll = client.get(f"/api/v1/jobs/{job_id}")
            if poll.json()["status"] == "cancelled":
                state = poll.json()["status"]
                break
            time.sleep(0.05)
        assert state == "cancelled"


def test_optional_bearer_token_auth(tmp_path: Path):
    with _make_client(tmp_path, auth_token="my-lan-secret") as client:
        # /health remains accessible so the Android app can detect auth_required=true.
        h = client.get("/health")
        assert h.status_code == 200
        assert h.json()["auth_required"] is True

        assert client.get("/api/v1/jobs").status_code == 401
        assert client.get("/api/v1/jobs", headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert client.get("/api/v1/jobs", headers={"Authorization": "Bearer my-lan-secret"}).status_code == 200


def test_reject_path_traversal_start_image(tmp_path: Path):
    with _make_client(tmp_path) as client:
        res = client.post(
            "/api/v1/jobs",
            json={
                "prompt": "Path traversal guard check",
                "duration_seconds": 4,
                "start_image_id": "../../etc/passwd",
            },
        )
        assert res.status_code == 400
