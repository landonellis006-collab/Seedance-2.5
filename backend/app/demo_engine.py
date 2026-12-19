"""Opt-in synthetic test-pattern engine (DEFAULT_PROVIDER=demo) for smoke testing.

Clearly labelled as synthetic demo output everywhere in the API and UI. Never pretends
to call Seedance 2.6, HappyWan Prime, Kling 4.5, or PixVerse V7.
"""

from __future__ import annotations

import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Callable

from .config import Settings
from .interpolation import binary_available, extract_last_frame, interpolate_segment, stitch_segments
from .models import GenerateRequest, GenerationPlan, JobStatus

ProgressCallback = Callable[[JobStatus, float, str, int], None]


class DemoEngine:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def generate(
        self,
        req: GenerateRequest,
        plan: GenerationPlan,
        output_path: Path,
        start_image_path: Path | None,
        progress_cb: ProgressCallback,
        cancel_event: threading.Event,
    ) -> Path:
        if not binary_available(self.settings.ffmpeg_bin):
            raise RuntimeError(
                "DEMO mode requires FFmpeg to render synthetic test-pattern videos, "
                f"but '{self.settings.ffmpeg_bin}' was not found."
            )

        total_segments = len(plan.segments)
        processed_segments: list[Path] = []

        with tempfile.TemporaryDirectory(prefix="openframe_demo_") as work_raw:
            work = Path(work_raw)
            for seg in plan.segments:
                if cancel_event.is_set():
                    raise InterruptedError("Generation cancelled by user.")

                seg_base = 0.05 + (seg.index / total_segments) * 0.8
                seg_span = 0.8 / total_segments

                progress_cb(
                    JobStatus.GENERATING,
                    round(seg_base, 3),
                    f"[DEMO] Rendering synthetic segment {seg.index + 1}/{total_segments}...",
                    seg.index + 1,
                )

                raw_seg = work / f"demo_seg_{seg.index:03d}.mp4"
                cmd = [
                    self.settings.ffmpeg_bin,
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    f"testsrc2=size={plan.output_width}x{plan.output_height}:rate={plan.native_fps}",
                ]
                if req.generate_audio:
                    freq = 330 + (seg.index * 55) % 330
                    cmd.extend(["-f", "lavfi", "-i", f"sine=frequency={freq}:sample_rate=48000"])
                cmd.extend(["-t", f"{seg.actual_seconds:.3f}"])
                if req.generate_audio:
                    cmd.extend(["-c:a", "aac", "-b:a", "128k", "-ac", "2"])
                else:
                    cmd.append("-an")
                cmd.extend(
                    [
                        "-c:v",
                        "libx264",
                        "-pix_fmt",
                        "yuv420p",
                        "-preset",
                        "ultrafast",
                        "-crf",
                        "24",
                        str(raw_seg),
                    ]
                )
                res = subprocess.run(cmd, capture_output=True, text=True, check=False)
                if res.returncode != 0:
                    raise RuntimeError(f"Demo FFmpeg render failed: {res.stderr[-800:]}")

                if seg.index < total_segments - 1:
                    extract_last_frame(
                        self.settings,
                        raw_seg,
                        work / f"demo_last_{seg.index:03d}.png",
                        cancel_event=cancel_event,
                    )

                if plan.target_fps > plan.native_fps:
                    progress_cb(
                        JobStatus.INTERPOLATING,
                        round(seg_base + seg_span * 0.6, 3),
                        f"[DEMO] Interpolating segment {seg.index + 1}/{total_segments} to {plan.target_fps} fps...",
                        seg.index + 1,
                    )
                    interp_seg = work / f"demo_interp_{seg.index:03d}.mp4"
                    interpolate_segment(
                        settings=self.settings,
                        input_path=raw_seg,
                        output_path=interp_seg,
                        native_fps=plan.native_fps,
                        target_fps=plan.target_fps,
                        engine=plan.interpolation,
                        cancel_event=cancel_event,
                    )
                    processed_segments.append(interp_seg)
                else:
                    processed_segments.append(raw_seg)

            progress_cb(
                JobStatus.STITCHING,
                0.92,
                f"[DEMO] Stitching {len(processed_segments)} synthetic segment(s)...",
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
