"""Pure planning and alignment logic for LTX-2.5 multi-segment generation and interpolation."""

from __future__ import annotations

import math
import random
from pathlib import Path

from .config import Settings
from .models import (
    GenerateRequest,
    GenerationPlan,
    InterpolationEngine,
    SegmentPlan,
)


def align_multiple_of_32(value: int, minimum: int = 256, maximum: int = 2048) -> int:
    """Round pixel dimension to the nearest multiple of 32 (required by LTX-2.5)."""
    clamped = max(minimum, min(maximum, int(value)))
    rounded = int(round(clamped / 32.0)) * 32
    return max(minimum, min(maximum, rounded))


def align_ltx_num_frames(target_seconds: float, fps: int) -> int:
    """Return the nearest frame count satisfying LTX-2.5's (num_frames - 1) % 8 == 0 rule.

    Valid examples: 97 (~4.0s @ 24fps), 121 (~5.0s), 161 (~6.7s), 241 (~10.0s).
    Minimum returned value is 9 (required for video).
    """
    raw = max(9, int(round(target_seconds * fps)))
    n = round((raw - 1) / 8.0)
    return max(9, int(n * 8 + 1))


def split_duration_chunks(total_seconds: int, max_chunk_seconds: int) -> list[float]:
    """Split a 4-120s total duration into balanced segments without tiny trailing clips.

    For example, 12s with max_chunk=10 becomes [6.0, 6.0] instead of [10.0, 2.0].
    """
    total = float(total_seconds)
    cap = float(max(4, max_chunk_seconds))
    if total <= cap:
        return [total]
    count = math.ceil(total / cap)
    base = total / count
    return [round(base, 3) for _ in range(count)]


def split_integer_duration_chunks(total_seconds: int, max_chunk_seconds: int) -> list[int]:
    """Split total_seconds into balanced integer segments summing exactly to total_seconds."""
    cap = max(4, max_chunk_seconds)
    if total_seconds <= cap:
        return [total_seconds]
    count = math.ceil(total_seconds / cap)
    base, rem = divmod(total_seconds, count)
    return [base + (1 if i < rem else 0) for i in range(count)]


def map_seedance_resolution(width: int, height: int) -> str:
    """Map pixel dimensions to Seedance 2.5's supported resolution tiers (480p, 720p, 1080p)."""
    short_edge = min(width, height)
    if short_edge <= 576:
        return "480p"
    if short_edge <= 800:
        return "720p"
    return "1080p"


def map_seedance_ratio(width: int, height: int) -> str:
    """Map pixel dimensions to the nearest Seedance 2.5 aspect ratio string."""
    target = width / float(max(1, height))
    candidates = {
        "21:9": 21.0 / 9.0,
        "16:9": 16.0 / 9.0,
        "4:3": 4.0 / 3.0,
        "1:1": 1.0,
        "3:4": 3.0 / 4.0,
        "9:16": 9.0 / 16.0,
    }
    return min(candidates.items(), key=lambda item: abs(item[1] - target))[0]


def resolve_interpolation_factor(native_fps: int, target_fps: int, engine: InterpolationEngine) -> tuple[int, float]:
    """Resolve effective output FPS and frame multiplier."""
    if engine == InterpolationEngine.NONE or target_fps <= native_fps:
        return native_fps, 1.0
    return target_fps, round(target_fps / float(native_fps), 4)


def build_generation_plan(req: GenerateRequest, settings: Settings) -> GenerationPlan:
    """Compute aligned dimensions, multi-segment frame schedule, and helpful warnings."""
    is_seedance = settings.engine_mode == "seedance25"
    aligned_w = align_multiple_of_32(req.width)
    aligned_h = align_multiple_of_32(req.height)

    warnings: list[str] = []
    if is_seedance:
        tier = map_seedance_resolution(req.width, req.height)
        ratio = map_seedance_ratio(req.width, req.height)
        stage1_w, stage1_h = req.width, req.height
        output_w, output_h = req.width, req.height
        aligned_w, aligned_h = req.width, req.height
        warnings.append(
            f"Seedance 2.5 API tier: {tier}, ratio {ratio} (switches to 'adaptive' when a first-frame image is used)."
        )
        if req.two_stage_upscale:
            warnings.append("two_stage_upscale is ignored in seedance25 mode (LTX-2.5 only).")
    else:
        if aligned_w != req.width or aligned_h != req.height:
            warnings.append(
                f"Dimensions adjusted from {req.width}x{req.height} to {aligned_w}x{aligned_h} (must be divisible by 32)."
            )

        if req.two_stage_upscale:
            # Stage 1 runs at half resolution (aligned to 32), stage 2 upsamples latents x2.
            stage1_w = align_multiple_of_32(aligned_w // 2, minimum=256, maximum=1024)
            stage1_h = align_multiple_of_32(aligned_h // 2, minimum=256, maximum=1024)
            output_w = stage1_w * 2
            output_h = stage1_h * 2
            if output_w != aligned_w or output_h != aligned_h:
                warnings.append(
                    f"Two-stage x2 upscale outputs {output_w}x{output_h} (from stage-1 {stage1_w}x{stage1_h})."
                )
        else:
            stage1_w, stage1_h = aligned_w, aligned_h
            output_w, output_h = aligned_w, aligned_h

    chunk_seconds = min(req.chunk_seconds, settings.max_chunk_seconds)
    if req.chunk_seconds > settings.max_chunk_seconds:
        warnings.append(
            f"chunk_seconds capped at server limit ({settings.max_chunk_seconds}s)."
        )

    if req.duration_seconds > settings.max_duration_seconds:
        raise ValueError(
            f"Requested duration {req.duration_seconds}s exceeds server max ({settings.max_duration_seconds}s)."
        )

    base_seed = req.seed if req.seed is not None else random.randint(0, 2_147_483_646)
    segments: list[SegmentPlan] = []

    if is_seedance:
        int_chunks = split_integer_duration_chunks(req.duration_seconds, min(chunk_seconds, 30))
        for idx, seg_sec in enumerate(int_chunks):
            seg_prompt = req.segment_prompts[idx] if idx < len(req.segment_prompts) else req.prompt
            segments.append(
                SegmentPlan(
                    index=idx,
                    prompt=seg_prompt,
                    target_seconds=float(seg_sec),
                    num_frames=seg_sec * req.native_fps,
                    actual_seconds=float(seg_sec),
                    seed=(base_seed + idx) % 2_147_483_647,
                    uses_previous_last_frame=idx > 0,
                    uses_uploaded_start_image=(idx == 0 and req.start_image_id is not None),
                )
            )
    else:
        chunk_targets = split_duration_chunks(req.duration_seconds, chunk_seconds)
        for idx, target_s in enumerate(chunk_targets):
            num_frames = align_ltx_num_frames(target_s, req.native_fps)
            actual_s = round(num_frames / float(req.native_fps), 3)
            if idx < len(req.segment_prompts):
                seg_prompt = req.segment_prompts[idx]
            else:
                seg_prompt = req.prompt

            segments.append(
                SegmentPlan(
                    index=idx,
                    prompt=seg_prompt,
                    target_seconds=target_s,
                    num_frames=num_frames,
                    actual_seconds=actual_s,
                    seed=(base_seed + idx) % 2_147_483_647,
                    uses_previous_last_frame=idx > 0,
                    uses_uploaded_start_image=(idx == 0 and req.start_image_id is not None),
                )
            )

    effective_fps, factor = resolve_interpolation_factor(
        req.native_fps, req.target_fps, req.interpolation
    )
    total_native_frames = sum(s.num_frames for s in segments)
    actual_duration = round(total_native_frames / float(req.native_fps), 3)
    estimated_output_frames = int(round(total_native_frames * factor))

    model_label = "Seedance 2.5" if is_seedance else "LTX-2.5"
    if req.interpolation != InterpolationEngine.NONE and req.target_fps > req.native_fps:
        warnings.append(
            f"{model_label} generates natively at ~{req.native_fps} fps. "
            f"{effective_fps} fps is synthesized via post-processing ({req.interpolation.value}, {factor:.2f}x)."
        )
        if effective_fps >= 120:
            warnings.append(
                f"{effective_fps} fps creates large files (~{estimated_output_frames} frames) and may be throttled "
                "by hardware video decoders on phones that cap playback at 60 fps."
            )
    elif req.target_fps > req.native_fps and req.interpolation == InterpolationEngine.NONE:
        warnings.append(
            f"Interpolation is set to 'none'; output stays at native {req.native_fps} fps."
        )

    if len(segments) > 1:
        if is_seedance:
            warnings.append(
                f"{req.duration_seconds}s video will be generated as {len(segments)} chained Seedance 2.5 API tasks "
                "(using return_last_frame -> first_frame) and stitched with FFmpeg. Each task is billed by your provider."
            )
        else:
            warnings.append(
                f"{req.duration_seconds}s video will be generated as {len(segments)} chained segments "
                "(each segment continues from the previous segment's final frame) and stitched with FFmpeg."
            )

    if settings.engine_mode == "demo":
        warnings.append(
            "Server is running in DEMO mode (synthetic FFmpeg test video, NOT LTX-2.5 AI generation)."
        )

    model_id = (
        "synthetic-demo-pattern"
        if settings.engine_mode == "demo"
        else settings.seedance_model_id
        if is_seedance
        else settings.model_id
    )

    return GenerationPlan(
        engine_mode=settings.engine_mode,
        model_id=model_id,
        requested_width=req.width,
        requested_height=req.height,
        aligned_width=aligned_w,
        aligned_height=aligned_h,
        stage1_width=stage1_w,
        stage1_height=stage1_h,
        output_width=output_w,
        output_height=output_h,
        requested_duration_seconds=req.duration_seconds,
        actual_native_duration_seconds=actual_duration,
        native_fps=req.native_fps,
        target_fps=effective_fps,
        interpolation=req.interpolation,
        interpolation_factor=factor,
        total_native_frames=total_native_frames,
        estimated_output_frames=estimated_output_frames,
        segments=segments,
        warnings=warnings,
    )


def build_ffmpeg_minterpolate_cmd(
    ffmpeg_bin: str,
    input_path: Path,
    output_path: Path,
    target_fps: int,
    crf: int = 19,
    preset: str = "medium",
) -> list[str]:
    """Build FFmpeg command for motion-compensated optical-flow frame interpolation."""
    vf = f"minterpolate=fps={target_fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"
    return [
        ffmpeg_bin,
        "-y",
        "-i",
        str(input_path),
        "-vf",
        vf,
        "-r",
        str(target_fps),
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-preset",
        preset,
        "-crf",
        str(crf),
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        str(output_path),
    ]


def build_ffmpeg_concat_cmd(
    ffmpeg_bin: str,
    concat_list_path: Path,
    output_path: Path,
    target_fps: int,
    has_audio: bool,
    crf: int = 18,
    preset: str = "medium",
) -> list[str]:
    """Build FFmpeg command to stitch segments cleanly with unified timestamps and codecs."""
    cmd = [
        ffmpeg_bin,
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(concat_list_path),
        "-r",
        str(target_fps),
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-preset",
        preset,
        "-crf",
        str(crf),
    ]
    if has_audio:
        cmd.extend(["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"])
    else:
        cmd.append("-an")
    cmd.extend(["-movflags", "+faststart", str(output_path)])
    return cmd


def build_ffmpeg_extract_last_frame_cmd(
    ffmpeg_bin: str,
    input_path: Path,
    output_png: Path,
) -> list[str]:
    """Extract the final frame of a segment so the next segment can continue seamlessly."""
    return [
        ffmpeg_bin,
        "-y",
        "-sseof",
        "-0.2",
        "-i",
        str(input_path),
        "-update",
        "1",
        "-q:v",
        "2",
        str(output_png),
    ]


def build_rife_cmd(
    rife_bin: str,
    input_frames_dir: Path,
    output_frames_dir: Path,
    target_frame_count: int,
    model: str = "rife-v4.6",
) -> list[str]:
    """Build rife-ncnn-vulkan CLI invocation targeting an exact output frame count."""
    return [
        rife_bin,
        "-i",
        str(input_frames_dir),
        "-o",
        str(output_frames_dir),
        "-n",
        str(target_frame_count),
        "-m",
        model,
        "-f",
        "%08d.png",
    ]
