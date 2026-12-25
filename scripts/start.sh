#!/usr/bin/env bash
# Start KhmerDub AI Docker services (CPU default, or --gpu for Dockerized VoxCPM2)
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"

if [ ! -f ".env" ]; then
  echo "[INFO] .env not found; creating from .env.example..."
  cp .env.example .env
fi

if [ "${1:-}" = "--gpu" ]; then
  docker compose -f compose.yaml -f compose.gpu.yaml up -d
else
  docker compose up -d
fi

docker compose ps
