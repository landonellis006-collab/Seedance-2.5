# Open Generative Video Models

Android video studio & FastAPI backend supporting **4 separate AI video models** — **Seedance 2.6**, **HappyWan Prime**, **Kling 4.5**, and **PixVerse V7** — each using **user-named API key environment variables** on your own server, plus an **AI Director Chatbot Agent** for planning and launching **4–120 second** multi-segment videos up to **144 fps**.

**Releases Website (GitHub Pages):**
* Before repo rename: `https://landonellis006-collab.github.io/Seedance-2.5/` *(enable **Settings → Pages → Source: GitHub Actions** once)*
* After renaming to `Open-Generative-Video-Models`: `https://landonellis006-collab.github.io/Open-Generative-Video-Models/`
* Direct GitHub Releases: `https://github.com/landonellis006-collab/Seedance-2.5/releases`

> **Security rule:** Never paste raw API key values into chat, Git, or the APK. Secret keys live exclusively in your server's environment variables; the app only references their **names** (e.g. `MY_SEEDANCE_KEY`, `MY_HAPPYWAN_KEY`, `MY_KLING_KEY`, `MY_PIXVERSE_KEY`, `MY_LLM_KEY`).

---

## Supported AI Video Models (All Independently Selectable)

| Provider ID | Model | Default Endpoint | Max Segment | Resolutions | Default Env Var Name |
| --- | --- | --- | --- | --- | --- |
| `seedance26` | **Seedance 2.6** (`dreamina-seedance-2-6-261215`, optional Flash: `dreamina-seedance-2-6-flash-261215`) | BytePlus ModelArk / Ark-compatible | 30s | `720p`, `1080p`, `4k` | `ARK_API_KEY` (`SEEDANCE_API_KEY_ENV`) |
| `happywan_prime` | **HappyWan Prime** (`happywan-prime`) | Alibaba Cloud Model Studio / QwenCloud | 45s | `480p`, `720p`, `1080p` | `DASHSCOPE_API_KEY` (`HAPPYWAN_API_KEY_ENV`) |
| `kling_4_5` | **Kling 4.5 Preview** (`kling-4.5-preview`) | `https://api-singapore.klingai.com` | 45s | `480p`, `1080p` | `KLING_API_KEY` (`KLING_API_KEY_ENV`) |
| `pixverse_v7` | **PixVerse V7** (`v7`) | `https://app-api.pixverse.ai` | 60s | `480p`, `720p`, `1080p`, `2k` | `PIXVERSE_API_KEY` (`PIXVERSE_API_KEY_ENV`) |

* **Seedance 2.6 note:** Supports `720p` (8-bit), `1080p` (10-bit), and native `4k` (`3840×2160`, 10-bit) on Flagship. `480p` was discontinued in Seedance 2.6, so `480p` requests auto-upgrade to `720p` with a warning. To use **Seedance 2.6 Flash** (720p/1080p lower-cost tier), set `SEEDANCE_MODEL_ID=dreamina-seedance-2-6-flash-261215` (or update `model_id` via `PUT /api/v1/providers/config`). Legacy `DEFAULT_PROVIDER=seedance25` env configs alias automatically to `seedance26`.
* **Kling 4.5 note:** API accepts `480p` and `1080p` only; `720p` requests auto-map to `1080p` with a warning in the plan preview.
* **HappyWan Prime note:** Alibaba Cloud Model Studio requires a workspace-specific domain (`https://{WorkspaceId}.{region}.maas.aliyuncs.com`) or QwenCloud (`https://ap-southeast-1.maas.qwencloudapi.com`).
* **PixVerse V7 note:** Supports 0.1s timestamp instruction tags (`[0.0s]`, `[12.5s]`, ...) and up to **60s** single-pass segments at **2K** (`2560×1440`).
* **4–120s chaining:** Longer videos automatically split into balanced segments, chain each segment from the previous shot's final frame (native `last_frame_url` or FFmpeg frame extraction + upload fallback), and stitch seamlessly with FFmpeg.

---

## AI Director Chatbot Agent

Open the **Agent** tab in the Android app (or `POST /api/v1/agent/chat`) to plan multi-segment long-form scripts for **Seedance 2.6**, **HappyWan Prime**, **Kling 4.5**, or **PixVerse V7** separately:

* **With an LLM key:** Set `CHATBOT_API_KEY_ENV` (default: `OPENAI_API_KEY`), `CHATBOT_BASE_URL` (any OpenAI-compatible `/chat/completions` host, e.g. OpenRouter, Groq, OpenAI, vLLM), and `CHATBOT_MODEL`.
* **Without an LLM key:** Transparently falls back to the built-in **local storyboard planner**, which parses your target model, duration (4–120s), aspect ratio, resolution (`4k` on Seedance 2.6, `2k` on PixVerse V7), FPS (up to 144), and PixVerse V7 `[0.0s]` timestamp cues.
* Tap **Edit** to load a storyboard into the Generate tab, or **Run \<Model\>** to launch immediately.

---

## Repository Structure

| Path | Description |
| --- | --- |
| `backend/` | FastAPI multi-provider server (`seedance_engine.py`, `happywan_engine.py`, `kling_engine.py`, `pixverse_engine.py`, `agent.py`, `planner.py`, `interpolation.py`), slim Dockerfile (`python:3.12-slim` + `ffmpeg`), and `pytest` suite. |
| `android/` | Native Kotlin + Jetpack Compose + Material 3 + Media3 ExoPlayer Android app (API 26+) with 4 tabs: **Generate \| Agent \| Queue \| Server**. |
| `.github/workflows/build-android-apk.yml` | Runs backend `pytest`, Android unit tests, Python wheel/sdist build, and compiles the debug APK. |
| `.github/workflows/release-and-packages.yml` | Publishes tagged GitHub Releases (`APK` + Python `.whl`/`.tar.gz` + `SHA256SUMS.txt`) and pushes the backend container image to GHCR. |

---

## Running the Backend

### Option A: Docker / GHCR (Fastest)

```bash
docker run --rm -p 8000:8000 \
  -e SEEDANCE_API_KEY_ENV=MY_SEEDANCE_KEY -e MY_SEEDANCE_KEY="$MY_SEEDANCE_KEY" \
  -e HAPPYWAN_API_KEY_ENV=MY_HAPPYWAN_KEY -e MY_HAPPYWAN_KEY="$MY_HAPPYWAN_KEY" \
  -e KLING_API_KEY_ENV=MY_KLING_KEY -e MY_KLING_KEY="$MY_KLING_KEY" \
  -e PIXVERSE_API_KEY_ENV=MY_PIXVERSE_KEY -e MY_PIXVERSE_KEY="$MY_PIXVERSE_KEY" \
  -e CHATBOT_API_KEY_ENV=MY_LLM_KEY -e MY_LLM_KEY="$MY_LLM_KEY" \
  ghcr.io/landonellis006-collab/open-generative-video-models-backend:latest
```

### Option B: Local Python (requires `ffmpeg`)

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env   # customize env var NAMES and export your own secrets in your shell
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

You can also rename any provider's env-var **name** (or the chatbot's env-var **name** / base URL) live from the Android **Server** tab (`PUT /api/v1/providers/config`). Names are persisted in `backend/data/provider_keys.json` — secret values are never stored or returned.

### Optional 144 fps Frame Interpolation

* **FFmpeg (`interpolation: "ffmpeg"`):** Built-in `minterpolate` optical-flow synthesis (no extra binary).
* **RIFE (`interpolation: "rife"`):** Install `rife-ncnn-vulkan` on `PATH` (or set `RIFE_BIN`) for faster GPU-accelerated interpolation toward `48 / 60 / 120 / 144 fps`.

---

## Building the Android APK

1. Open the repository's **Actions** tab on GitHub and download `openframe-studio-debug-apk` from the latest green workflow run (or download from **Releases**).
2. Or build locally in Android Studio / Gradle (JDK 17 + Android SDK API 35):

```bash
cd android
gradle assembleDebug
```

Install the APK on your Android device (API 26+), open **Server**, enter your backend URL (`http://192.168.x.x:8000` on Wi-Fi or `http://10.0.2.2:8000` in Android Emulator), tap **Save & Test Connection**, and confirm your named API key env vars show **Set**.

---

## Verification

```bash
cd backend
pytest tests -v
```
