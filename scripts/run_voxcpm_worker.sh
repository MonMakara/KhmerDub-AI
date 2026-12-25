#!/usr/bin/env bash
# KhmerDub AI — Launch VoxCPM2 GPU Inference Worker
# Runs in the isolated 'voxcpm-bench' conda environment on port 8002.

set -euo pipefail

WORKSPACE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORKER_SCRIPT="${WORKSPACE_DIR}/backend/app/services/voice/worker.py"

resolve_python_bin() {
    if [ -n "${VOXCPM_PYTHON_BIN:-}" ] && [ -x "${VOXCPM_PYTHON_BIN}" ]; then
        echo "${VOXCPM_PYTHON_BIN}"
        return 0
    fi

    if command -v conda >/dev/null 2>&1; then
        local conda_base
        conda_base="$(conda info --base 2>/dev/null || true)"
        if [ -n "${conda_base}" ] && [ -x "${conda_base}/envs/voxcpm-bench/bin/python" ]; then
            echo "${conda_base}/envs/voxcpm-bench/bin/python"
            return 0
        fi
    fi

    local candidate
    for candidate in \
        "${HOME}/miniconda3/envs/voxcpm-bench/bin/python" \
        "${HOME}/miniforge3/envs/voxcpm-bench/bin/python" \
        "${HOME}/anaconda3/envs/voxcpm-bench/bin/python" \
        "/opt/conda/envs/voxcpm-bench/bin/python"; do
        if [ -x "${candidate}" ]; then
            echo "${candidate}"
            return 0
        fi
    done

    return 1
}

if ! PYTHON_BIN="$(resolve_python_bin)"; then
    echo "[ERROR] Conda environment 'voxcpm-bench' Python not found."
    echo "Create it with:"
    echo "  conda create -n voxcpm-bench python=3.11 -y && conda activate voxcpm-bench && pip install voxcpm"
    echo "Or set VOXCPM_PYTHON_BIN=/path/to/voxcpm-bench/bin/python"
    exit 1
fi

# Load VOXCPM_* overrides from workspace .env if present (without overriding explicit env vars)
if [ -f "${WORKSPACE_DIR}/.env" ]; then
    while IFS='=' read -r key value; do
        case "${key}" in
            VOXCPM_PORT|VOXCPM_HOST|VOXCPM_INTERNAL_SECRET|VOXCPM_MODEL_ID|VOXCPM_AUTO_DOWNLOAD)
                value="${value%\"}"
                value="${value#\"}"
                value="${value%\'}"
                value="${value#\'}"
                if [ -z "${!key:-}" ]; then
                    export "${key}=${value}"
                fi
                ;;
        esac
    done < <(grep -E '^VOXCPM_[A-Z0-9_]+=' "${WORKSPACE_DIR}/.env" || true)
fi

export PYTHONPATH="${WORKSPACE_DIR}:${WORKSPACE_DIR}/backend:${PYTHONPATH:-}"
export PYTORCH_CUDA_ALLOC_CONF="${PYTORCH_CUDA_ALLOC_CONF:-expandable_segments:True}"
export VOXCPM_PORT="${VOXCPM_PORT:-8002}"
export VOXCPM_HOST="${VOXCPM_HOST:-0.0.0.0}"
export VOXCPM_INTERNAL_SECRET="${VOXCPM_INTERNAL_SECRET:-khmerdub-voxcpm-internal-auth-token-2026}"

echo "=========================================================="
echo " Starting KhmerDub AI VoxCPM2 GPU Inference Worker"
echo " Workspace: ${WORKSPACE_DIR}"
echo " Port:      ${VOXCPM_PORT}"
echo " Python:    ${PYTHON_BIN}"
echo "=========================================================="

exec "${PYTHON_BIN}" "${WORKER_SCRIPT}"
