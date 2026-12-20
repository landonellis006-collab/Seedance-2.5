# Open Generative Video Models

Android video studio & FastAPI backend supporting **4 separate AI video models** — **Seedance 2.6**, **HappyWan Prime**, **Kling 4.5**, and **PixVerse V7** — each using **user-named API key environment variables** on your own server, plus an **AI Director Chatbot Agent** for planning and launching **4–120 second** multi-segment videos up to **144 fps**.

### Download / Website

| What | Link |
| --- | --- |
| **Releases website** (GitHub Pages) | https://landonellis006-collab.github.io/Open-Generative-Video-Models/ |
| **Direct APK download** | https://github.com/landonellis006-collab/Seedance-2.5/releases/latest |
| **All releases** | https://github.com/landonellis006-collab/Seedance-2.5/releases |
| **Packages** (Docker image, GitHub Packages) | https://github.com/landonellis006-collab?tab=packages |

Both the pages site and the release links keep working after the repository is renamed to **`Open-Generative-Video-Models`** — GitHub redirects the old URLs, and the pages site auto-detects its own owner/repo name at runtime.

### No account, no subscription

The APK has **no login, no sign-up, no subscription, and no ads**. It never contains an API key. You either:

* **Bring your own named key** — set one environment variable on your own backend and tell the app only its **name** (e.g. `MY_SEEDANCE_KEY`). No key is ever typed into the APK, committed to Git, or sent to us.
* **Run with zero keys** — start the backend with `ENABLE_DEMO_PROVIDER=true` and pick the **Synthetic Demo** provider. It renders clearly-labelled test-pattern video locally with FFmpeg so you can exercise the whole 4–120s / 144 fps pipeline without paying anyone.

> **Honest note:** real Seedance 2.6 / HappyWan Prime / Kling 4.5 / PixVerse V7 renders are produced by those vendors' paid APIs — running them still consumes *your* key and *your* vendor credits. This project is free (MIT): it never charges you, never proxies your traffic, and never bundles someone else's key. The zero-key Synthetic Demo mode is not AI-generated footage.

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
  -e ENABLE_DEMO_PROVIDER=true \
  -e SEEDANCE_API_KEY_ENV=MY_SEEDANCE_KEY -e MY_SEEDANCE_KEY="$MY_SEEDANCE_KEY" \
  -e HAPPYWAN_API_KEY_ENV=MY_HAPPYWAN_KEY -e MY_HAPPYWAN_KEY="$MY_HAPPYWAN_KEY" \
  -e KLING_API_KEY_ENV=MY_KLING_KEY -e MY_KLING_KEY="$MY_KLING_KEY" \
  -e PIXVERSE_API_KEY_ENV=MY_PIXVERSE_KEY -e MY_PIXVERSE_KEY="$MY_PIXVERSE_KEY" \
  -e CHATBOT_API_KEY_ENV=MY_LLM_KEY -e MY_LLM_KEY="$MY_LLM_KEY" \
  ghcr.io/landonellis006-collab/open-generative-video-models-backend:latest
```

Drop any `-e MY_*` pairing you do not need. With every key pair removed and `ENABLE_DEMO_PROVIDER=true`, the container still serves the full API and the APK can render zero-key **Synthetic Demo** clips.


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

## Repository Identity — Name & Bio (copy-paste for GitHub Settings)

**Repository name**

```
Open-Generative-Video-Models
```

**Repository description ("bio", max 350 chars)**

```
Free & open-source (MIT) Android + FastAPI video studio with 4 switchable AI video models — Seedance 2.6, HappyWan Prime, Kling 4.5 and PixVerse V7. Generate 4–120s multi-shot videos up to 144 fps. No accounts, no subscriptions. Name your own API-key env vars; zero-key demo mode included.
```

**Website field (Settings → General → Website)**

```
https://landonellis006-collab.github.io/Open-Generative-Video-Models/
```

**Topics**

```
ai-video, text-to-video, seedance, happywan, kling, pixverse, android, kotlin, fastapi, ffmpeg, frame-interpolation, generative-ai
```

### Renaming the repository

The connected GitHub App does not have repository-administration scope, so the rename itself must be done once in the GitHub UI:

1. **Settings → General → Repository name** → `Open-Generative-Video-Models` → **Rename** (https://github.com/landonellis006-collab/Seedance-2.5/settings).
2. Paste the description, website and topics above on the same page.
3. **Settings → Pages → Build and deployment → Source: GitHub Actions** (https://github.com/landonellis006-collab/Seedance-2.5/settings/pages). Then run **Actions → Deploy Releases Website → Run workflow** once — the site goes live immediately. A daily schedule also redeploys it automatically, so nothing breaks if you forget.

Steps 1–3 need the repository **Administration** permission, which the connected Arena GitHub App does not hold (it can push code, open PRs, publish releases, packages and run workflows, but it cannot rename a repo, edit its description, or enable Pages).

Nothing else needs editing: this repository's workflow YAML uses `${{ github.repository }}`, the pages site re-derives its own owner/repo at runtime, and GitHub permanently redirects the old repository/release URLs.

## Building the Android APK

* **Download** the signed-for-sideloading debug APK from the [latest release](https://github.com/landonellis006-collab/Seedance-2.5/releases/latest) or from the [releases website](https://landonellis006-collab.github.io/Open-Generative-Video-Models/).
* **Build from source** in Android Studio / Gradle (JDK 17 + Android SDK API 35):

```bash
cd android
gradle assembleDebug        # -> app/build/outputs/apk/debug/app-debug.apk
```

Every push to `main` (and every `v*` tag) rebuilds it in CI: `Build Android APK & Test Backend` uploads the APK as a workflow artifact, and `Publish Release & Packages` attaches the APK, the Python wheel/sdist, `SHA256SUMS.txt`, and the GHCR container image to the GitHub Release.

## Launch Checklist (releases, packages, name, bio, website)

| Step | Status |
| --- | --- |
| GitHub Release with APK + Python package + checksums | `Publish Release & Packages` workflow, tag `v2.2.0` |
| Container package | `ghcr.io/landonellis006-collab/open-generative-video-models-backend:latest` |
| Releases website | `docs/` → GitHub Pages workflow (enable Pages once in Settings) |
| Repository name | *one-click rename in Settings* (see above — needs Administration permission) |
| Description / bio + website field | copy-paste block above (Settings → General) |
| Pages site enablement | *Settings → Pages → Source: GitHub Actions* |

---

## Verification

```bash
cd backend
pytest tests -v
```

### Server tab says “Connection error” at `http://10.0.2.2:8000`?

That address is **only** the Android Emulator's shortcut to a server running on the computer hosting the emulator. New installs on physical devices leave the Server URL empty instead of attempting this unreachable address. It is not an automatic API-key connection, and installing the APK does not start the backend. Run the backend as shown above, then open `http://localhost:8000/health` on the computer to verify it is running. In the emulator, keep `http://10.0.2.2:8000` and tap **Save & Test Connection**. On a physical phone, change the Server URL to `http://<your-computer-LAN-IP>:8000` (both devices on the same network; allow port 8000 through your firewall), or use a reachable HTTPS/Tailscale endpoint. Do not use `localhost` or `10.0.2.2` on a physical phone. The optional **server bearer token** is separate from video provider keys; provider key *values* must be configured in the backend environment, not pasted into the app.

### Direct provider mode (no computer backend)

The Android **Server** tab also offers **Direct provider mode**. Save each of your four *actual* vendor API credentials on your device (never share them in chat or commit them to Git), enter a prompt, and tap Generate for Seedance 2.6, HappyWan Prime, Kling 4.5, or PixVerse V7. Credentials are encrypted using Android Keystore, backup is disabled, and requests use the selected provider's HTTPS API. Saving a credential is **not** an authentication test; only a successful provider request demonstrates access. Direct mode currently supports one 5-second text-to-video clip at a time; backend queue, agent, uploads, multi-segment stitching, and interpolation still require the backend. HappyWan accounts that require a workspace-specific URL should enter their official Alibaba Model Studio/QwenCloud HTTPS endpoint. Vendor API access and credits are still necessary.
