"""API integration tests for multi-provider health, key-env renaming, uploads, job lifecycle, and auth."""

from __future__ import annotations

import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import JobStatus


class StubRouter:
    def __init__(self, delay_seconds: float = 0.0) -> None:
        self.delay_seconds = delay_seconds

    def generate(self, req, plan, output_path: Path, start_image_path, progress_cb, cancel_event):
        for seg in plan.segments:
            if cancel_event.is_set():
                raise InterruptedError("Cancelled in stub")
            progress_cb(
                JobStatus.GENERATING,
                (seg.index + 0.5) / max(1, len(plan.segments)),
                f"Stub {plan.provider_display_name} segment {seg.index + 1}/{len(plan.segments)}",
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


def _make_client(tmp_path: Path, auth_token: str | None = None, delay: float = 0.0, enable_demo: bool = True):
    settings = Settings(
        default_provider="seedance26",
        enable_demo_provider=enable_demo,
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "outputs",
        upload_dir=tmp_path / "uploads",
        auth_token=auth_token,
        rife_bin="/nonexistent/rife-binary",
    )
    app = create_app(settings)
    app.state.job_manager.engine = StubRouter(delay_seconds=delay)
    return TestClient(app)


def test_health_lists_all_four_models_and_no_ltx(tmp_path: Path):
    with _make_client(tmp_path, enable_demo=False) as client:
        res = client.get("/health")
        assert res.status_code == 200
        body = res.json()
        ids = [p["id"] for p in body["providers"]]
        assert ids == ["seedance26", "happywan_prime", "kling_4_5", "pixverse_v7"]
        assert "ltx" not in str(body).lower()
        assert body["auth_required"] is False
        assert 144 in body["target_fps_options"]
        seedance = body["providers"][0]
        assert seedance["model_id"] == "dreamina-seedance-2-6-261215"
        assert "4k" in seedance["resolutions"]
        assert "480p" not in seedance["resolutions"]


def test_rename_provider_key_env_without_exposing_secret(tmp_path: Path, monkeypatch):
    secret = "sk-top-secret-never-return"
    monkeypatch.setenv("MY_OWN_KLING_KEY", secret)
    with _make_client(tmp_path, enable_demo=False) as client:
        res = client.put(
            "/api/v1/providers/config",
            json={"target": "kling_4_5", "api_key_env": "MY_OWN_KLING_KEY"},
        )
        assert res.status_code == 200
        data = res.json()
        kling = next(p for p in data["providers"] if p["id"] == "kling_4_5")
        assert kling["api_key_env"] == "MY_OWN_KLING_KEY"
        assert kling["api_key_configured"] is True
        assert secret not in str(data)

        # Reject reserved system env var names.
        bad = client.put(
            "/api/v1/providers/config",
            json={"target": "kling_4_5", "api_key_env": "PATH"},
        )
        assert bad.status_code == 400


def test_upload_image_and_job_lifecycle_per_provider(tmp_path: Path):
    with _make_client(tmp_path) as client:
        upload = client.post(
            "/api/v1/uploads/image",
            files={"file": ("frame.png", b"\x89PNG\r\n\x1a\nfake", "image/png")},
        )
        assert upload.status_code == 200
        image_id = upload.json()["image_id"]

        rife_err = client.post(
            "/api/v1/jobs",
            json={
                "provider": "pixverse_v7",
                "prompt": "RIFE unavailable test",
                "duration_seconds": 10,
                "native_fps": 24,
                "target_fps": 144,
                "interpolation": "rife",
            },
        )
        assert rife_err.status_code == 400

        submit = client.post(
            "/api/v1/jobs",
            json={
                "provider": "pixverse_v7",
                "prompt": "A fox trotting across sunlit pine needles",
                "duration_seconds": 120,
                "chunk_seconds": 60,
                "width": 2560,
                "height": 1440,
                "native_fps": 24,
                "target_fps": 60,
                "interpolation": "ffmpeg",
                "start_image_id": image_id,
            },
        )
        assert submit.status_code == 202
        job_id = submit.json()["id"]
        assert submit.json()["provider"] == "pixverse_v7"
        assert submit.json()["total_segments"] == 2
        assert submit.json()["plan"]["resolution_tier"] == "2k"

        final = None
        for _ in range(50):
            poll = client.get(f"/api/v1/jobs/{job_id}")
            if poll.json()["status"] == "succeeded":
                final = poll.json()
                break
            time.sleep(0.05)

        assert final is not None
        assert final["has_video"] is True
        dl = client.get(f"/api/v1/jobs/{job_id}/video")
        assert dl.status_code == 200
        assert dl.headers["content-type"] == "video/mp4"
        assert client.delete(f"/api/v1/jobs/{job_id}").status_code == 204


def test_cancel_running_job_and_auth_guard(tmp_path: Path):
    with _make_client(tmp_path, auth_token="lan-secret", delay=0.5) as client:
        assert client.get("/health").json()["auth_required"] is True
        assert client.get("/api/v1/jobs").status_code == 401
        headers = {"Authorization": "Bearer lan-secret"}

        submit = client.post(
            "/api/v1/jobs",
            headers=headers,
            json={"provider": "happywan_prime", "prompt": "Slow cancel test", "duration_seconds": 40},
        )
        assert submit.status_code == 202
        job_id = submit.json()["id"]
        time.sleep(0.08)
        assert client.post(f"/api/v1/jobs/{job_id}/cancel", headers=headers).status_code == 200

        state = None
        for _ in range(40):
            poll = client.get(f"/api/v1/jobs/{job_id}", headers=headers)
            if poll.json()["status"] == "cancelled":
                state = "cancelled"
                break
            time.sleep(0.05)
        assert state == "cancelled"


def test_reject_path_traversal_and_disabled_demo(tmp_path: Path):
    with _make_client(tmp_path, enable_demo=False) as client:
        bad_demo = client.post(
            "/api/v1/plan",
            json={"provider": "demo", "prompt": "Demo disabled check", "duration_seconds": 5},
        )
        assert bad_demo.status_code == 400

        bad_img = client.post(
            "/api/v1/jobs",
            json={
                "provider": "seedance26",
                "prompt": "Path traversal guard check",
                "duration_seconds": 5,
                "start_image_id": "../../etc/passwd",
            },
        )
        assert bad_img.status_code == 400
