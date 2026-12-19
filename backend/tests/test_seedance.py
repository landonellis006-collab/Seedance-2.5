"""Unit tests for Seedance 2.5 Ark-compatible engine, env-var naming, chaining, and secret safety."""

from __future__ import annotations

import json
import threading
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import GenerateRequest, InterpolationEngine
from app.planner import (
    build_generation_plan,
    map_seedance_ratio,
    map_seedance_resolution,
    split_integer_duration_chunks,
)
from app.seedance_engine import Seedance25Engine


def test_seedance_helpers_and_120s_plan():
    assert split_integer_duration_chunks(120, 30) == [30, 30, 30, 30]
    assert split_integer_duration_chunks(10, 30) == [10]
    assert split_integer_duration_chunks(31, 30) == [16, 15]
    assert map_seedance_resolution(960, 544) == "480p"
    assert map_seedance_resolution(1280, 704) == "720p"
    assert map_seedance_resolution(1920, 1088) == "1080p"
    assert map_seedance_ratio(1280, 720) == "16:9"
    assert map_seedance_ratio(720, 1280) == "9:16"
    assert map_seedance_ratio(640, 640) == "1:1"

    settings = Settings(engine_mode="seedance25", max_chunk_seconds=30)
    req = GenerateRequest(
        prompt="Wide coastal cliff flyover at golden hour",
        duration_seconds=120,
        chunk_seconds=30,
        width=1280,
        height=704,
        target_fps=144,
        interpolation=InterpolationEngine.FFMPEG,
    )
    plan = build_generation_plan(req, settings)
    assert plan.engine_mode == "seedance25"
    assert plan.model_id == "dreamina-seedance-2-5-260628"
    assert len(plan.segments) == 4
    assert [s.actual_seconds for s in plan.segments] == [30.0, 30.0, 30.0, 30.0]
    assert plan.segments[0].uses_previous_last_frame is False
    assert plan.segments[1].uses_previous_last_frame is True
    assert any("return_last_frame" in w for w in plan.warnings)


def test_seedance_health_reports_env_name_never_secret(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    secret = "sk-never-leak-this-secret-value"
    monkeypatch.setenv("MY_CUSTOM_SEEDANCE_KEY", secret)
    settings = Settings(
        engine_mode="seedance25",
        seedance_api_key_env="MY_CUSTOM_SEEDANCE_KEY",
        max_chunk_seconds=30,
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "outputs",
        upload_dir=tmp_path / "uploads",
    )
    with TestClient(create_app(settings)) as client:
        res = client.get("/health")
        assert res.status_code == 200
        body = res.json()
        assert body["engine_mode"] == "seedance25"
        assert body["seedance_api_key_env"] == "MY_CUSTOM_SEEDANCE_KEY"
        assert body["seedance_api_key_configured"] is True
        assert secret not in json.dumps(body)


def test_seedance_missing_env_key_errors_clearly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("MISSING_KEY_NAME", raising=False)
    settings = Settings(
        engine_mode="seedance25",
        seedance_api_key_env="MISSING_KEY_NAME",
        max_chunk_seconds=30,
    )
    req = GenerateRequest(prompt="Test missing key handling", duration_seconds=5)
    plan = build_generation_plan(req, settings)
    engine = Seedance25Engine(settings)
    with pytest.raises(RuntimeError, match="MISSING_KEY_NAME"):
        engine.generate(req, plan, tmp_path / "out.mp4", None, lambda *_: None, threading.Event())


def test_seedance_chaining_uses_named_key_and_last_frame_url(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("CUSTOM_ARK_KEY", "test-key-value")
    posted_payloads: list[dict] = []
    auth_headers: list[str] = []
    task_counter = {"n": 0}
    poll_counts: dict[str, int] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v3/contents/generations/tasks" and request.method == "POST":
            auth_headers.append(request.headers.get("Authorization", ""))
            payload = json.loads(request.content.decode("utf-8"))
            posted_payloads.append(payload)
            task_counter["n"] += 1
            tid = f"cgt-task-{task_counter['n']}"
            poll_counts[tid] = 0
            return httpx.Response(200, json={"id": tid})

        if request.url.path.startswith("/api/v3/contents/generations/tasks/") and request.method == "GET":
            tid = request.url.path.rsplit("/", 1)[-1]
            poll_counts[tid] += 1
            if poll_counts[tid] == 1:
                return httpx.Response(200, json={"id": tid, "status": "queued"})
            return httpx.Response(
                200,
                json={
                    "id": tid,
                    "status": "succeeded",
                    "content": {
                        "video_url": f"https://cdn.example/{tid}.mp4",
                        "last_frame_url": f"https://cdn.example/{tid}_last.png",
                    },
                },
            )

        if request.url.host == "cdn.example" and request.method == "GET":
            return httpx.Response(200, content=b"\x00\x00\x00\x18ftypmp42stub")

        return httpx.Response(404)

    settings = Settings(
        engine_mode="seedance25",
        seedance_base_url="https://ark.ap-southeast.bytepluses.com/api/v3",
        seedance_model_id="dreamina-seedance-2-5-260628",
        seedance_api_key_env="CUSTOM_ARK_KEY",
        seedance_poll_interval_seconds=0.01,
        max_chunk_seconds=30,
    )
    req = GenerateRequest(
        prompt="Slow cinematic drone flight over misty canyon",
        segment_prompts=["Part one: sunrise ridge", "Part two: diving into mist"],
        duration_seconds=40,
        chunk_seconds=30,
        width=1280,
        height=704,
        native_fps=24,
        target_fps=24,
        interpolation=InterpolationEngine.NONE,
        seed=99,
    )
    plan = build_generation_plan(req, settings)
    assert len(plan.segments) == 2

    # Monkeypatch stitch_segments so the test runs without ffmpeg installed.
    import app.seedance_engine as se

    stitched_inputs: list[Path] = []

    def fake_stitch(settings, segment_paths, output_path, target_fps, has_audio, cancel_event=None):
        stitched_inputs.extend(segment_paths)
        output_path.write_bytes(b"stitched-mp4")
        return output_path

    monkeypatch.setattr(se, "stitch_segments", fake_stitch)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    engine = Seedance25Engine(settings, http_client=client)
    out = tmp_path / "final.mp4"
    engine.generate(req, plan, out, None, lambda *_: None, threading.Event())

    assert out.read_bytes() == b"stitched-mp4"
    assert len(stitched_inputs) == 2
    assert auth_headers == ["Bearer test-key-value", "Bearer test-key-value"]

    # Segment 1 requests return_last_frame and explicit ratio.
    assert posted_payloads[0]["model"] == "dreamina-seedance-2-5-260628"
    assert posted_payloads[0]["duration"] == 20
    assert posted_payloads[0]["resolution"] == "720p"
    assert posted_payloads[0]["ratio"] == "16:9"
    assert posted_payloads[0]["return_last_frame"] is True

    # Segment 2 chains segment 1's last_frame_url with ratio="adaptive".
    assert posted_payloads[1]["duration"] == 20
    assert posted_payloads[1]["ratio"] == "adaptive"
    assert "return_last_frame" not in posted_payloads[1]
    assert any(
        item.get("type") == "image_url"
        and item.get("role") == "first_frame"
        and item["image_url"]["url"] == "https://cdn.example/cgt-task-1_last.png"
        for item in posted_payloads[1]["content"]
    )
