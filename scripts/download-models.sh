#!/usr/bin/env bash
# KhmerDub AI — Idempotent AI Model Pre-Downloader
# Reuses already-cached weights in Docker volume `khmerdub_model_cache` and `data/model_cache/voxcpm2`.
#
# Usage:
#   ./scripts/download-models.sh              # Pre-download core CPU models (Whisper + NLLB + Demucs)
#   ./scripts/download-models.sh --all        # Core models + optional VoxCPM2 (~4.8 GB)
#   ./scripts/download-models.sh --whisper    # Only faster-whisper model
#   ./scripts/download-models.sh --nllb       # Only Meta NLLB-200-distilled-600M
#   ./scripts/download-models.sh --demucs     # Only Demucs audio-cleaning checkpoint (~80 MB, SHA-256 verified)
#   ./scripts/download-models.sh --voxcpm     # Only openbmb/VoxCPM2 (~4.8 GB)

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"

DO_WHISPER=false
DO_NLLB=false
DO_DEMUCS=false
DO_VOXCPM=false

if [ "$#" -eq 0 ]; then
  DO_WHISPER=true
  DO_NLLB=true
  DO_DEMUCS=true
else
  for arg in "$@"; do
    case "${arg}" in
      --all) DO_WHISPER=true; DO_NLLB=true; DO_DEMUCS=true; DO_VOXCPM=true ;;
      --whisper) DO_WHISPER=true ;;
      --nllb) DO_NLLB=true ;;
      --demucs) DO_DEMUCS=true ;;
      --voxcpm) DO_VOXCPM=true ;;
      -h|--help)
        echo "Usage: ./scripts/download-models.sh [--all | --whisper | --nllb | --demucs | --voxcpm]"
        exit 0
        ;;
      *)
        echo "[ERROR] Unknown option: ${arg}"
        exit 1
        ;;
    esac
  done
fi

ensure_backend_running() {
  if ! docker compose ps --status running 2>/dev/null | grep -q backend; then
    echo "[INFO] Backend container is not running; starting it first..."
    docker compose up -d backend
  fi
}

if [ "${DO_WHISPER}" = true ]; then
  ensure_backend_running
  echo "[1/4] Preparing faster-whisper model (cached in khmerdub_model_cache)..."
  docker compose exec -T backend python3 -c "
from faster_whisper import WhisperModel
from app.core.config import settings
m = settings.WHISPER_MODEL or settings.WHISPER_MODEL_SIZE
print(f'Ensuring Whisper model: {m} ({settings.WHISPER_DEVICE}/{settings.WHISPER_COMPUTE_TYPE})')
WhisperModel(m, device=settings.WHISPER_DEVICE, compute_type=settings.WHISPER_COMPUTE_TYPE)
print('Whisper model ready.')
"
fi

if [ "${DO_NLLB}" = true ]; then
  ensure_backend_running
  echo "[2/4] Preparing Meta NLLB-200 offline translation model (~2.4 GB, CC BY-NC 4.0)..."
  docker compose exec -T backend python3 -c "
from transformers import AutoTokenizer, AutoModelForSeq2SeqLM
from app.core.config import settings
m = settings.TRANSLATION_MODEL
print(f'Ensuring NLLB model: {m}')
AutoTokenizer.from_pretrained(m)
AutoModelForSeq2SeqLM.from_pretrained(m)
print('NLLB model ready.')
"
fi

if [ "${DO_DEMUCS}" = true ]; then
  ensure_backend_running
  echo "[3/4] Preparing Demucs audio-cleaning checkpoint (~80 MB, SHA-256 verified)..."
  docker compose exec -T backend python3 /app/scripts/download_cleaning_model.py
fi

if [ "${DO_VOXCPM}" = true ]; then
  VOX_DIR="${ROOT_DIR}/data/model_cache/voxcpm2"
  VOX_ID="${VOXCPM_MODEL_ID:-openbmb/VoxCPM2}"
  if [ -f "${VOX_DIR}/model.safetensors" ] && [ -f "${VOX_DIR}/audiovae.pth" ]; then
    echo "[4/4] VoxCPM2 weights already cached in ${VOX_DIR} (skipping download)."
  else
    ensure_backend_running
    mkdir -p "${VOX_DIR}"
    echo "[4/4] Downloading ${VOX_ID} (~4.8 GB) into data/model_cache/voxcpm2 ..."
    docker compose exec -T backend python3 -c "
from huggingface_hub import snapshot_download
snapshot_download(repo_id='${VOX_ID}', local_dir='/app/data/model_cache/voxcpm2')
print('VoxCPM2 download complete.')
"
  fi
fi

echo "[OK] Requested AI models are ready."
