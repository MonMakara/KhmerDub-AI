#!/usr/bin/env bash
# Stop KhmerDub AI Docker services safely (preserves data/ database, media, and model caches)
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"

if [ "${1:-}" = "--gpu" ]; then
  docker compose -f compose.yaml -f compose.gpu.yaml down
else
  docker compose down
fi

echo "[OK] Services stopped. Persistent data in data/ and model cache volume were preserved."
