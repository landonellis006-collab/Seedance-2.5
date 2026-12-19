"""Self-hosted Lightricks LTX-2.5 inference engine powered by Hugging Face diffusers.

Uses verified Lightricks/LTX-2.5-Diffusers APIs:
- LTX2Pipeline (text-to-video + synchronized 48 kHz audio)
- LTX2ImageToVideoPipeline (image-to-video & multi-segment last-frame continuation)
- LTX2LatentUpsamplePipeline (optional x2 spatial latent upscale stage)
"""

from __future__ import annotations

import logging
import tempfile
import threading
from pathlib import Path
from typing import Callable

from .config import Settings
from .interpolation import extract_last_frame, interpolate_segment, stitch_segments
from .models import GenerateRequest, GenerationPlan, JobStatus

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[JobStatus, float, str, int], None]


def probe_gpu_status() -> tuple[bool, str | None, float | None, bool]:
    """Return (cuda_available, gpu_name, vram_gb, diffusers_available) without loading weights."""
    cuda_available = False
    gpu_name: str | None = None
    vram_gb: float | None = None
    diffusers_available = False

    try:
        import torch  # type: ignore[import-not-found]

        cuda_available = bool(torch.cuda.is_available())
        if cuda_available:
            props = torch.cuda.get_device_properties(0)
            gpu_name = props.name
            vram_gb = round(props.total_memory / (1024**3), 1)
    except Exception:
        pass

    try:
        import diffusers  # type: ignore[import-not-found]

        diffusers_available = hasattr(diffusers, "LTX2Pipeline")
    except Exception:
        pass

    return cuda_available, gpu_name, vram_gb, diffusers_available


class Ltx25Engine:
    """Lazy-loading engine for Lightricks/LTX-2.5-Diffusers with segment chaining."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._lock = threading.Lock()
        self._t2v_pipe = None
        self._i2v_pipe = None
        self._upsample_pipe = None

    def _resolve_dtype(self, torch_mod):
        mapping = {
            "bfloat16": torch_mod.bfloat16,
            "float16": torch_mod.float16,
            "float32": torch_mod.float32,
        }
        return mapping.get(self.settings.torch_dtype.lower(), torch_mod.bfloat16)

    def _ensure_pipelines(self, needs_i2v: bool, needs_upscale: bool, needs_t2v: bool) -> None:
        try:
            import torch  # type: ignore[import-not-found]
            from diffusers import (  # type: ignore[import-not-found]
                LTX2ImageToVideoPipeline,
                LTX2LatentUpsamplePipeline,
                LTX2Pipeline,
                LTX2VideoTransformer3DModel,
            )
            from diffusers.pipelines.ltx2.latent_upsampler import (  # type: ignore[import-not-found]
                LTX2LatentUpsamplerModel,
            )
        except ImportError as exc:
            raise RuntimeError(
                "LTX-2.5 GPU dependencies are not installed. Install them with "
                "`pip install -r backend/requirements-gpu.txt` (requires CUDA 12.7+, PyTorch >= 2.7, "
                "and diffusers >= 0.40 with LTX2Pipeline). "
                "To smoke-test the API and Android app without a GPU, restart with ENGINE_MODE=demo."
            ) from exc

        if not torch.cuda.is_available() and self.settings.device.startswith("cuda"):
            raise RuntimeError(
                "CUDA GPU not detected. LTX-2.5 requires an NVIDIA GPU (32 GB+ VRAM recommended; "
                "16 GB+ with CPU offload/FP8). Set ENGINE_MODE=demo only to test client connectivity."
            )

        dtype = self._resolve_dtype(torch)
        model_id = self.settings.model_id

        with self._lock:
            transformer = None
            if self.settings.use_dev_transformer and (
                (needs_t2v and self._t2v_pipe is None) or (needs_i2v and self._i2v_pipe is None)
            ):
                logger.info("Loading full/dev transformer from %s/transformer_full", model_id)
                transformer = LTX2VideoTransformer3DModel.from_pretrained(
                    model_id,
                    subfolder="transformer_full",
                    torch_dtype=dtype,
                )

            if needs_t2v and self._t2v_pipe is None:
                logger.info("Loading LTX2Pipeline from %s", model_id)
                kwargs = {"torch_dtype": dtype}
                if transformer is not None:
                    kwargs["transformer"] = transformer
                pipe = LTX2Pipeline.from_pretrained(model_id, **kwargs)
                self._configure_memory(pipe)
                self._t2v_pipe = pipe

            if needs_i2v and self._i2v_pipe is None:
                logger.info("Loading LTX2ImageToVideoPipeline from %s", model_id)
                if self._t2v_pipe is not None:
                    pipe = LTX2ImageToVideoPipeline(**self._t2v_pipe.components)
                else:
                    kwargs = {"torch_dtype": dtype}
                    if transformer is not None:
                        kwargs["transformer"] = transformer
                    pipe = LTX2ImageToVideoPipeline.from_pretrained(model_id, **kwargs)
                    self._configure_memory(pipe)
                self._i2v_pipe = pipe

            if needs_upscale and self._upsample_pipe is None:
                logger.info("Loading LTX2LatentUpsamplePipeline from %s", model_id)
                upsampler = LTX2LatentUpsamplerModel.from_pretrained(
                    model_id,
                    subfolder="latent_upsampler",
                    torch_dtype=dtype,
                )
                ref_pipe = self._t2v_pipe or self._i2v_pipe
                up_pipe = LTX2LatentUpsamplePipeline(vae=ref_pipe.vae, latent_upsampler=upsampler)
                if self.settings.enable_cpu_offload:
                    up_pipe.enable_model_cpu_offload()
                else:
                    up_pipe.to(self.settings.device)
                self._upsample_pipe = up_pipe

    def _configure_memory(self, pipe) -> None:
        if self.settings.enable_cpu_offload:
            pipe.enable_model_cpu_offload()
        else:
            pipe.to(self.settings.device)
        if self.settings.enable_vae_tiling and hasattr(pipe, "vae"):
            pipe.vae.enable_tiling()

    def generate(
        self,
        req: GenerateRequest,
        plan: GenerationPlan,
        output_path: Path,
        start_image_path: Path | None,
        progress_cb: ProgressCallback,
        cancel_event: threading.Event,
    ) -> Path:
        total_segments = len(plan.segments)
        needs_t2v = start_image_path is None
        needs_i2v = start_image_path is not None or total_segments > 1

        progress_cb(
            JobStatus.LOADING_MODEL,
            0.03,
            f"Loading {self.settings.model_id} (first run may download weights)...",
            0,
        )
        self._ensure_pipelines(
            needs_i2v=needs_i2v,
            needs_upscale=req.two_stage_upscale,
            needs_t2v=needs_t2v,
        )

        import torch  # type: ignore[import-not-found]
        from diffusers.pipelines.ltx2.utils import (  # type: ignore[import-not-found]
            DEFAULT_NEGATIVE_PROMPT,
            DISTILLED_SIGMA_VALUES,
            STAGE_2_DISTILLED_SIGMA_VALUES,
        )
        from diffusers.utils import encode_video, load_image  # type: ignore[import-not-found]

        negative_prompt = req.negative_prompt or DEFAULT_NEGATIVE_PROMPT
        processed_segments: list[Path] = []

        with tempfile.TemporaryDirectory(prefix="openframe_ltx_") as work_raw:
            work = Path(work_raw)
            prev_last_frame: Path | None = None

            for seg in plan.segments:
                if cancel_event.is_set():
                    raise InterruptedError("Generation cancelled by user.")

                seg_base = 0.08 + (seg.index / total_segments) * 0.78
                seg_span = 0.78 / total_segments

                progress_cb(
                    JobStatus.GENERATING,
                    round(seg_base, 3),
                    f"Generating segment {seg.index + 1}/{total_segments} ({seg.num_frames} frames @ {plan.native_fps} fps)...",
                    seg.index + 1,
                )

                frame_image = None
                if seg.index == 0 and start_image_path is not None:
                    frame_image = load_image(str(start_image_path))
                elif seg.index > 0 and prev_last_frame is not None:
                    frame_image = load_image(str(prev_last_frame))
                if frame_image is not None and frame_image.size != (plan.stage1_width, plan.stage1_height):
                    frame_image = frame_image.resize((plan.stage1_width, plan.stage1_height))

                pipe = self._i2v_pipe if frame_image is not None else self._t2v_pipe
                generator = torch.Generator(self.settings.device).manual_seed(seg.seed)

                common_kwargs: dict = {
                    "prompt": seg.prompt,
                    "negative_prompt": negative_prompt,
                    "frame_rate": float(plan.native_fps),
                    "generator": generator,
                    "return_dict": False,
                }
                if frame_image is not None:
                    common_kwargs["image"] = frame_image

                if self.settings.use_dev_transformer:
                    common_kwargs["num_inference_steps"] = req.num_inference_steps
                    common_kwargs["guidance_scale"] = req.guidance_scale
                    common_kwargs["stg_scale"] = 1.0
                    common_kwargs["modality_scale"] = 3.0
                    common_kwargs["guidance_rescale"] = 0.7
                    common_kwargs["audio_guidance_scale"] = 7.0
                    common_kwargs["audio_stg_scale"] = 1.0
                    common_kwargs["audio_modality_scale"] = 3.0
                    common_kwargs["audio_guidance_rescale"] = 0.7
                    common_kwargs["spatio_temporal_guidance_blocks"] = [28]
                    common_kwargs["use_cross_timestep"] = True
                else:
                    # Distilled LTX-2.5 uses fixed sigma schedules and unguided CFG=1.0.
                    common_kwargs["guidance_scale"] = 1.0
                    common_kwargs["audio_guidance_scale"] = 1.0
                    common_kwargs["stg_scale"] = 0.0
                    common_kwargs["audio_stg_scale"] = 0.0
                    common_kwargs["modality_scale"] = 1.0
                    common_kwargs["audio_modality_scale"] = 1.0

                if req.two_stage_upscale and not self.settings.use_dev_transformer:
                    stage1_latents, audio_latents = pipe(
                        height=plan.stage1_height,
                        width=plan.stage1_width,
                        num_frames=seg.num_frames,
                        sigmas=DISTILLED_SIGMA_VALUES,
                        output_type="latent",
                        **common_kwargs,
                    )
                    upsampled_latents = self._upsample_pipe(
                        latents=stage1_latents,
                        output_type="latent",
                        return_dict=False,
                    )[0]
                    video, audio = pipe(
                        num_frames=seg.num_frames,
                        sigmas=STAGE_2_DISTILLED_SIGMA_VALUES,
                        latents=upsampled_latents,
                        audio_latents=audio_latents,
                        noise_scale=STAGE_2_DISTILLED_SIGMA_VALUES[0],
                        output_type="np",
                        **common_kwargs,
                    )
                else:
                    call_kwargs = dict(common_kwargs)
                    if not self.settings.use_dev_transformer:
                        call_kwargs["sigmas"] = DISTILLED_SIGMA_VALUES
                    video, audio = pipe(
                        height=plan.stage1_height,
                        width=plan.stage1_width,
                        num_frames=seg.num_frames,
                        output_type="np",
                        **call_kwargs,
                    )

                raw_seg_path = work / f"seg_{seg.index:03d}_raw.mp4"
                encode_kwargs: dict = {
                    "fps": int(plan.native_fps),
                    "output_path": str(raw_seg_path),
                }
                if req.generate_audio and audio is not None:
                    sample_rate = int(pipe.vocoder.config.output_sampling_rate)
                    encode_kwargs["audio"] = audio[0].float().cpu()
                    encode_kwargs["audio_sample_rate"] = sample_rate
                encode_video(video[0], **encode_kwargs)

                if seg.index < total_segments - 1:
                    next_frame_path = work / f"seg_{seg.index:03d}_last.png"
                    prev_last_frame = extract_last_frame(
                        self.settings, raw_seg_path, next_frame_path, cancel_event=cancel_event
                    )

                if plan.target_fps > plan.native_fps:
                    progress_cb(
                        JobStatus.INTERPOLATING,
                        round(seg_base + seg_span * 0.65, 3),
                        f"Interpolating segment {seg.index + 1}/{total_segments} to {plan.target_fps} fps ({plan.interpolation.value})...",
                        seg.index + 1,
                    )
                    interp_seg_path = work / f"seg_{seg.index:03d}_interp.mp4"
                    interpolate_segment(
                        settings=self.settings,
                        input_path=raw_seg_path,
                        output_path=interp_seg_path,
                        native_fps=plan.native_fps,
                        target_fps=plan.target_fps,
                        engine=plan.interpolation,
                        cancel_event=cancel_event,
                    )
                    processed_segments.append(interp_seg_path)
                else:
                    processed_segments.append(raw_seg_path)

            progress_cb(
                JobStatus.STITCHING,
                0.9,
                f"Stitching {len(processed_segments)} segment(s) into final {plan.target_fps} fps MP4...",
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
