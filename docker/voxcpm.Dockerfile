FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    libsndfile1 \
    curl \
    tzdata \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

ENV PIP_DEFAULT_TIMEOUT=1000
ENV PYTHONUNBUFFERED=1
ENV PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
ENV PYTHONPATH=/app:/app/backend

# Install CUDA-enabled PyTorch + VoxCPM2 and FastAPI inference worker dependencies
RUN pip install --no-cache-dir \
    torch \
    voxcpm \
    fastapi \
    uvicorn \
    psutil \
    soundfile \
    numpy \
    huggingface-hub

COPY backend/app/services/voice /app/backend/app/services/voice

EXPOSE 8002

CMD ["python3", "/app/backend/app/services/voice/worker.py"]
