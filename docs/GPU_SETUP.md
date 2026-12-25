# GPU & VoxCPM2 Voice Cloning Setup

System voices (**Microsoft Edge Neural**) work immediately in CPU mode with no GPU. An **NVIDIA CUDA GPU** (6 GB minimum VRAM, **8 GB+ VRAM recommended**) is only required for **Custom Voice Cloning** powered by **VoxCPM2** (`openbmb/VoxCPM2`).

> **Hardware Compatibility Note**: VoxCPM2 requires NVIDIA CUDA (`torch.cuda.is_available()`). AMD ROCm and Apple Silicon MPS are **not** currently supported by the VoxCPM2 worker.

---

## Option A: Docker GPU Mode (`compose.gpu.yaml`)

Best if you want zero Conda/Python installation on your host machine.

### Prerequisites
- NVIDIA GPU with up-to-date CUDA driver (`nvidia-smi` works on host)
- **NVIDIA Container Toolkit** installed and configured for Docker (`docker info` lists the `nvidia` runtime)

### Start in Docker GPU Mode
```bash
./scripts/setup.sh --gpu
# or directly:
docker compose -f compose.yaml -f compose.gpu.yaml up -d --build
```

In this mode:
- Docker builds and runs the `voxcpm` container (`docker/voxcpm.Dockerfile`) on port `8002`.
- `backend` automatically connects to `http://voxcpm:8002` over the internal Docker network.
- If `data/model_cache/voxcpm2/` is empty, VoxCPM2 downloads `openbmb/VoxCPM2` (~4.8 GB) automatically on first load (or pre-download with `./scripts/download-models.sh --voxcpm`).

> **Verification Status**: `compose.gpu.yaml` configuration is validated (`docker compose -f compose.yaml -f compose.gpu.yaml config`), while live container GPU runtime execution was not executed on this audit host because `nvidia-container-toolkit` is not installed here.

---

## Option B: Host Conda GPU Worker (Verified Live on Ubuntu + RTX 4060 8 GB)

Use this option if you have an NVIDIA GPU on Linux/WSL2 without NVIDIA Container Toolkit installed.

### 1. Create the isolated Conda environment
```bash
conda create -n voxcpm-bench python=3.11 -y
conda activate voxcpm-bench
pip install voxcpm fastapi uvicorn psutil soundfile numpy torch huggingface-hub
```

> **PyTorch Compatibility**: PyTorch `2.16+` removed `torch.jit.script`, which `voxcpm-2.0.3` uses in `AudioVAE`. `backend/app/services/voice/worker.py` includes a backward-compatible `torch.jit.script` shim so both PyTorch `2.5–2.15` and `2.16+` load and synthesize cleanly on CUDA.

### 2. Verify `.env` points to the host gateway
```env
VOXCPM_WORKER_ENABLED=true
VOXCPM_WORKER_URL=http://host.docker.internal:8002
```

### 3. Launch the GPU worker
```bash
chmod +x scripts/run_voxcpm_worker.sh
./scripts/run_voxcpm_worker.sh
```

`run_voxcpm_worker.sh` automatically reads `VOXCPM_PORT`, `VOXCPM_INTERNAL_SECRET`, `VOXCPM_MODEL_ID`, and `VOXCPM_AUTO_DOWNLOAD` from `.env`.

### 4. Verify GPU Worker Readiness
```bash
curl -s http://localhost:8002/health
curl -s http://localhost:8000/api/voices | grep cloning_engine_status
```

You should see `"status":"online"`, `"device":"cuda"`, and `"cloning_engine_status":"Online (VoxCPM2 — <Your GPU>)"`.

### Observed Performance (RTX 4060 Laptop GPU, 8 GB VRAM)
- Model load time: ~12.6 seconds (`bfloat16`, ~4.95 GB VRAM at rest)
- Synthesis peak VRAM: ~5.33–5.52 GB
- Close other heavy GPU applications if free VRAM drops below 4.0 GB before initial model load.
