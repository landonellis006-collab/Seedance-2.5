"""Routes each generation job to its chosen AI video provider engine."""

from __future__ import annotations

import threading
from pathlib import Path

from .config import ProviderId, Settings
from .demo_engine import DemoEngine
from .happywan_engine import HappyWanPrimeEngine
from .kling_engine import Kling45Engine
from .models import GenerateRequest, GenerationPlan
from .pixverse_engine import PixVerseV7Engine
from .seedance_engine import Seedance25Engine


class MultiProviderRouter:
    """Dispatches generate() calls cleanly to Seedance 2.5, HappyWan Prime, Kling 4.5, PixVerse V7, or Demo."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.engines: dict[ProviderId, object] = {
            "seedance25": Seedance25Engine(settings),
            "happywan_prime": HappyWanPrimeEngine(settings),
            "kling_4_5": Kling45Engine(settings),
            "pixverse_v7": PixVerseV7Engine(settings),
            "demo": DemoEngine(settings),
        }

    def generate(
        self,
        req: GenerateRequest,
        plan: GenerationPlan,
        output_path: Path,
        start_image_path: Path | None,
        progress_cb,
        cancel_event: threading.Event,
    ) -> Path:
        engine = self.engines.get(plan.provider)
        if engine is None:
            raise RuntimeError(f"No engine registered for provider '{plan.provider}'.")
        return engine.generate(  # type: ignore[attr-defined]
            req=req,
            plan=plan,
            output_path=output_path,
            start_image_path=start_image_path,
            progress_cb=progress_cb,
            cancel_event=cancel_event,
        )
