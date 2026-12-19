"""FFmpeg stitching, frame extraction, and FFmpeg/RIFE frame interpolation utilities."""

from __future__ import annotations

import logging
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

from .config import Settings
from .models import InterpolationEngine
from .planner import (
    build_ffmpeg_concat_cmd,
    build_ffmpeg_extract_last_frame_cmd,
    build_ffmpeg_minterpolate_cmd,
    build_rife_cmd,
)

logger = logging.getLogger(__name__)


class MediaProcessingError(RuntimeError):
    """Raised when FFmpeg, FFprobe, or RIFE fails."""


def binary_available(binary: str) -> bool:
    return shutil.which(binary) is not None or (Path(binary).is_file() and Path(binary).exists())


def _run_command(cmd: list[str], cancel_event: threading.Event | None = None, step_name: str = "command") -> subprocess.CompletedProcess[str]:
    if cancel_event and cancel_event.is_set():
        raise InterruptedError(f"Cancelled before {step_name}.")

    logger.info("Running %s: %s", step_name, " ".join(cmd))
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    while True:
        if cancel_event and cancel_event.is_set():
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
            raise InterruptedError(f"Cancelled during {step_name}.")
        try:
            stdout, stderr = proc.communicate(timeout=0.5)
            break
        except subprocess.TimeoutExpired:
            continue

    if proc.returncode != 0:
        tail = (stderr or stdout or "").strip()[-1500:]
        raise MediaProcessingError(f"{step_name} failed (exit {proc.returncode}): {tail}")
    return subprocess.CompletedProcess(cmd, proc.returncode, stdout, stderr)


def probe_has_audio(settings: Settings, video_path: Path) -> bool:
    if not binary_available(settings.ffprobe_bin):
        return False
    cmd = [
        settings.ffprobe_bin,
        "-v",
        "error",
        "-select_streams",
        "a:0",
        "-show_entries",
        "stream=codec_type",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(video_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    return res.returncode == 0 and "audio" in res.stdout.lower()


def probe_frame_count(settings: Settings, video_path: Path) -> int:
    if not binary_available(settings.ffprobe_bin):
        return 0
    cmd = [
        settings.ffprobe_bin,
        "-v",
        "error",
        "-count_frames",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=nb_read_frames",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(video_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        return 0
    raw = res.stdout.strip().splitlines()[0].strip() if res.stdout.strip() else ""
    return int(raw) if raw.isdigit() else 0


def probe_duration_seconds(settings: Settings, video_path: Path) -> float:
    if not binary_available(settings.ffprobe_bin):
        return 0.0
    cmd = [
        settings.ffprobe_bin,
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(video_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        return 0.0
    try:
        return float(res.stdout.strip())
    except ValueError:
        return 0.0


def extract_last_frame(
    settings: Settings,
    video_path: Path,
    output_png: Path,
    cancel_event: threading.Event | None = None,
) -> Path:
    if not binary_available(settings.ffmpeg_bin):
        raise MediaProcessingError(f"FFmpeg binary not found: {settings.ffmpeg_bin}")
    cmd = build_ffmpeg_extract_last_frame_cmd(settings.ffmpeg_bin, video_path, output_png)
    _run_command(cmd, cancel_event=cancel_event, step_name="extract_last_frame")
    if not output_png.exists() or output_png.stat().st_size == 0:
        raise MediaProcessingError(f"Failed to extract final frame from {video_path}")
    return output_png


def stitch_segments(
    settings: Settings,
    segment_paths: list[Path],
    output_path: Path,
    target_fps: int,
    has_audio: bool,
    cancel_event: threading.Event | None = None,
) -> Path:
    if not segment_paths:
        raise MediaProcessingError("No video segments to stitch.")
    if not binary_available(settings.ffmpeg_bin):
        raise MediaProcessingError(f"FFmpeg binary not found: {settings.ffmpeg_bin}")

    if len(segment_paths) == 1:
        if segment_paths[0].resolve() != output_path.resolve():
            shutil.copy2(segment_paths[0], output_path)
        return output_path

    with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False, encoding="utf-8") as tmp:
        concat_list = Path(tmp.name)
        for seg in segment_paths:
            escaped = str(seg.resolve()).replace("'", "'\\''")
            tmp.write(f"file '{escaped}'\n")

    try:
        cmd = build_ffmpeg_concat_cmd(
            settings.ffmpeg_bin,
            concat_list,
            output_path,
            target_fps=target_fps,
            has_audio=has_audio,
        )
        _run_command(cmd, cancel_event=cancel_event, step_name="stitch_segments")
    finally:
        concat_list.unlink(missing_ok=True)
    return output_path


def interpolate_segment(
    settings: Settings,
    input_path: Path,
    output_path: Path,
    native_fps: int,
    target_fps: int,
    engine: InterpolationEngine,
    cancel_event: threading.Event | None = None,
) -> Path:
    """Interpolate a single clip to target_fps using FFmpeg minterpolate or rife-ncnn-vulkan."""
    if engine == InterpolationEngine.NONE or target_fps <= native_fps:
        if input_path != output_path:
            shutil.copy2(input_path, output_path)
        return output_path

    if not binary_available(settings.ffmpeg_bin):
        raise MediaProcessingError(f"FFmpeg binary not found: {settings.ffmpeg_bin}")

    has_audio = probe_has_audio(settings, input_path)

    if engine == InterpolationEngine.FFMPEG:
        cmd = build_ffmpeg_minterpolate_cmd(
            settings.ffmpeg_bin,
            input_path,
            output_path,
            target_fps=target_fps,
        )
        if not has_audio:
            # Remove audio flags when the source has no audio stream.
            cleaned: list[str] = []
            skip_next = False
            for token in cmd:
                if skip_next:
                    skip_next = False
                    continue
                if token in {"-c:a", "-b:a"}:
                    skip_next = True
                    continue
                cleaned.append(token)
            cmd = cleaned[:-1] + ["-an", cleaned[-1]]
        _run_command(cmd, cancel_event=cancel_event, step_name=f"ffmpeg_minterpolate_{target_fps}fps")
        return output_path

    if engine == InterpolationEngine.RIFE:
        if not binary_available(settings.rife_bin):
            raise MediaProcessingError(
                f"rife-ncnn-vulkan binary not found ('{settings.rife_bin}'). "
                "Install it from https://github.com/nihui/rife-ncnn-vulkan/releases "
                "or select interpolation='ffmpeg'."
            )
        return _interpolate_with_rife(
            settings=settings,
            input_path=input_path,
            output_path=output_path,
            native_fps=native_fps,
            target_fps=target_fps,
            has_audio=has_audio,
            cancel_event=cancel_event,
        )

    raise MediaProcessingError(f"Unsupported interpolation engine: {engine}")


def _interpolate_with_rife(
    settings: Settings,
    input_path: Path,
    output_path: Path,
    native_fps: int,
    target_fps: int,
    has_audio: bool,
    cancel_event: threading.Event | None = None,
) -> Path:
    with tempfile.TemporaryDirectory(prefix="openframe_rife_") as work_raw:
        work = Path(work_raw)
        in_frames = work / "in"
        out_frames = work / "out"
        in_frames.mkdir()
        out_frames.mkdir()

        # Extract native frames to PNG sequence.
        _run_command(
            [
                settings.ffmpeg_bin,
                "-y",
                "-i",
                str(input_path),
                str(in_frames / "%08d.png"),
            ],
            cancel_event=cancel_event,
            step_name="rife_decode_frames",
        )
        source_frames = len(list(in_frames.glob("*.png")))
        if source_frames < 2:
            raise MediaProcessingError(
                f"RIFE requires at least 2 input frames; found {source_frames} in {input_path}."
            )

        multiplier = target_fps / float(native_fps)
        target_frame_count = max(source_frames + 1, int(round(source_frames * multiplier)))

        audio_path = work / "audio.m4a"
        if has_audio:
            _run_command(
                [
                    settings.ffmpeg_bin,
                    "-y",
                    "-i",
                    str(input_path),
                    "-vn",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "192k",
                    str(audio_path),
                ],
                cancel_event=cancel_event,
                step_name="rife_extract_audio",
            )

        rife_cmd = build_rife_cmd(
            rife_bin=settings.rife_bin,
            input_frames_dir=in_frames,
            output_frames_dir=out_frames,
            target_frame_count=target_frame_count,
            model=settings.rife_model,
        )
        _run_command(rife_cmd, cancel_event=cancel_event, step_name=f"rife_{target_fps}fps")

        encode_cmd = [
            settings.ffmpeg_bin,
            "-y",
            "-framerate",
            str(target_fps),
            "-i",
            str(out_frames / "%08d.png"),
        ]
        if has_audio and audio_path.exists():
            encode_cmd.extend(["-i", str(audio_path), "-c:a", "copy", "-shortest"])
        else:
            encode_cmd.append("-an")
        encode_cmd.extend(
            [
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-preset",
                "medium",
                "-crf",
                "18",
                "-movflags",
                "+faststart",
                str(output_path),
            ]
        )
        _run_command(encode_cmd, cancel_event=cancel_event, step_name=f"rife_encode_{target_fps}fps")

    return output_path
