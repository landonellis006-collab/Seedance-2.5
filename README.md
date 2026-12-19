# OpenFrame Studio — Video Client & Backend (`ltx25` + `seedance25`)

**OpenFrame Studio** is an Android client (Kotlin + Jetpack Compose + Media3) and FastAPI backend supporting **three** engines:

1. **`ENGINE_MODE=ltx25` (default, open weights, no API fees):** Self-hosted **Lightricks LTX-2.5** (`Lightricks/LTX-2.5-Diffusers`) running on your own CUDA GPU.
2. **`ENGINE_MODE=seedance25` (BYO provider API key):** Calls **BytePlus ModelArk**, **Volcengine Ark**, or any Ark-compatible **Seedance 2.5** endpoint using the server environment variable named by `SEEDANCE_API_KEY_ENV` (default: `ARK_API_KEY`). **Never paste raw API key values into chat or commit them to Git** — keep the secret strictly in your server's environment.
3. **`ENGINE_MODE=demo` (opt-in smoke test):** Renders synthetic FFmpeg test patterns for connectivity testing without a GPU or API key.

All three modes support **4–120 second multi-segment chaining**, FFmpeg stitching, and optional **FFmpeg / RIFE frame interpolation toward 48 / 60 / 120 / 144 fps**.

---

## Repository Layout

| Path | Description |
| --- | --- |
| `backend/` | Self-hosted FastAPI GPU server wrapping `Lightricks/LTX-2.5-Diffusers`, last-frame segment chaining (4–120s), FFmpeg stitching, and FFmpeg `minterpolate` / `rife-ncnn-vulkan` frame interpolation (48/60/120/144 fps). |
| `android/` | Native Android Studio project (Kotlin, Jetpack Compose, Material 3, Media3 ExoPlayer, OkHttp, DataStore). Connects directly to your backend URL over LAN, Tailscale, or HTTPS. |
| `.github/workflows/build-android-apk.yml` | GitHub Actions workflow that runs backend `pytest`, runs Android unit tests, compiles `app-debug.apk`, and uploads it as a downloadable artifact. |

---

## Part 1: Run the Self-Hosted Backend (GPU Host)

### Requirements for Real LTX-2.5 Inference
* **GPU:** NVIDIA CUDA GPU with **32 GB+ VRAM recommended** (16 GB+ possible with CPU offload/quantization; A100/H100 for faster generation).
* **OS / Runtime:** Linux (or Docker + NVIDIA Container Toolkit), Python **3.12+**, CUDA **12.7+**, `ffmpeg` + `ffprobe`.
* **Hugging Face model terms:** `Lightricks/LTX-2.5-Diffusers` is gated under the **LTX-2.x Community License** (free for personal use and organizations under $10M ARR). Accept the terms on Hugging Face once and authenticate on your server via `hf auth login` (or pass `HF_TOKEN` to Docker).
* **Optional RIFE neural interpolation:** Install [`rife-ncnn-vulkan`](https://github.com/nihui/rife-ncnn-vulkan/releases) on your server `PATH` (or set `RIFE_BIN`) for faster GPU-accelerated Vulkan interpolation instead of CPU FFmpeg `minterpolate`.

### Option A: Docker (Recommended)
* **Prebuilt container package (Seedance 2.5 API & demo modes):**
  ```bash
  docker pull ghcr.io/landonellis006-collab/seedance-2.5-backend:latest
  docker run --rm -p 8000:8000 \
    -e ENGINE_MODE=seedance25 \
    -e SEEDANCE_API_KEY_ENV=ARK_API_KEY \
    -e ARK_API_KEY="$ARK_API_KEY" \
    ghcr.io/landonellis006-collab/seedance-2.5-backend:latest
  ```
* **Self-hosted GPU image (LTX-2.5 open weights):**
  ```bash
  docker build -t openframe-backend ./backend
  docker run --gpus all -p 8000:8000 \
    -v ~/.cache/huggingface:/root/.cache/huggingface \
    -v "$(pwd)/outputs:/app/outputs" \
    -e HF_TOKEN=your_hf_token \
    openframe-backend
  ```

### Option B: Python Virtual Environment
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-gpu.txt
cp .env.example .env
# Authenticate once for gated LTX-2.5 weights:
hf auth login
# Start server on all interfaces (no auth required on private LAN/Tailscale):
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### Option D: Seedance 2.5 via Named Provider API Key (`ENGINE_MODE=seedance25`)
No GPU is required on the backend host (only `ffmpeg` and optionally `rife-ncnn-vulkan` for stitching/interpolation). Configure the **name** of your environment variable with `SEEDANCE_API_KEY_ENV` (default `ARK_API_KEY`), export the secret in your shell (never commit it), and start the server:
```bash
cd backend
pip install -r requirements.txt
export MY_SEEDANCE_KEY="<set-in-your-shell-never-commit>"
ENGINE_MODE=seedance25 \
SEEDANCE_API_KEY_ENV=MY_SEEDANCE_KEY \
SEEDANCE_BASE_URL=https://ark.ap-southeast.bytepluses.com/api/v3 \
SEEDANCE_MODEL_ID=dreamina-seedance-2-5-260628 \
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
* **Volcengine Ark:** set `SEEDANCE_BASE_URL=https://ark.cn-beijing.volces.com/api/v3` and `SEEDANCE_MODEL_ID=doubao-seedance-2-5-260628`.
* **Duration chaining (4–120s):** Seedance 2.5 accepts 4–30s per task. Longer videos chain `return_last_frame: true` → `last_frame_url` (`role: "first_frame"`, `ratio: "adaptive"`) across multiple billed API tasks, then stitch with FFmpeg.
* **Key safety:** `/health` only reports the environment variable **name** (`seedance_api_key_env`) and a boolean (`seedance_api_key_configured`) — never the secret value.

### Option C: Smoke-Testing Without a GPU (`ENGINE_MODE=demo`)
If you want to verify connectivity, job polling, FFmpeg stitching, and interpolation before setting up a GPU host, explicitly opt into synthetic test-pattern mode (requires `ffmpeg`):
```bash
cd backend
pip install -r requirements.txt
ENGINE_MODE=demo uvicorn app.main:app --host 0.0.0.0 --port 8000
```
Demo outputs are visibly badged **`DEMO`** in the API and Android app and are **not** AI videos.

### Optional Security for Public Exposure
Leave `SERVER_AUTH_TOKEN` empty for zero-auth LAN or Tailscale use. If you expose your backend over the public internet (e.g., behind a reverse proxy/Cloudflare Tunnel), set `SERVER_AUTH_TOKEN` on the server and paste the same token into the Android **Server** tab.

---

## Part 2: Build & Install the Android `.apk`

> Note: This repository was authored in a sandbox without a preinstalled JDK/Android SDK, so no prebuilt binary `.apk` is committed. Use **GitHub Actions** (below) or **Android Studio** to compile the real `.apk`.

### Option A: GitHub Releases or Actions (No Local Android SDK Needed)
* **Releases:** Download `openframe-studio-v*-debug.apk` (along with the backend Python `.whl`/`.tar.gz` and `SHA256SUMS.txt`) from the repository's **Releases** page.
* **CI artifacts:** Push to a branch or PR to run **Actions → Build Android APK & Test Backend**, then download the **`openframe-studio-debug-apk`** artifact.
* Transfer `app-debug.apk` to your Android phone (Android 8.0 / API 26+) and install (allow installing from unknown sources if prompted).

### Option B: Android Studio Locally
1. Open the `android/` directory in Android Studio.
2. Let Gradle sync (Android Studio generates `gradle-wrapper.jar` automatically from `gradle/wrapper/gradle-wrapper.properties`).
3. Run **Build → Build Bundle(s) / APK(s) → Build APK(s)**.

### Connecting the App to Your Server
Open the **Server** tab inside OpenFrame Studio:
* **Android Emulator on same PC:** `http://10.0.2.2:8000`
* **Phone on same Wi-Fi LAN:** `http://<your-gpu-pc-ip>:8000` (e.g., `http://192.168.1.50:8000`)
* **Remote over Tailscale:** `http://<tailscale-ip-or-magicdns>:8000`

Tap **Save & Test Connection**. Green `LTX-2.5` indicates ready; amber `DEMO` indicates synthetic smoke-test mode.

---

## How 4–120s & 144 fps Work (and Practical Caveats)

* **LTX-2.5 alignment:** Width and height snap automatically to multiples of **32**; frame counts per segment snap to **`8n + 1`** (e.g., 97 frames ≈ 4.0s at 24 fps, 121 ≈ 5.0s, 241 ≈ 10.0s).
* **Multi-segment chaining (4–120s):** Requests longer than `chunk_seconds` (default 10s, max 20s) are split into balanced segments. Segment 1 uses text-to-video (or your uploaded start image); segments 2..N extract the final frame of the previous segment and feed it into `LTX2ImageToVideoPipeline` for visual continuity. You can optionally supply one storyboard prompt per line in the app. All segments are stitched with FFmpeg.
* **Frame interpolation (48 / 60 / 120 / 144 fps):** LTX-2.5 natively generates **24 fps** (or 25 fps) video with synchronized **48 kHz** stereo audio. Higher frame rates are synthesized per segment **after** generation via:
  * `ffmpeg`: optical-flow motion-compensated interpolation (`minterpolate`), portable CPU fallback (slow at 144 fps).
  * `rife`: neural interpolation via `rife-ncnn-vulkan` (much faster and cleaner motion when installed on a Vulkan GPU).
* **Mobile playback caveat:** 120 fps and 144 fps MP4s (6× frame count) are significantly larger and take longer to render. Many Android hardware video decoders cap 1080p playback at 60 fps even on 120/144 Hz displays; 48/60 fps offers the best balance of smoothness and compatibility.

---

## Running Backend Tests
```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest tests -v
```
