"""Shared HTTP helpers for async cloud video provider engines."""

from __future__ import annotations

import base64
import mimetypes
import threading
import time
from pathlib import Path

import httpx


def file_to_data_url(path: Path) -> str:
    mime, _ = mimetypes.guess_type(path.name)
    if not mime or not mime.startswith("image/"):
        mime = "image/png"
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def extract_error_message(response: httpx.Response) -> str:
    try:
        data = response.json()
        if isinstance(data, dict):
            err = data.get("error")
            if isinstance(err, dict):
                msg = err.get("message") or err.get("code") or str(err)
                return f"HTTP {response.status_code}: {msg}"
            for key in ("message", "ErrMsg", "err_msg", "detail", "code"):
                if isinstance(data.get(key), str) and data[key].strip():
                    return f"HTTP {response.status_code}: {data[key]}"
    except Exception:
        pass
    return f"HTTP {response.status_code}: {response.text[:300]}"


def sleep_interruptible(seconds: float, cancel_event: threading.Event) -> None:
    deadline = time.monotonic() + max(0.0, seconds)
    while time.monotonic() < deadline:
        if cancel_event.is_set():
            raise InterruptedError("Generation cancelled by user.")
        time.sleep(min(0.25, max(0.0, deadline - time.monotonic())))


def download_video_file(
    client: httpx.Client,
    video_url: str,
    dest: Path,
    cancel_event: threading.Event,
    label: str = "provider",
) -> None:
    with client.stream("GET", video_url, timeout=180.0, follow_redirects=True) as resp:
        if resp.status_code >= 400:
            raise RuntimeError(f"Failed to download {label} video (HTTP {resp.status_code}).")
        with dest.open("wb") as out:
            for chunk in resp.iter_bytes(chunk_size=1024 * 256):
                if cancel_event.is_set():
                    raise InterruptedError("Generation cancelled during video download.")
                if chunk:
                    out.write(chunk)
    if not dest.exists() or dest.stat().st_size == 0:
        raise RuntimeError(f"Downloaded {label} video file was empty.")
