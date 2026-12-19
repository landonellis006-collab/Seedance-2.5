# FastAPI + FFmpeg backend image for Seedance 2.6, HappyWan Prime, Kling 4.5, and PixVerse V7.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg ca-certificates && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml requirements.txt ./
COPY app ./app
RUN pip install --upgrade pip && pip install --no-cache-dir .

ENV HOST=0.0.0.0 \
    PORT=8000 \
    DEFAULT_PROVIDER=seedance26 \
    DATA_DIR=/app/data \
    OUTPUT_DIR=/app/outputs \
    UPLOAD_DIR=/app/uploads

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
