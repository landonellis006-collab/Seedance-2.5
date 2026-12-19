"""Unit tests for all 4 AI video providers (Seedance 2.6, HappyWan Prime, Kling 4.5, PixVerse V7)
and the AI Director Chatbot Agent (local planner + mocked LLM endpoint).
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

import httpx
import pytest

from app.agent import run_director_agent
from app.config import Settings
from app.happywan_engine import HappyWanPrimeEngine
from app.kling_engine import Kling45Engine
from app.models import AgentChatRequest, ChatMessage, GenerateRequest, InterpolationEngine
from app.pixverse_engine import PixVerseV7Engine
from app.planner import build_generation_plan, map_resolution_tier, split_integer_duration_chunks
from app.seedance_engine import Seedance26Engine


def _stub_media_helpers(monkeypatch, module):
    def fake_extract(settings, video_path, output_png, cancel_event=None):
        output_png.write_bytes(b"\x89PNG\r\n\x1a\nlastframe")
        return output_png

    def fake_stitch(settings, segment_paths, output_path, target_fps, has_audio, cancel_event=None):
        output_path.write_bytes(f"stitched:{len(segment_paths)}".encode())
        return output_path

    if hasattr(module, "extract_last_frame"):
        monkeypatch.setattr(module, "extract_last_frame", fake_extract)
    monkeypatch.setattr(module, "stitch_segments", fake_stitch)


def test_planner_chunking_for_all_four_models():
    assert split_integer_duration_chunks(120, 30) == [30, 30, 30, 30]
    assert split_integer_duration_chunks(120, 45) == [40, 40, 40]
    assert split_integer_duration_chunks(120, 60) == [60, 60]

    tier_s4k, warns_s4k = map_resolution_tier("seedance26", 3840, 2160)
    assert tier_s4k == "4k" and not warns_s4k
    tier_s480, warns_s480 = map_resolution_tier("seedance26", 854, 480)
    assert tier_s480 == "720p" and any("dropped 480p" in w for w in warns_s480)
    tier_k, warns_k = map_resolution_tier("kling_4_5", 1280, 720)
    assert tier_k == "1080p" and any("480p and 1080p" in w for w in warns_k)
    tier_p, _ = map_resolution_tier("pixverse_v7", 2560, 1440)
    assert tier_p == "2k"

    settings = Settings()
    p_seed = build_generation_plan(
        GenerateRequest(provider="seedance26", prompt="Test", duration_seconds=120, chunk_seconds=60, width=3840, height=2160),
        settings,
    )
    assert len(p_seed.segments) == 4  # capped at 30s
    assert p_seed.resolution_tier == "4k"
    assert p_seed.model_id == "dreamina-seedance-2-6-261215"
    p_hw = build_generation_plan(GenerateRequest(provider="happywan_prime", prompt="Test", duration_seconds=120, chunk_seconds=60), settings)
    assert len(p_hw.segments) == 3  # capped at 45s
    p_kl = build_generation_plan(GenerateRequest(provider="kling_4_5", prompt="Test", duration_seconds=120, chunk_seconds=60), settings)
    assert len(p_kl.segments) == 3  # capped at 45s
    p_pv = build_generation_plan(GenerateRequest(provider="pixverse_v7", prompt="Test", duration_seconds=120, chunk_seconds=60), settings)
    assert len(p_pv.segments) == 2  # 60s single-pass beta ceiling


def test_seedance26_engine_named_key_4k_and_chaining(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("MY_SEEDANCE_TOKEN", "seed-secret")
    posted: list[dict] = []
    auths: list[str] = []
    counts: dict[str, int] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "POST" and req.url.path == "/api/v3/contents/generations/tasks":
            auths.append(req.headers["Authorization"])
            posted.append(json.loads(req.content))
            tid = f"sd-{len(posted)}"
            counts[tid] = 0
            return httpx.Response(200, json={"id": tid})
        if req.method == "GET" and req.url.path.startswith("/api/v3/contents/generations/tasks/"):
            tid = req.url.path.rsplit("/", 1)[-1]
            counts[tid] += 1
            if counts[tid] == 1:
                return httpx.Response(200, json={"status": "queued"})
            return httpx.Response(
                200,
                json={"status": "succeeded", "content": {"video_url": f"https://cdn.sd/{tid}.mp4", "last_frame_url": f"https://cdn.sd/{tid}.png"}},
            )
        return httpx.Response(200, content=b"mp4-bytes")

    settings = Settings(
        poll_interval_seconds=0.01,
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "outputs",
        upload_dir=tmp_path / "uploads",
    )
    settings.update_provider_config("seedance26", "MY_SEEDANCE_TOKEN")
    req = GenerateRequest(
        provider="seedance26",
        prompt="Desert rally chase",
        duration_seconds=40,
        chunk_seconds=30,
        width=3840,
        height=2160,
        target_fps=24,
        interpolation=InterpolationEngine.NONE,
    )
    plan = build_generation_plan(req, settings)

    import app.seedance_engine as mod

    _stub_media_helpers(monkeypatch, mod)
    out = tmp_path / "sd.mp4"
    Seedance26Engine(settings, httpx.Client(transport=httpx.MockTransport(handler))).generate(req, plan, out, None, lambda *_: None, threading.Event())
    assert out.read_bytes() == b"stitched:2"
    assert auths == ["Bearer seed-secret", "Bearer seed-secret"]
    assert posted[0]["model"] == "dreamina-seedance-2-6-261215"
    assert posted[0]["resolution"] == "4k"
    assert posted[0]["return_last_frame"] is True
    assert posted[1]["ratio"] == "adaptive"
    assert posted[1]["content"][1]["image_url"]["url"] == "https://cdn.sd/sd-1.png"


def test_happywan_prime_engine_dashscope_headers_and_chaining(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("MY_HW_KEY", "hw-secret")
    posted: list[dict] = []
    async_headers: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "POST" and req.url.path == "/api/v1/services/aigc/video-generation/video-synthesis":
            assert req.headers["Authorization"] == "Bearer hw-secret"
            async_headers.append(req.headers.get("X-DashScope-Async", ""))
            posted.append(json.loads(req.content))
            return httpx.Response(200, json={"output": {"task_id": f"hw-{len(posted)}", "task_status": "PENDING"}})
        if req.method == "GET" and req.url.path.startswith("/api/v1/tasks/"):
            tid = req.url.path.rsplit("/", 1)[-1]
            return httpx.Response(
                200,
                json={"output": {"task_status": "SUCCEEDED", "video_url": f"https://cdn.hw/{tid}.mp4", "last_frame_url": f"https://cdn.hw/{tid}.jpg"}},
            )
        return httpx.Response(200, content=b"hw-mp4")

    settings = Settings(
        poll_interval_seconds=0.01,
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "outputs",
        upload_dir=tmp_path / "uploads",
    )
    settings.update_provider_config("happywan_prime", "MY_HW_KEY")
    req = GenerateRequest(provider="happywan_prime", prompt="Neon Tokyo rain walk", duration_seconds=60, chunk_seconds=45, target_fps=24, interpolation=InterpolationEngine.NONE)
    plan = build_generation_plan(req, settings)

    import app.happywan_engine as mod

    _stub_media_helpers(monkeypatch, mod)
    out = tmp_path / "hw.mp4"
    HappyWanPrimeEngine(settings, httpx.Client(transport=httpx.MockTransport(handler))).generate(req, plan, out, None, lambda *_: None, threading.Event())
    assert out.read_bytes() == b"stitched:2"
    assert async_headers == ["enable", "enable"]
    assert posted[0]["model"] == "happywan-prime"
    assert posted[0]["parameters"]["resolution"] == "720P"
    assert posted[0]["parameters"]["return_last_frame"] is True
    assert posted[1]["input"]["media"][0]["url"] == "https://cdn.hw/hw-1.jpg"


def test_kling_4_5_engine_t2v_and_i2v_chaining(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("MY_KLING_KEY", "kl-secret")
    endpoints: list[str] = []
    payloads: list[dict] = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "POST":
            assert req.headers["Authorization"] == "Bearer kl-secret"
            endpoints.append(req.url.path)
            payloads.append(json.loads(req.content))
            return httpx.Response(200, json={"code": 0, "data": {"id": f"kl-{len(endpoints)}", "status": "submitted"}})
        if req.method == "GET" and req.url.path == "/tasks":
            tid = req.url.params["task_ids"]
            return httpx.Response(
                200,
                json={"code": 0, "data": [{"id": tid, "status": "succeeded", "outputs": [{"type": "video", "url": f"https://cdn.kl/{tid}.mp4"}]}]},
            )
        return httpx.Response(200, content=b"kl-mp4")

    settings = Settings(
        poll_interval_seconds=0.01,
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "outputs",
        upload_dir=tmp_path / "uploads",
    )
    settings.update_provider_config("kling_4_5", "MY_KLING_KEY")
    req = GenerateRequest(provider="kling_4_5", prompt="Dragon over misty peaks", duration_seconds=80, chunk_seconds=45, width=1920, height=1080, target_fps=24, interpolation=InterpolationEngine.NONE)
    plan = build_generation_plan(req, settings)

    import app.kling_engine as mod

    _stub_media_helpers(monkeypatch, mod)
    out = tmp_path / "kl.mp4"
    Kling45Engine(settings, httpx.Client(transport=httpx.MockTransport(handler))).generate(req, plan, out, None, lambda *_: None, threading.Event())
    assert out.read_bytes() == b"stitched:2"
    assert endpoints == ["/text-to-video/kling-4.5-preview", "/image-to-video/kling-4.5-preview"]
    assert payloads[0]["settings"]["duration"] == 40
    assert payloads[1]["contents"][1]["type"] == "first_frame"
    assert payloads[1]["contents"][1]["url"].startswith("data:image/png;base64,")


def test_pixverse_v7_engine_headers_upload_and_chaining(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("MY_PV_KEY", "pv-secret")
    trace_ids: list[str] = []
    endpoints: list[str] = []
    payloads: list[dict] = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "app-api.pixverse.ai":
            assert req.headers["API-KEY"] == "pv-secret"
            trace_ids.append(req.headers["Ai-trace-id"])
            if req.url.path == "/openapi/v2/image/upload":
                return httpx.Response(200, json={"ErrCode": 0, "Resp": {"img_id": 424242}})
            if req.method == "POST":
                endpoints.append(req.url.path)
                payloads.append(json.loads(req.content))
                return httpx.Response(200, json={"ErrCode": 0, "Resp": {"video_id": 900 + len(endpoints)}})
            if req.url.path.startswith("/openapi/v2/video/result/"):
                vid = req.url.path.rsplit("/", 1)[-1]
                return httpx.Response(200, json={"ErrCode": 0, "Resp": {"status": 1, "url": f"https://cdn.pv/{vid}.mp4"}})
        return httpx.Response(200, content=b"pv-mp4")

    settings = Settings(
        poll_interval_seconds=0.01,
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "outputs",
        upload_dir=tmp_path / "uploads",
    )
    settings.update_provider_config("pixverse_v7", "MY_PV_KEY")
    req = GenerateRequest(provider="pixverse_v7", prompt="[0.0s] Ocean sunrise", duration_seconds=90, chunk_seconds=60, width=2560, height=1440, target_fps=24, interpolation=InterpolationEngine.NONE)
    plan = build_generation_plan(req, settings)

    import app.pixverse_engine as mod

    _stub_media_helpers(monkeypatch, mod)
    out = tmp_path / "pv.mp4"
    PixVerseV7Engine(settings, httpx.Client(transport=httpx.MockTransport(handler))).generate(req, plan, out, None, lambda *_: None, threading.Event())
    assert out.read_bytes() == b"stitched:2"
    assert endpoints == ["/openapi/v2/video/text/generate", "/openapi/v2/video/img/generate"]
    assert payloads[0]["model"] == "v7"
    assert payloads[0]["quality"] == "2k"
    assert payloads[1]["img_id"] == 424242
    assert len(set(trace_ids)) == len(trace_ids)  # fresh UUID per request


def test_director_agent_local_planner_all_models(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    settings = Settings()

    resp_pv = run_director_agent(
        AgentChatRequest(messages=[ChatMessage(role="user", content="Make a 2-minute vertical 2k video on PixVerse V7 at 144 fps about Tokyo street food")]),
        settings,
    )
    assert resp_pv.mode == "local_planner"
    assert resp_pv.plan is not None
    assert resp_pv.plan.provider == "pixverse_v7"
    assert resp_pv.plan.duration_seconds == 120
    assert resp_pv.plan.target_fps == 144
    assert resp_pv.plan.aspect_ratio == "9:16"
    assert resp_pv.plan.resolution_label == "2k"
    assert len(resp_pv.plan.segment_prompts) == 2
    assert "[0.0s]" in resp_pv.plan.segment_prompts[0]

    resp_kl = run_director_agent(
        AgentChatRequest(messages=[ChatMessage(role="user", content="90s sci-fi trailer using Kling 4.5")]),
        settings,
    )
    assert resp_kl.plan is not None and resp_kl.plan.provider == "kling_4_5"
    assert len(resp_kl.plan.segment_prompts) == 2

    resp_sd = run_director_agent(
        AgentChatRequest(messages=[ChatMessage(role="user", content="60s 4K documentary on Seedance 2.6")]),
        settings,
    )
    assert resp_sd.plan is not None
    assert resp_sd.plan.provider == "seedance26"
    assert resp_sd.plan.resolution_label == "4k"
    assert resp_sd.plan.width == 3840 and resp_sd.plan.height == 2160


def test_director_agent_llm_mode_uses_named_key(monkeypatch):
    monkeypatch.setenv("MY_DIRECTOR_LLM_KEY", "llm-secret")
    settings = Settings(chatbot_api_key_env="MY_DIRECTOR_LLM_KEY")

    def handler(req: httpx.Request) -> httpx.Response:
        assert req.headers["Authorization"] == "Bearer llm-secret"
        payload = {
            "reply": "Planned a 3-act 90s documentary on HappyWan Prime.",
            "plan": {
                "title": "Alpine Dawn",
                "provider": "happywan_prime",
                "duration_seconds": 90,
                "resolution_label": "1080p",
                "aspect_ratio": "16:9",
                "target_fps": 60,
                "generate_audio": True,
                "global_prompt": "Misty alps documentary",
                "segment_prompts": ["Act 1 sunrise", "Act 2 wildlife"],
            },
        }
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(payload)}}]})

    resp = run_director_agent(
        AgentChatRequest(messages=[ChatMessage(role="user", content="90s alps doc on HappyWan Prime")]),
        settings,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    assert resp.mode == "llm"
    assert resp.plan is not None
    assert resp.plan.provider == "happywan_prime"
    assert resp.plan.duration_seconds == 90
    assert resp.plan.segment_prompts == ["Act 1 sunrise", "Act 2 wildlife"]
