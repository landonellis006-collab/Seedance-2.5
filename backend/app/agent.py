"""AI Director Chatbot Agent for planning long-form 4-120s videos across all 4 models:
Seedance 2.6, HappyWan Prime, Kling 4.5, and PixVerse V7.

Uses any OpenAI-compatible /chat/completions endpoint when the env var named by
CHATBOT_API_KEY_ENV (default: OPENAI_API_KEY) is set on the server. When no LLM key
is configured, falls back transparently to a deterministic local storyboard planner
(clearly reported with mode='local_planner').
"""

from __future__ import annotations

import json
import logging
import re

import httpx

from .config import ProviderId, Settings
from .models import (
    AgentChatRequest,
    AgentChatResponse,
    AgentStoryboardPlan,
    InterpolationEngine,
)
from .planner import split_integer_duration_chunks

logger = logging.getLogger(__name__)

_PROVIDER_KEYWORDS: tuple[tuple[ProviderId, tuple[str, ...]], ...] = (
    ("seedance26", ("seedance", "dreamina", "modelark", "ark")),
    ("happywan_prime", ("happywan", "happy wan", "wan 4", "wan4", "dashscope")),
    ("kling_4_5", ("kling", "kuaishou")),
    ("pixverse_v7", ("pixverse", "pix verse", "v7")),
)

_RESOLUTION_MAP: dict[str, dict[str, tuple[int, int]]] = {
    "16:9": {"480p": (854, 480), "720p": (1280, 720), "1080p": (1920, 1080), "2k": (2560, 1440), "4k": (3840, 2160)},
    "9:16": {"480p": (480, 854), "720p": (720, 1280), "1080p": (1080, 1920), "2k": (1440, 2560), "4k": (2160, 3840)},
    "1:1": {"480p": (480, 480), "720p": (720, 720), "1080p": (1080, 1080), "2k": (1440, 1440), "4k": (2160, 2160)},
    "21:9": {"480p": (1120, 480), "720p": (1680, 720), "1080p": (2520, 1080), "2k": (2560, 1080), "4k": (3840, 1646)},
    "4:3": {"480p": (640, 480), "720p": (960, 720), "1080p": (1440, 1080), "2k": (1920, 1440), "4k": (2880, 2160)},
    "3:4": {"480p": (480, 640), "720p": (720, 960), "1080p": (1080, 1440), "2k": (1440, 1920), "4k": (2160, 2880)},
}


def _detect_provider(text: str, req: AgentChatRequest, settings: Settings) -> ProviderId:
    if req.preferred_provider:
        return req.preferred_provider
    lower = text.lower()
    for pid, keywords in _PROVIDER_KEYWORDS:
        if any(k in lower for k in keywords):
            return pid
    return settings.default_provider


def _detect_duration(text: str, default: int) -> int:
    lower = text.lower()
    min_sec = re.search(r"(\d+)\s*(?:m|min|mins|minute|minutes)\s*(?:and\s*)?(\d+)?\s*(?:s|sec|secs|second|seconds)?", lower)
    if min_sec:
        mins = int(min_sec.group(1))
        secs = int(min_sec.group(2) or 0)
        return max(4, min(120, mins * 60 + secs))
    sec_match = re.search(r"(\d+)\s*(?:s|sec|secs|second|seconds)\b", lower)
    if sec_match:
        return max(4, min(120, int(sec_match.group(1))))
    if "two minute" in lower or "2-minute" in lower:
        return 120
    if "one minute" in lower or "1-minute" in lower:
        return 60
    return max(4, min(120, default))


def _detect_fps(text: str, default: int) -> int:
    match = re.search(r"\b(24|25|48|50|60|120|144)\s*(?:fps|hz)\b", text.lower())
    if match:
        return int(match.group(1))
    return default


def _detect_aspect_ratio(text: str) -> str:
    lower = text.lower()
    for ratio in ("21:9", "16:9", "9:16", "4:3", "3:4", "1:1"):
        if ratio in lower:
            return ratio
    if any(w in lower for w in ("vertical", "portrait", "tiktok", "reel", "shorts")):
        return "9:16"
    if any(w in lower for w in ("square", "instagram")):
        return "1:1"
    if any(w in lower for w in ("ultrawide", "anamorphic", "cinemascope")):
        return "21:9"
    return "16:9"


def _detect_resolution(text: str, provider: ProviderId) -> str:
    lower = text.lower()
    if "4k" in lower or "2160" in lower or "uhd" in lower:
        if provider == "seedance26":
            return "4k"
        return "2k" if provider == "pixverse_v7" else "1080p"
    if "2k" in lower or "1440" in lower:
        return "2k" if provider == "pixverse_v7" else "1080p"
    if "1080" in lower or "fhd" in lower or "full hd" in lower:
        return "1080p"
    if "480" in lower or "draft" in lower:
        # Seedance 2.6 discontinued 480p output.
        return "720p" if provider == "seedance26" else "480p"
    if provider == "kling_4_5":
        # Kling 4.5 Preview supports 480p and 1080p only.
        return "1080p"
    return "720p"


def _extract_core_subject(text: str) -> str:
    cleaned = re.sub(
        r"\b(generate|create|make|write|plan|build|storyboard|me|a|an|for|using|with|on|in|at|video|film|clip|short|long-form|long form)\b",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"\b(seedance\s*2\.?[56]|happy\s*wan(?:\s*prime)?|kling\s*4\.?5(?:\s*preview)?|pixverse\s*v?7|480p|720p|1080p|2k|1440p|4k|2160p|uhd|\d+\s*(?:s|sec|secs|second|seconds|m|min|mins|minute|minutes|fps|hz))\b",
        " ",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,.-:")
    return cleaned if len(cleaned) >= 6 else text.strip()


def _beat_template(idx: int, total: int, seg_sec: int, subject: str, provider: ProviderId) -> str:
    if total == 1:
        beat = f"Complete single-take sequence establishing the world, building dramatic momentum, and resolving cleanly: {subject}."
    elif idx == 0:
        beat = f"Opening establishing shot (Scene 1/{total}): introduce the setting, atmosphere, and main subject with slow cinematic camera movement. Subject: {subject}."
    elif idx == total - 1:
        beat = f"Finale & resolution (Scene {total}/{total}): continuing smoothly from the previous frame, deliver the emotional or visual climax and hold on a strong closing composition with natural sound decay. Subject: {subject}."
    elif idx == 1:
        beat = f"Development & rising action (Scene 2/{total}): continuing directly from the previous final frame, tighten framing, increase camera energy, and introduce the key narrative turn. Subject: {subject}."
    else:
        beat = f"Escalation & transition (Scene {idx + 1}/{total}): seamless continuation matching lighting, character wardrobe, and color palette from the previous shot while revealing a new angle and deeper action. Subject: {subject}."

    if provider == "pixverse_v7":
        # PixVerse V7 supports 0.1s timestamp instruction tags.
        mid = round(seg_sec * 0.45, 1)
        end_cue = round(max(1.0, seg_sec - 1.5), 1)
        return (
            f"[0.0s] {beat} "
            f"[{mid}s] Smooth camera push or whip-pan transition highlighting key motion and ambient audio. "
            f"[{end_cue}s] Hold steady framing for clean continuity into the next shot."
        )
    return beat


def _build_local_plan(req: AgentChatRequest, settings: Settings) -> AgentChatResponse:
    last_user = next((m.content for m in reversed(req.messages) if m.role == "user"), req.messages[-1].content)
    provider = _detect_provider(last_user, req, settings)
    p_cfg = settings.get_provider(provider)
    duration = _detect_duration(last_user, req.default_duration_seconds)
    fps = _detect_fps(last_user, req.default_target_fps)
    ratio = _detect_aspect_ratio(last_user)
    res_label = _detect_resolution(last_user, provider)
    width, height = _RESOLUTION_MAP.get(ratio, _RESOLUTION_MAP["16:9"]).get(res_label, (1280, 720))

    max_chunk = p_cfg.max_chunk_seconds
    chunks = split_integer_duration_chunks(duration, max_chunk)
    subject = _extract_core_subject(last_user)
    segment_prompts = [
        _beat_template(idx, len(chunks), seg_sec, subject, provider)
        for idx, seg_sec in enumerate(chunks)
    ]
    title = subject[:60].strip().title() or f"{p_cfg.display_name} Video"
    env_name, secret_val = settings.resolve_provider_api_key(provider)

    plan = AgentStoryboardPlan(
        title=title,
        provider=provider,
        provider_display_name=p_cfg.display_name,
        api_key_env=env_name,
        api_key_configured=(secret_val is not None),
        duration_seconds=duration,
        chunk_seconds=max_chunk,
        width=width,
        height=height,
        resolution_label=res_label,
        aspect_ratio=ratio,
        native_fps=24,
        target_fps=fps,
        interpolation=req.default_interpolation,
        generate_audio=True,
        global_prompt=f"{subject}. Cohesive cinematic lighting, consistent character design, natural synchronized audio.",
        segment_prompts=segment_prompts,
    )

    chat_env, _ = settings.resolve_chatbot_api_key()
    reply = (
        f"I drafted a **{duration}s** long-form storyboard for **{p_cfg.display_name}** "
        f"using **{len(chunks)} chained segment(s)** ({', '.join(f'{c}s' for c in chunks)}) "
        f"at **{res_label} ({ratio})**, interpolated toward **{fps} fps** ({req.default_interpolation.value}).\n\n"
        f"Tap **Generate with {p_cfg.display_name}** below to queue it, or keep chatting to refine the scenes.\n"
        f"*(Running built-in local planner — export `{chat_env}` on the server to enable an LLM director.)*"
    )
    return AgentChatResponse(
        mode="local_planner",
        reply=reply,
        model_used="local-director-planner",
        plan=plan,
    )


def _system_prompt(settings: Settings, preferred: ProviderId | None) -> str:
    specs = []
    for pid in ("seedance26", "happywan_prime", "kling_4_5", "pixverse_v7"):
        p = settings.get_provider(pid)
        specs.append(
            f"- {pid} ({p.display_name}): max {p.max_chunk_seconds}s/segment, resolutions {list(p.resolutions)}"
        )
    pref_line = f"User preferred provider: {preferred}." if preferred else "Pick the best provider or follow user request."
    return (
        "You are an expert AI Film Director helping a user design long-form (4-120s) AI videos.\n"
        "Available video generation models (NEVER suggest LTX 2.5):\n"
        + "\n".join(specs)
        + f"\n{pref_line}\n"
        "Always respond with strict JSON (no markdown fences) matching:\n"
        '{"reply": "concise director explanation", "plan": {"title": "short title", '
        '"provider": "seedance26|happywan_prime|kling_4_5|pixverse_v7", '
        '"duration_seconds": 60, "resolution_label": "480p|720p|1080p|2k|4k", '
        '"aspect_ratio": "16:9|9:16|1:1|21:9|4:3|3:4", "target_fps": 60, '
        '"generate_audio": true, "global_prompt": "...", '
        '"segment_prompts": ["Scene 1...", "Scene 2..."]}}\n'
        "For PixVerse V7 include [0.0s], [Xs] timestamp cues inside each segment prompt. "
        "Make segment_prompts count match ceil(duration_seconds / provider_max_chunk_seconds)."
    )


def run_director_agent(
    req: AgentChatRequest,
    settings: Settings,
    http_client: httpx.Client | None = None,
) -> AgentChatResponse:
    chat_env, api_key = settings.resolve_chatbot_api_key()
    if not api_key:
        return _build_local_plan(req, settings)

    messages_payload = [{"role": "system", "content": _system_prompt(settings, req.preferred_provider)}]
    for m in req.messages[-16:]:
        messages_payload.append({"role": m.role, "content": m.content})

    url = f"{settings.chatbot_base_url.rstrip('/')}/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    body = {
        "model": settings.chatbot_model,
        "messages": messages_payload,
        "temperature": 0.7,
        "response_format": {"type": "json_object"},
    }

    try:
        if http_client is not None:
            resp = http_client.post(url, headers=headers, json=body, timeout=60.0)
        else:
            with httpx.Client() as client:
                resp = client.post(url, headers=headers, json=body, timeout=60.0)

        if resp.status_code >= 400:
            logger.warning("Director LLM (%s) returned HTTP %s; falling back to local planner.", chat_env, resp.status_code)
            fallback = _build_local_plan(req, settings)
            fallback.reply = (
                f"LLM endpoint returned HTTP {resp.status_code}; switched to local storyboard planner.\n\n"
                + fallback.reply
            )
            return fallback

        raw_content = resp.json()["choices"][0]["message"]["content"]
        parsed = json.loads(raw_content)
        reply_text = str(parsed.get("reply") or "Here is your long-form storyboard plan.")
        raw_plan = parsed.get("plan")
        if not isinstance(raw_plan, dict):
            return AgentChatResponse(mode="llm", reply=reply_text, model_used=settings.chatbot_model, plan=None)

        pid_raw = str(raw_plan.get("provider") or req.preferred_provider or settings.default_provider).strip()
        if pid_raw == "seedance25":
            pid_raw = "seedance26"
        if pid_raw not in ("seedance26", "happywan_prime", "kling_4_5", "pixverse_v7"):
            pid_raw = req.preferred_provider or settings.default_provider
        provider: ProviderId = pid_raw  # type: ignore[assignment]
        p_cfg = settings.get_provider(provider)

        duration = max(4, min(120, int(raw_plan.get("duration_seconds", req.default_duration_seconds))))
        ratio = str(raw_plan.get("aspect_ratio") or "16:9")
        if ratio not in _RESOLUTION_MAP:
            ratio = "16:9"
        res_label = str(raw_plan.get("resolution_label") or ("1080p" if provider == "kling_4_5" else "720p")).lower()
        if res_label not in p_cfg.resolutions:
            res_label = p_cfg.resolutions[-1] if res_label in ("2k", "4k") else p_cfg.resolutions[0]
        width, height = _RESOLUTION_MAP[ratio].get(res_label, (1280, 720))

        fps_val = int(raw_plan.get("target_fps", req.default_target_fps))
        if fps_val not in (24, 25, 48, 50, 60, 120, 144):
            fps_val = req.default_target_fps

        segs = [str(s).strip() for s in (raw_plan.get("segment_prompts") or []) if str(s).strip()]
        expected_chunks = split_integer_duration_chunks(duration, p_cfg.max_chunk_seconds)
        global_prompt = str(raw_plan.get("global_prompt") or (segs[0] if segs else "Cinematic video sequence")).strip()
        if not segs:
            segs = [
                _beat_template(i, len(expected_chunks), sec, global_prompt, provider)
                for i, sec in enumerate(expected_chunks)
            ]

        env_name, secret_val = settings.resolve_provider_api_key(provider)
        plan = AgentStoryboardPlan(
            title=str(raw_plan.get("title") or f"{p_cfg.display_name} Storyboard")[:80],
            provider=provider,
            provider_display_name=p_cfg.display_name,
            api_key_env=env_name,
            api_key_configured=(secret_val is not None),
            duration_seconds=duration,
            chunk_seconds=p_cfg.max_chunk_seconds,
            width=width,
            height=height,
            resolution_label=res_label,
            aspect_ratio=ratio,
            native_fps=24,
            target_fps=fps_val,
            interpolation=req.default_interpolation,
            generate_audio=bool(raw_plan.get("generate_audio", True)),
            global_prompt=global_prompt,
            segment_prompts=segs,
        )
        return AgentChatResponse(
            mode="llm",
            reply=reply_text,
            model_used=settings.chatbot_model,
            plan=plan,
        )
    except Exception as exc:
        logger.warning("Director LLM error (%s); falling back to local planner.", exc)
        fallback = _build_local_plan(req, settings)
        fallback.reply = f"LLM call fell back to local planner ({exc}).\n\n" + fallback.reply
        return fallback
