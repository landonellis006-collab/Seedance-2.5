# CUDA-enabled Dockerfile for self-hosting OpenFrame Studio Backend (LTX-2.5 + FFmpeg + optional RIFE).
# Build: docker build -t openframe-backend ./backend
# Run:   docker run --gpus all -p 8000:8000 -v ~/.cache/huggingface:/root/.cache/huggingface \
#          -v $(pwd)/outputs:/app/outputs -e HF_TOKEN=your_hf_token openframe-backend
FROM nvidia/cuda:12.8.0-runtime-ubuntu24.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 python3-pip python3-venv ffmpeg git ca-certificates \
    libvulkan1 libsndfile1 && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app
RUN python3 -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt requirements-gpu.txt ./
RUN pip install --upgrade pip && pip install -r requirements-gpu.txt

COPY app ./app

ENV HOST=0.0.0.0 \
    PORT=8000 \
    ENGINE_MODE=ltx25 \
    DATA_DIR=/app/data \
    OUTPUT_DIR=/app/outputs \
    UPLOAD_DIR=/app/uploads

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
