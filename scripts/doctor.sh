#!/usr/bin/env bash
# KhmerDub AI — Environment, Docker, Model & GPU Diagnostics
# Usage: ./scripts/doctor.sh

set -u

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"

PASS=0
WARN=0
FAIL=0

ok()   { printf "\033[1;32m[PASS]\033[0m %s\n" "$*"; PASS=$((PASS + 1)); }
warn() { printf "\033[1;33m[WARN]\033[0m %s\n" "$*"; WARN=$((WARN + 1)); }
err()  { printf "\033[1;31m[FAIL]\033[0m %s\n" "$*"; FAIL=$((FAIL + 1)); }

echo "============================================================"
echo "  KhmerDub AI — System & Installation Diagnostics"
echo "============================================================"

echo "OS / Arch: $(uname -s) / $(uname -m)"

# 1. Docker & Compose
if command -v docker >/dev/null 2>&1; then
  ok "Docker CLI found ($(docker --version))"
else
  err "Docker CLI not found"
fi

if docker compose version >/dev/null 2>&1; then
  ok "Docker Compose v2 found ($(docker compose version --short 2>/dev/null || echo 'available'))"
else
  err "Docker Compose v2 not found"
fi

if docker info >/dev/null 2>&1; then
  ok "Docker daemon is running and accessible"
else
  err "Docker daemon is not running or permission denied"
fi

# 2. .env & ports
BACKEND_PORT="8000"
FRONTEND_PORT="5173"
VOXCPM_PORT="8002"
if [ -f "${ROOT_DIR}/.env" ]; then
  ok ".env configuration file exists"
  BACKEND_PORT="$(grep -E '^BACKEND_PORT=' "${ROOT_DIR}/.env" | tail -n 1 | cut -d= -f2 | tr -d '"\r' || echo 8000)"
  FRONTEND_PORT="$(grep -E '^FRONTEND_PORT=' "${ROOT_DIR}/.env" | tail -n 1 | cut -d= -f2 | tr -d '"\r' || echo 5173)"
  VOXCPM_PORT="$(grep -E '^VOXCPM_PORT=' "${ROOT_DIR}/.env" | tail -n 1 | cut -d= -f2 | tr -d '"\r' || echo 8002)"
  BACKEND_PORT="${BACKEND_PORT:-8000}"
  FRONTEND_PORT="${FRONTEND_PORT:-5173}"
  VOXCPM_PORT="${VOXCPM_PORT:-8002}"
else
  warn ".env file missing (run ./scripts/setup.sh or cp .env.example .env)"
fi

# 3. Disk space & storage permissions
AVAIL_KB="$(df -Pk "${ROOT_DIR}" | awk 'NR==2 {print $4}')"
AVAIL_GB="$((AVAIL_KB / 1024 / 1024))"
if [ "${AVAIL_GB}" -ge 10 ]; then
  ok "Disk space available: ~${AVAIL_GB} GB"
else
  warn "Low disk space: ~${AVAIL_GB} GB free (10+ GB recommended)"
fi

if [ -w "${ROOT_DIR}/data" ]; then
  ok "data/ directory is writable"
else
  err "data/ directory is missing or not writable"
fi

# 4. Containers & Service Endpoints
if docker compose ps --status running 2>/dev/null | grep -q backend; then
  ok "Backend container is running"
else
  warn "Backend container is not currently running (start with ./scripts/start.sh)"
fi

if docker compose ps --status running 2>/dev/null | grep -q frontend; then
  ok "Frontend container is running"
else
  warn "Frontend container is not currently running"
fi

HEALTH_JSON="$(curl -fsS "http://localhost:${BACKEND_PORT}/api/health" 2>/dev/null || true)"
if [ -n "${HEALTH_JSON}" ]; then
  ok "Backend /api/health reachable on port ${BACKEND_PORT}"
  if echo "${HEALTH_JSON}" | grep -q '"ffmpeg_available":true'; then
    ok "FFmpeg available inside backend container"
  else
    err "FFmpeg unavailable inside backend container"
  fi
  if echo "${HEALTH_JSON}" | grep -q '"audio_cleaning_env_ready":true'; then
    ok "Demucs audio-cleaning environment ready"
  else
    warn "Demucs audio-cleaning environment not detected"
  fi
  if echo "${HEALTH_JSON}" | grep -q '"demucs_model_cached":true'; then
    ok "Demucs checkpoint cached"
  else
    warn "Demucs checkpoint not yet downloaded (run ./scripts/download-models.sh --demucs)"
  fi
else
  warn "Backend API not reachable at http://localhost:${BACKEND_PORT}/api/health"
fi

if curl -fsS "http://localhost:${FRONTEND_PORT}" >/dev/null 2>&1; then
  ok "Frontend UI reachable at http://localhost:${FRONTEND_PORT}"
else
  warn "Frontend UI not reachable at http://localhost:${FRONTEND_PORT}"
fi

# 5. GPU & VoxCPM2 Voice Cloning Readiness
if command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi >/dev/null 2>&1; then
  GPU_INFO="$(nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader | head -n 1)"
  ok "NVIDIA GPU available: ${GPU_INFO}"
  if docker info --format '{{json .Runtimes}}' 2>/dev/null | grep -qi nvidia; then
    ok "NVIDIA Container Toolkit available for Docker GPU mode (compose.gpu.yaml)"
  else
    warn "NVIDIA Container Toolkit not installed (use host worker ./scripts/run_voxcpm_worker.sh or see docs/GPU_SETUP.md)"
  fi
else
  warn "No NVIDIA GPU detected (CPU mode supported; Custom Voice Cloning requires NVIDIA CUDA GPU)"
fi

if [ -f "${ROOT_DIR}/data/model_cache/voxcpm2/model.safetensors" ]; then
  ok "VoxCPM2 weights cached locally in data/model_cache/voxcpm2/"
else
  warn "VoxCPM2 weights not cached yet (optional; run ./scripts/download-models.sh --voxcpm)"
fi

VOX_HEALTH="$(curl -fsS "http://localhost:${VOXCPM_PORT}/health" 2>/dev/null || true)"
if [ -n "${VOX_HEALTH}" ]; then
  ok "VoxCPM2 GPU worker online at http://localhost:${VOXCPM_PORT}/health"
else
  warn "VoxCPM2 GPU worker offline on port ${VOXCPM_PORT} (optional; Edge Neural voices work without it)"
fi

echo "============================================================"
echo "  Summary: ${PASS} passed | ${WARN} warnings | ${FAIL} failures"
echo "============================================================"
if [ "${FAIL}" -gt 0 ]; then
  exit 1
fi
