#!/usr/bin/env bash
# KhmerDub AI — Automated Idempotent Setup Script (Linux / macOS / WSL2)
# Usage:
#   ./scripts/setup.sh                  # Standard CPU Docker setup (recommended default)
#   ./scripts/setup.sh --gpu            # Include Dockerized NVIDIA GPU VoxCPM2 service
#   ./scripts/setup.sh --download-models # Also pre-download Whisper, NLLB-200 & Demucs models
#   ./scripts/setup.sh --no-build       # Skip rebuilding Docker images if already built

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"

USE_GPU=false
DOWNLOAD_MODELS=false
DO_BUILD=true

for arg in "$@"; do
  case "${arg}" in
    --gpu) USE_GPU=true ;;
    --download-models) DOWNLOAD_MODELS=true ;;
    --no-build) DO_BUILD=false ;;
    -h|--help)
      echo "Usage: ./scripts/setup.sh [--gpu] [--download-models] [--no-build]"
      exit 0
      ;;
    *)
      echo "[ERROR] Unknown argument: ${arg}"
      echo "Usage: ./scripts/setup.sh [--gpu] [--download-models] [--no-build]"
      exit 1
      ;;
  esac
done

info()  { printf "\033[1;34m[INFO]\033[0m %s\n" "$*"; }
ok()    { printf "\033[1;32m[ OK ]\033[0m %s\n" "$*"; }
warn()  { printf "\033[1;33m[WARN]\033[0m %s\n" "$*"; }
fail()  { printf "\033[1;31m[FAIL]\033[0m %s\n" "$*"; exit 1; }

echo "============================================================"
echo "  KhmerDub AI — Automated Setup"
echo "============================================================"

# 1. Detect OS
OS_NAME="$(uname -s)"
ARCH_NAME="$(uname -m)"
info "Detected platform: ${OS_NAME} (${ARCH_NAME})"

# 2. Check Docker & Docker Compose v2
if ! command -v docker >/dev/null 2>&1; then
  fail "Docker is not installed. Install Docker Engine or Docker Desktop first: https://docs.docker.com/get-docker/"
fi
if ! docker compose version >/dev/null 2>&1; then
  fail "Docker Compose v2 ('docker compose') is not available. Please upgrade Docker."
fi
if ! docker info >/dev/null 2>&1; then
  fail "Docker daemon is not running or current user lacks permissions. Start Docker or add your user to the 'docker' group."
fi
ok "Docker & Docker Compose v2 are available ($(docker compose version --short 2>/dev/null || echo 'v2'))"

# 3. Check available disk space (recommend >= 10 GB free for images + models)
AVAIL_KB="$(df -Pk "${ROOT_DIR}" | awk 'NR==2 {print $4}')"
AVAIL_GB="$((AVAIL_KB / 1024 / 1024))"
if [ "${AVAIL_GB}" -lt 10 ]; then
  warn "Low disk space detected: ~${AVAIL_GB} GB free (10+ GB recommended for Docker images and AI model caches)."
else
  ok "Available disk space: ~${AVAIL_GB} GB"
fi

# 4. Detect GPU & NVIDIA Container Toolkit
HAS_NVIDIA_GPU=false
HAS_NVIDIA_DOCKER=false
if command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi >/dev/null 2>&1; then
  HAS_NVIDIA_GPU=true
  GPU_INFO="$(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader | head -n 1)"
  ok "NVIDIA GPU detected: ${GPU_INFO}"
  if docker info --format '{{json .Runtimes}}' 2>/dev/null | grep -qi nvidia; then
    HAS_NVIDIA_DOCKER=true
    ok "NVIDIA Container Toolkit runtime detected in Docker"
  else
    warn "NVIDIA Container Toolkit is not configured in Docker."
    if [ "${USE_GPU}" = true ]; then
      fail "--gpu requires NVIDIA Container Toolkit. See docs/GPU_SETUP.md or run host Conda worker via ./scripts/run_voxcpm_worker.sh."
    fi
  fi
else
  if [ "${USE_GPU}" = true ]; then
    fail "--gpu requested, but no working NVIDIA GPU ('nvidia-smi') was detected."
  fi
  info "No NVIDIA GPU detected — configuring standard CPU mode (Whisper + NLLB-200 + Microsoft Edge Neural TTS)."
fi

# 5. Prepare persistent data directories (idempotent)
for subdir in uploads outputs temp projects voice_profiles toolkit logs model_cache; do
  mkdir -p "${ROOT_DIR}/data/${subdir}"
done
ok "Persistent storage directories verified under data/"

# 6. Create .env from .env.example if missing (never overwrite existing .env)
if [ ! -f "${ROOT_DIR}/.env" ]; then
  cp "${ROOT_DIR}/.env.example" "${ROOT_DIR}/.env"
  # Generate a unique local shared secret for VoxCPM2 worker auth
  RANDOM_SECRET=""
  if command -v openssl >/dev/null 2>&1; then
    RANDOM_SECRET="$(openssl rand -hex 24)"
  elif command -v python3 >/dev/null 2>&1; then
    RANDOM_SECRET="$(python3 -c 'import secrets; print(secrets.token_hex(24))')"
  fi
  if [ -n "${RANDOM_SECRET}" ]; then
    if sed --version >/dev/null 2>&1; then
      sed -i "s/^VOXCPM_INTERNAL_SECRET=.*/VOXCPM_INTERNAL_SECRET=${RANDOM_SECRET}/" "${ROOT_DIR}/.env"
    else
      sed -i '' "s/^VOXCPM_INTERNAL_SECRET=.*/VOXCPM_INTERNAL_SECRET=${RANDOM_SECRET}/" "${ROOT_DIR}/.env"
    fi
  fi
  ok "Created .env from .env.example (with generated VOXCPM_INTERNAL_SECRET)"
else
  ok "Existing .env preserved (not overwritten)"
fi

# Load port settings from .env
BACKEND_PORT="$(grep -E '^BACKEND_PORT=' "${ROOT_DIR}/.env" | tail -n 1 | cut -d= -f2 | tr -d '"\r' || true)"
FRONTEND_PORT="$(grep -E '^FRONTEND_PORT=' "${ROOT_DIR}/.env" | tail -n 1 | cut -d= -f2 | tr -d '"\r' || true)"
BACKEND_PORT="${BACKEND_PORT:-8000}"
FRONTEND_PORT="${FRONTEND_PORT:-5173}"

# 7. Build & start containers
COMPOSE_FILES=(-f compose.yaml)
if [ "${USE_GPU}" = true ]; then
  COMPOSE_FILES+=(-f compose.gpu.yaml)
  info "Starting KhmerDub AI in NVIDIA GPU Docker mode..."
else
  info "Starting KhmerDub AI in standard Docker mode..."
fi

if [ "${DO_BUILD}" = true ]; then
  docker compose "${COMPOSE_FILES[@]}" up -d --build
else
  docker compose "${COMPOSE_FILES[@]}" up -d
fi

# 8. Wait for backend & frontend readiness
info "Waiting for backend API on http://localhost:${BACKEND_PORT}/api/health ..."
BACKEND_READY=false
for _ in $(seq 1 45); do
  if curl -fsS "http://localhost:${BACKEND_PORT}/api/health" >/dev/null 2>&1; then
    BACKEND_READY=true
    break
  fi
  sleep 2
done
if [ "${BACKEND_READY}" != true ]; then
  warn "Backend did not respond within 90s. Check logs: docker compose logs backend"
  exit 1
fi
ok "Backend API is healthy!"

info "Waiting for frontend UI on http://localhost:${FRONTEND_PORT} ..."
FRONTEND_READY=false
for _ in $(seq 1 30); do
  if curl -fsS "http://localhost:${FRONTEND_PORT}" >/dev/null 2>&1; then
    FRONTEND_READY=true
    break
  fi
  sleep 2
done
if [ "${FRONTEND_READY}" != true ]; then
  warn "Frontend did not respond within 60s. Check logs: docker compose logs frontend"
  exit 1
fi
ok "Frontend Web UI is ready!"

# 9. Optional model pre-download
if [ "${DOWNLOAD_MODELS}" = true ]; then
  info "Pre-downloading core AI models..."
  if [ "${USE_GPU}" = true ]; then
    "${ROOT_DIR}/scripts/download-models.sh" --all
  else
    "${ROOT_DIR}/scripts/download-models.sh"
  fi
fi

echo ""
echo "============================================================"
echo "  KhmerDub AI is Ready!"
echo "============================================================"
echo "  Web App:      http://localhost:${FRONTEND_PORT}"
echo "  Backend API:  http://localhost:${BACKEND_PORT}"
echo "  Swagger Docs: http://localhost:${BACKEND_PORT}/docs"
echo ""
if [ "${HAS_NVIDIA_GPU}" = true ] && [ "${USE_GPU}" != true ]; then
  echo "  Optional GPU Voice Cloning (VoxCPM2):"
  if [ "${HAS_NVIDIA_DOCKER}" = true ]; then
    echo "    Docker GPU mode: ./scripts/start.sh --gpu"
  else
    echo "    Host GPU worker: ./scripts/run_voxcpm_worker.sh (see docs/GPU_SETUP.md)"
  fi
  echo ""
fi
echo "  Diagnostics:  ./scripts/doctor.sh"
echo "  Stop stack:   ./scripts/stop.sh"
echo "============================================================"
