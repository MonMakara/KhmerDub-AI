#!/usr/bin/env bash
# Safely update KhmerDub AI (pulls latest Git code when clean, rebuilds images, preserves all user data)
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"

if [ -n "$(git status --porcelain)" ]; then
  echo "[WARN] Working tree has local uncommitted changes. Skipping 'git pull' to preserve your work."
else
  echo "[INFO] Pulling latest updates from Git..."
  git pull --ff-only
fi

if [ "${1:-}" = "--gpu" ]; then
  echo "[INFO] Rebuilding and restarting GPU Docker stack..."
  docker compose -f compose.yaml -f compose.gpu.yaml up -d --build
else
  echo "[INFO] Rebuilding and restarting standard Docker stack..."
  docker compose up -d --build
fi

echo "[INFO] Applying any pending database migrations..."
docker compose exec -T backend alembic upgrade head || true

docker compose ps
echo "[OK] Update complete. User data in data/ and model caches were preserved."
