"""Pure planning logic for multi-provider 4-120s chaining and FFmpeg/RIFE frame interpolation."""

from __future__ import annotations

import math
import random
from pathlib import Path

from .config import ProviderId, Settings
from .models import (
    GenerateRequest,
    GenerationPlan,
    InterpolationEngine,
    SegmentPlan,
)


def split_integer_duration_chunks(total_seconds: int, max_chunk_seconds: int) -> list[int]:
    """Split total_seconds into balanced integer segments summing exactly to total_seconds."""
    cap = max(2, max_chunk_seconds)
    if total_seconds <= cap:
        return [total_seconds]
    count = math.ceil(total_seconds / cap)
    base, rem = divmod(total_seconds, count)
    return [base + (1 if i < rem else 0) for i in range(count)]


def map_aspect_ratio(width: int, height: int) -> str:
    """Map pixel dimensions to the nearest standard video aspect ratio."""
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


def map_resolution_tier(provider: ProviderId, width: int, height: int) -> tuple[str, list[str]]:
    """Map pixel dimensions to a provider-supported resolution tier plus any adjustment warning."""
    short_edge = min(width, height)
    warnings: list[str] = []

    if provider == "seedance26":
        # Seedance 2.6 Flagship supports 720p (8-bit), 1080p (10-bit), and native 4k (10-bit); 480p is discontinued.
        if short_edge >= 1800:
            return "4k", warnings
        if short_edge >= 900:
            return "1080p", warnings
        if short_edge <= 576:
            warnings.append("Seedance 2.6 dropped 480p output; 480p request mapped to 720p.")
        return "720p", warnings

    if provider == "pixverse_v7":
        if short_edge >= 1200:
            return "2k", warnings
        if short_edge >= 900:
            return "1080p", warnings
        if short_edge >= 620:
            return "720p", warnings
        return "480p", warnings

    if provider == "kling_4_5":
        # Kling 4.5 Preview supports 480p and 1080p only.
        if short_edge <= 576:
            return "480p", warnings
        if short_edge < 900:
            warnings.append("Kling 4.5 Preview supports 480p and 1080p only; 720p request mapped to 1080p.")
        return "1080p", warnings

    # HappyWan Prime and Demo support 480p / 720p / 1080p.
    if short_edge <= 576:
        return "480p", warnings
    if short_edge <= 850:
        return "720p", warnings
    return "1080p", warnings


def resolve_interpolation_factor(native_fps: int, target_fps: int, engine: InterpolationEngine) -> tuple[int, float]:
    """Resolve effective output FPS and frame multiplier."""
    if engine == InterpolationEngine.NONE or target_fps <= native_fps:
        return native_fps, 1.0
    return target_fps, round(target_fps / float(native_fps), 4)


def build_generation_plan(req: GenerateRequest, settings: Settings) -> GenerationPlan:
    """Compute balanced segment schedule, tier/ratio mapping, and honest warnings for any provider."""
    provider: ProviderId = req.provider or settings.default_provider
    if provider == "demo" and not settings.enable_demo_provider:
        raise ValueError("Demo provider is disabled on this server. Pick one of: seedance26, happywan_prime, kling_4_5, pixverse_v7.")

    cfg = settings.get_provider(provider)
    env_name, secret_val = settings.resolve_provider_api_key(provider, req.api_key_env_override)
    key_configured = secret_val is not None

    if req.duration_seconds > settings.max_duration_seconds:
        raise ValueError(
            f"Requested duration {req.duration_seconds}s exceeds server max ({settings.max_duration_seconds}s)."
        )

    tier, warnings = map_resolution_tier(provider, req.width, req.height)
    ratio = map_aspect_ratio(req.width, req.height)

    max_chunk = cfg.max_chunk_seconds
    chunk_seconds = min(req.chunk_seconds, max_chunk)
    if req.chunk_seconds > max_chunk:
        warnings.append(
            f"{cfg.display_name} supports up to {max_chunk}s per single request; chunk_seconds capped at {max_chunk}s."
        )

    int_chunks = split_integer_duration_chunks(req.duration_seconds, chunk_seconds)
    base_seed = req.seed if req.seed is not None else random.randint(0, 2_147_483_646)

    segments: list[SegmentPlan] = []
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
                uses_previous_last_frame=(idx > 0 and cfg.supports_last_frame_chain),
                uses_uploaded_start_image=(idx == 0 and req.start_image_id is not None),
            )
        )

    effective_fps, factor = resolve_interpolation_factor(
        req.native_fps, req.target_fps, req.interpolation
    )
    total_native_frames = sum(s.num_frames for s in segments)
    actual_duration = float(sum(int_chunks))
    estimated_output_frames = int(round(total_native_frames * factor))

    if provider != "demo" and not key_configured:
        warnings.append(
            f"Server env var '{env_name}' is not set yet. Export {env_name} on the backend before running {cfg.display_name}."
        )

    if req.interpolation != InterpolationEngine.NONE and req.target_fps > req.native_fps:
        warnings.append(
            f"{cfg.display_name} outputs ~{req.native_fps} fps natively. "
            f"{effective_fps} fps is synthesized via post-processing ({req.interpolation.value}, {factor:.2f}x)."
        )
        if effective_fps >= 120:
            warnings.append(
                f"{effective_fps} fps creates large files (~{estimated_output_frames} frames) and may be throttled "
                "by phone decoders that cap playback at 60 fps."
            )
    elif req.target_fps > req.native_fps and req.interpolation == InterpolationEngine.NONE:
        warnings.append(
            f"Interpolation is 'none'; output stays at native {req.native_fps} fps."
        )

    if len(segments) > 1:
        if provider == "demo":
            warnings.append(
                f"{req.duration_seconds}s demo renders as {len(segments)} synthetic segments stitched with FFmpeg."
            )
        else:
            warnings.append(
                f"{req.duration_seconds}s video chains {len(segments)} {cfg.display_name} tasks "
                "(last frame → first frame) and stitches with FFmpeg. Each task is billed by your provider."
            )

    if provider == "demo":
        warnings.append("DEMO mode renders synthetic FFmpeg test patterns — NOT AI video.")

    return GenerationPlan(
        provider=provider,
        provider_display_name=cfg.display_name,
        model_id=cfg.model_id,
        api_key_env=env_name,
        api_key_configured=key_configured,
        resolution_tier=tier,
        aspect_ratio=ratio,
        output_width=req.width,
        output_height=req.height,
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
