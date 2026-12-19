"""Unit tests for LTX-2.5 alignment math, 4-120s chunk planning, and FFmpeg/RIFE commands."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.config import Settings
from app.models import GenerateRequest, InterpolationEngine
from app.planner import (
    align_ltx_num_frames,
    align_multiple_of_32,
    build_ffmpeg_concat_cmd,
    build_ffmpeg_extract_last_frame_cmd,
    build_ffmpeg_minterpolate_cmd,
    build_generation_plan,
    build_rife_cmd,
    resolve_interpolation_factor,
    split_duration_chunks,
)


def _settings(mode: str = "ltx25") -> Settings:
    return Settings(engine_mode=mode)  # type: ignore[arg-type]


def test_align_multiple_of_32():
    assert align_multiple_of_32(960) == 960
    assert align_multiple_of_32(544) == 544
    assert align_multiple_of_32(540) == 544
    assert align_multiple_of_32(720) == 704 or align_multiple_of_32(720) == 736
    assert align_multiple_of_32(100) == 256
    assert align_multiple_of_32(4000) == 2048
    for v in (300, 480, 610, 720, 1080, 1280):
        assert align_multiple_of_32(v) % 32 == 0


def test_align_ltx_num_frames_follows_8n_plus_1():
    for seconds in (4, 5, 6.7, 10, 12, 20):
        frames = align_ltx_num_frames(seconds, 24)
        assert frames >= 9
        assert (frames - 1) % 8 == 0
    assert align_ltx_num_frames(4.0, 24) == 97
    assert align_ltx_num_frames(5.0, 24) == 121
    assert align_ltx_num_frames(10.0, 24) == 241


def test_split_duration_chunks_balanced():
    assert split_duration_chunks(4, 10) == [4.0]
    assert split_duration_chunks(10, 10) == [10.0]
    assert split_duration_chunks(12, 10) == [6.0, 6.0]
    chunks_120 = split_duration_chunks(120, 10)
    assert len(chunks_120) == 12
    assert sum(chunks_120) == pytest.approx(120.0)


def test_resolve_interpolation_factor():
    assert resolve_interpolation_factor(24, 144, InterpolationEngine.NONE) == (24, 1.0)
    assert resolve_interpolation_factor(24, 24, InterpolationEngine.FFMPEG) == (24, 1.0)
    assert resolve_interpolation_factor(24, 60, InterpolationEngine.FFMPEG) == (60, 2.5)
    assert resolve_interpolation_factor(24, 144, InterpolationEngine.RIFE) == (144, 6.0)


def test_build_generation_plan_120s_144fps_multishot():
    req = GenerateRequest(
        prompt="Wide drone shot over a misty pine canyon at sunrise, crisp birdsong",
        segment_prompts=["Scene one: sunrise cresting the ridge", "Scene two: descending into fog"],
        duration_seconds=120,
        chunk_seconds=10,
        width=960,
        height=540,
        native_fps=24,
        target_fps=144,
        interpolation=InterpolationEngine.RIFE,
        seed=1234,
        start_image_id="0123456789abcdef.png",
    )
    plan = build_generation_plan(req, _settings())
    assert plan.aligned_width == 960
    assert plan.aligned_height == 544
    assert len(plan.segments) == 12
    assert plan.segments[0].uses_uploaded_start_image is True
    assert plan.segments[0].uses_previous_last_frame is False
    assert plan.segments[0].prompt == "Scene one: sunrise cresting the ridge"
    assert plan.segments[1].prompt == "Scene two: descending into fog"
    assert plan.segments[1].uses_previous_last_frame is True
    assert plan.segments[2].prompt == req.prompt
    assert all((s.num_frames - 1) % 8 == 0 for s in plan.segments)
    assert plan.segments[0].seed == 1234
    assert plan.segments[1].seed == 1235
    assert plan.target_fps == 144
    assert plan.interpolation_factor == 6.0
    assert plan.estimated_output_frames == plan.total_native_frames * 6
    assert any("144 fps" in w for w in plan.warnings)
    assert any("chained segments" in w for w in plan.warnings)


def test_build_generation_plan_two_stage_upscale():
    req = GenerateRequest(
        prompt="Ocean waves crashing against basalt cliffs in golden hour light",
        duration_seconds=5,
        width=1280,
        height=720,
        two_stage_upscale=True,
        interpolation=InterpolationEngine.NONE,
        target_fps=24,
    )
    plan = build_generation_plan(req, _settings())
    assert plan.stage1_width % 32 == 0
    assert plan.stage1_height % 32 == 0
    assert plan.output_width == plan.stage1_width * 2
    assert plan.output_height == plan.stage1_height * 2
    assert plan.target_fps == 24


def test_build_generation_plan_demo_warning():
    req = GenerateRequest(prompt="Test synthetic pipeline", duration_seconds=4)
    plan = build_generation_plan(req, _settings("demo"))
    assert plan.engine_mode == "demo"
    assert plan.model_id == "synthetic-demo-pattern"
    assert any("DEMO mode" in w for w in plan.warnings)


def test_build_generation_plan_exceeds_server_max():
    req = GenerateRequest(prompt="Long sequence test", duration_seconds=60)
    restricted = Settings(max_duration_seconds=30)
    with pytest.raises(ValueError, match="exceeds server max"):
        build_generation_plan(req, restricted)


def test_command_builders():
    interp = build_ffmpeg_minterpolate_cmd("ffmpeg", Path("in.mp4"), Path("out.mp4"), 144)
    assert "minterpolate=fps=144:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1" in interp
    assert "-movflags" in interp

    concat = build_ffmpeg_concat_cmd("ffmpeg", Path("list.txt"), Path("final.mp4"), 60, has_audio=True)
    assert "-f" in concat and "concat" in concat and "aac" in concat

    concat_no_audio = build_ffmpeg_concat_cmd("ffmpeg", Path("list.txt"), Path("final.mp4"), 60, has_audio=False)
    assert "-an" in concat_no_audio

    last_frame = build_ffmpeg_extract_last_frame_cmd("ffmpeg", Path("seg.mp4"), Path("last.png"))
    assert "-sseof" in last_frame and str(Path("last.png")) == last_frame[-1]

    rife = build_rife_cmd("rife-ncnn-vulkan", Path("in"), Path("out"), 726, "rife-v4.6")
    assert rife == [
        "rife-ncnn-vulkan",
        "-i",
        "in",
        "-o",
        "out",
        "-n",
        "726",
        "-m",
        "rife-v4.6",
        "-f",
        "%08d.png",
    ]
