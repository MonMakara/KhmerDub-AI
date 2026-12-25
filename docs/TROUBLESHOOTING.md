# Troubleshooting Guide

Start every troubleshooting session with the built-in diagnostic script:

```bash
./scripts/doctor.sh      # Linux / macOS / WSL2
.\scripts\doctor.ps1     # Windows PowerShell
```

---

## 1. Docker & Container Issues

### Docker command not found / daemon not running / permission denied
- **Symptoms**: `docker: command not found`, `Cannot connect to the Docker daemon`, or `permission denied while trying to connect to /var/run/docker.sock`.
- **Causes**: Docker Desktop/Engine is stopped, not installed, or Linux user is not in the `docker` group.
- **Diagnostics**: `docker --version && docker compose version && docker info`
- **Solution**:
  - Start Docker Desktop (Windows/macOS) or `sudo systemctl start docker` (Linux).
  - On Linux, grant non-root access: `sudo usermod -aG docker "$USER"` and re-login.

### Docker build fails with network timeout or DNS error
- **Symptoms**: `read: connection timed out` or `lookup registry-1.docker.io: server misbehaving` during `docker compose up -d --build`.
- **Causes**: Parallel pulling of `python:3.11-slim` and `node:20-alpine` on slow/unstable networks.
- **Solution**: Pull base images sequentially, then rebuild:
  ```bash
  docker pull node:20-alpine
  docker pull python:3.11-slim
  docker compose up -d --build
  ```

### Port already in use (`8000`, `5173`, or `8002`)
- **Symptoms**: `Bind for 0.0.0.0:8000 failed: port is already allocated`.
- **Diagnostics**: `ss -tulpn | grep -E '8000|5173|8002'`
- **Solution**: Stop the conflicting service or override `BACKEND_PORT` / `FRONTEND_PORT` / `CORS_ORIGINS` in `.env` and run `docker compose up -d`.

### Backend or Frontend container fails to start / unhealthy
- **Diagnostics**:
  ```bash
  docker compose ps
  docker compose logs --tail=100 backend
  docker compose logs --tail=100 frontend
  ```
- **Solution**: Verify `.env` exists (`cp .env.example .env`) and `data/` is writable, then run `docker compose up -d --build`.

---

## 2. GPU, CUDA, PyTorch & VoxCPM2 Issues

### Voice Cloning Worker shows `Offline`
- **Symptoms**: Settings → System Status or Voice Studio shows `Offline (VoxCPM2 Worker Unavailable)`.
- **Causes**: Optional GPU worker is not running, port `8002` is blocked, or `VOXCPM_WORKER_URL` is misconfigured.
- **Diagnostics**:
  ```bash
  curl -s http://localhost:8002/health
  curl -s http://localhost:8000/api/voices | grep cloning_engine_status
  ```
- **Solution**:
  - Host Conda mode: run `./scripts/run_voxcpm_worker.sh` and confirm `VOXCPM_WORKER_URL=http://host.docker.internal:8002` in `.env`.
  - Docker GPU mode: start via `docker compose -f compose.yaml -f compose.gpu.yaml up -d --build`.
  - Remember: Microsoft Edge Neural system voices work even while VoxCPM2 is offline.

### `CUDA is not available` or GPU not detected in Docker
- **Symptoms**: `nvidia-smi` fails or Docker reports `could not select device driver "nvidia"`.
- **Diagnostics**: `nvidia-smi` and `docker info --format '{{json .Runtimes}}'`
- **Solution**:
  - Update NVIDIA host drivers if `nvidia-smi` fails.
  - Install `nvidia-container-toolkit` for `compose.gpu.yaml`, **or** use the host Conda worker (`./scripts/run_voxcpm_worker.sh`) which requires only host CUDA drivers (see [GPU_SETUP.md](GPU_SETUP.md)).

### `module 'torch.jit' has no attribute 'script'`
- **Cause**: Newer PyTorch (`2.16+`) removed `torch.jit.script` while `voxcpm-2.0.3` decorates `snake()` with `@torch.jit.script`.
- **Solution**: Already handled automatically by the compatibility shim in `backend/app/services/voice/worker.py`. Pull latest code and restart `./scripts/run_voxcpm_worker.sh`.

### `Insufficient free VRAM (< 4.0 GB)` or `HTTP 507 GPU Out of Memory`
- **Cause**: VoxCPM2 requires ~4.95 GB VRAM at rest and ~5.5 GB peak during inference.
- **Solution**: Close other GPU applications (browsers with WebGL, Jupyter kernels, games), or switch the segment/project voice to Microsoft Edge Neural TTS (`km-KH-PisethNeural` / `km-KH-SreymomNeural`).

---

## 3. Models, Storage & Media Processing Issues

### Model download failure or slow first run
- **Symptoms**: First transcription/translation takes minutes or fails when offline.
- **Solution**: Pre-download while online with `./scripts/download-models.sh` (or `--all` for VoxCPM2). Weights are cached persistently in `khmerdub_model_cache` and `data/model_cache/voxcpm2/`.

### Out of disk space / large pip cache after setup
- **Diagnostics**: `df -h` and `docker system df`
- **Solution**:
  - Clean unused pip wheel cache (if using host Conda): `rm -rf ~/.cache/pip`
  - Clean unused Docker build cache: `docker builder prune -f`
  - Delete finished projects via **Web UI → Projects → `...` → Delete Project** or **Settings → Storage**.

### FFmpeg / Audio / Video Export failure
- **Symptoms**: Upload rejected as corrupted, missing audio track, or export blocked with `TimingConflictError`.
- **Diagnostics**: `docker compose logs --tail=100 backend`
- **Solution**:
  - Ensure uploaded video has an audible audio stream and is under `MAX_UPLOAD_SIZE_MB` (default 500 MB).
  - For timing conflicts in strict mode, shorten the flagged Khmer segment(s) or switch export overflow mode to **Smart Overlap & Fade**.
  - For file permission errors on Linux bind mounts (`data/`), check ownership with `ls -la data/`.
