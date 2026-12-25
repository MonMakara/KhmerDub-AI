# KhmerDub AI

**KhmerDub AI** is a Docker-first, local-first web platform for **automated English-to-Khmer video dubbing**, **speaker voice cloning (VoxCPM2)**, **Khmer subtitle authoring & burn-in**, and **standalone bilingual (Khmer & English) media tooling**.

---

## Quick Start (Recommended: Docker Compose)

You do **not** need to install Python, Node.js, or FFmpeg on your host machine — Docker manages all core dependencies.

### Linux / macOS / WSL2

```bash
git clone https://github.com/MonMakara/KhmerDub-AI.git
cd KhmerDub-AI
./scripts/setup.sh
```

### Windows (PowerShell + Docker Desktop)

```powershell
git clone https://github.com/MonMakara/KhmerDub-AI.git
cd KhmerDub-AI
.\scripts\setup.ps1
```

### Manual Docker Compose (All Platforms)

```bash
cp .env.example .env
docker compose up -d --build
```

Once healthy (~15–30s on first start), open:

- **Web App**: http://localhost:5173
- **Backend API**: http://localhost:8000
- **Interactive API Docs (Swagger)**: http://localhost:8000/docs

---

## Key Features

- **5-Stage Dubbing Studio (`Media`, `Transcript`, `Translation`, `Voice`, `Export`)**:
  - **Video Upload & Audio Extraction**: Validates MP4/MOV uploads (up to 500 MB) with FFprobe and extracts 16 kHz mono WAV.
  - **ASR Transcription**: Timestamped English speech recognition via `faster-whisper` with VAD and sentence-aware segmentation.
  - **Flexible AI Translation**: Free offline Meta `nllb-200-distilled-600M` (`eng_Latn` → `khm_Khmr`) with Khmer orthography formatting & glossary alignment, or optional Cloud LLMs (Gemini, OpenAI, Claude, DeepSeek, Groq, OpenRouter, Ollama) encrypted at rest in `data/.secrets/credentials.enc`.
  - **Multi-Speaker & Voice Cloning**: Built-in Microsoft Edge Neural voices (Khmer Piseth/Sreymom, English Aria/Guy) plus optional custom speaker cloning with **VoxCPM2** (Khmer & English, 48 kHz).
  - **Adaptive Timing & Video Export**: Pitch-preserving `atempo` timing adjustment without silent word truncation, optional BGM ducking, aspect ratio reframing (`16:9`, `9:16`, `1:1`), and Khmer subtitle burn-in (`fonts/`).
- **Standalone Media Toolkit**: Text-to-Speech Studio, Transcript-to-Audio, Audio Cleaning & Separation (Demucs), Video & Audio Trimmers, Media Downloader, Whisper Transcriber, and Transcript-to-Text.
- **Voice Studio**: Manage custom reference voice profiles with explicit speaker consent metadata.

---

## Technology Stack & Architecture

- **Frontend**: React 18, Vite 5, TypeScript (strict), Tailwind CSS 3 (`frontend/`, port `5173`)
- **Backend**: Python 3.11, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic, SQLite WAL (`backend/`, port `8000`)
- **Media & AI**: FFmpeg/FFprobe, `faster-whisper`, Meta `nllb-200-distilled-600M`, `edge-tts`, Demucs 4, optional **VoxCPM2** (`openbmb/VoxCPM2`, port `8002`)

```text
Browser (localhost:5173)
   │
   ▼ HTTP/REST
Frontend Container (Vite + React, :5173) ──► Backend Container (FastAPI + FFmpeg + Whisper + NLLB + Demucs, :8000)
                                                 │                     │
                                                 │                     └──► Optional VoxCPM2 GPU Worker (:8002)
                                                 ▼                          (Docker GPU `compose.gpu.yaml` or Host Conda)
                                       Persistent Storage
                                       ├── ./data/ (SQLite DB, uploads, projects, voice profiles, logs)
                                       └── Docker volume `khmerdub_model_cache` (Whisper, NLLB, Demucs)
```

---

## System Requirements & Supported Platforms

| Tier | CPU | RAM | GPU / VRAM | Free Disk |
| --- | --- | --- | --- | --- |
| **Minimum (CPU Mode)** | 4-core x86_64/ARM64 | 8 GB (16 GB recommended) | None required | 10 GB+ |
| **Recommended (with VoxCPM2 Voice Cloning)** | 8-core | 16 GB+ | NVIDIA CUDA GPU, 8 GB+ VRAM (6 GB min) | 20 GB+ |

| Platform | CPU Docker Mode | NVIDIA GPU Mode (VoxCPM2) | Verification Status |
| --- | --- | --- | --- |
| **Ubuntu Linux (x86_64)** | Supported | Supported (Host Conda or Docker GPU) | **Tested & Verified** (Ubuntu + RTX 4060 8 GB) |
| **Windows 10/11 (Docker Desktop + WSL2)** | Supported | Supported via WSL2 + NVIDIA GPU | Provided (`setup.ps1`, `compose.yaml`); **Untested in this audit** |
| **macOS (Apple Silicon / Intel Docker Desktop)** | Supported | Not supported (VoxCPM2 worker requires CUDA) | Provided (`setup.sh`, `compose.yaml`); **Untested in this audit** |

---

## CPU vs. GPU Setup

### CPU Mode (Default — No GPU Required)
Runs Whisper (`int8`), offline Meta NLLB-200, Demucs audio cleaning, and Microsoft Edge Neural voices entirely inside Docker:
```bash
./scripts/setup.sh
```

### NVIDIA GPU Mode (Optional — Enables VoxCPM2 Custom Voice Cloning)
Two options are supported (details in [docs/GPU_SETUP.md](docs/GPU_SETUP.md)):

1. **Docker GPU Mode** (requires `nvidia-container-toolkit`):
   ```bash
   ./scripts/setup.sh --gpu
   # or directly:
   docker compose -f compose.yaml -f compose.gpu.yaml up -d --build
   ```
2. **Host Conda GPU Worker** (verified live on Ubuntu + RTX 4060 without needing NVIDIA Container Toolkit):
   ```bash
   conda create -n voxcpm-bench python=3.11 -y
   conda activate voxcpm-bench
   pip install voxcpm fastapi uvicorn psutil soundfile numpy torch huggingface-hub
   ./scripts/run_voxcpm_worker.sh
   ```

---

## AI Models & Pre-Downloading

Models download automatically on first use and persist across container restarts (never bundled into Git or Docker images). To pre-download models ahead of time:

```bash
# Core models (Whisper + Meta NLLB-200 + Demucs)
./scripts/download-models.sh

# Include optional VoxCPM2 (~4.8 GB)
./scripts/download-models.sh --all
```

See [docs/MODEL_MANAGEMENT.md](docs/MODEL_MANAGEMENT.md) for model sources, download sizes, storage locations, and licenses.

---

## Common Management Commands

```bash
# Start / Stop (stopping preserves database, media, and cached models)
./scripts/start.sh               # or: docker compose up -d
./scripts/stop.sh                # or: docker compose down

# Start / Stop with Docker GPU override
./scripts/start.sh --gpu         # or: docker compose -f compose.yaml -f compose.gpu.yaml up -d
./scripts/stop.sh --gpu

# Diagnostics & Health
./scripts/doctor.sh              # Windows: .\scripts\doctor.ps1
docker compose ps
docker compose logs -f backend

# Restart / Rebuild / Update
docker compose restart
docker compose up -d --build
./scripts/update.sh

# Complete Uninstall (PERMANENTLY deletes containers, images, and cached model volume; data/ stays unless removed manually)
docker compose down --rmi local -v
```

---

## Testing & Verification

All tests run inside Docker:

```bash
# Full backend pytest suite
docker compose exec -T backend pytest -v

# Frontend TypeScript check & production build
docker compose exec -T frontend sh -c "npm run typecheck && npm run build"

# Check Alembic migration head
docker compose exec -T backend alembic heads
```

---

## Project Structure

```text
KhmerDub-AI/
├── backend/              # FastAPI API, SQLAlchemy models, AI/FFmpeg services, Alembic, pytest suite
├── frontend/             # React + Vite + TypeScript UI
├── docker/               # Additional Dockerfiles (voxcpm.Dockerfile)
├── scripts/              # Automated setup, doctor, start/stop/update, model downloader & GPU worker
├── fonts/                # Bundled Khmer fonts for subtitle burn-in
├── data/                 # Persistent runtime storage: SQLite DB, uploads, projects, voices, logs (gitignored)
├── docs/                 # Detailed installation, GPU, model, config, API, architecture & troubleshooting guides
├── .github/              # GitHub Actions CI workflow, issue & PR templates
├── compose.yaml          # Default cross-platform Docker Compose stack
├── compose.gpu.yaml      # Optional NVIDIA GPU Docker Compose override (VoxCPM2 service)
├── .env.example          # Documented environment variable template
├── CONTRIBUTING.md       # Contributor guidelines
├── SECURITY.md           # Threat model & vulnerability reporting
└── README.md
```

---

## Privacy, Security & Known Limitations

- **Local-First Processing**: Video/audio processing, Whisper ASR, offline NLLB-200 translation, Demucs separation, and VoxCPM2 cloning run locally on your machine.
- **External Services Used When Enabled**: Microsoft Edge Neural TTS (`edge-tts`) calls Microsoft's online speech endpoints; optional Cloud LLM translation sends segment text to whichever provider you configure in Settings; Hugging Face is contacted only when downloading uncached model weights.
- **Single-User Local Threat Model**: Do not expose ports `8000`, `5173`, or `8002` directly to the public internet without an authenticated reverse proxy. See [SECURITY.md](SECURITY.md).
- **Third-Party Model Licenses**:
  - **Meta NLLB-200** (`facebook/nllb-200-distilled-600M`): **CC BY-NC 4.0** (non-commercial). Use a Cloud LLM provider for commercial translation.
  - **OpenBMB VoxCPM2** (`openbmb/VoxCPM2`), **Faster-Whisper / OpenAI Whisper**, and **Meta Demucs** remain subject to their respective upstream licenses and attribution terms. Model weights are not redistributed in this repository.

---

## Detailed Documentation

- [Installation Guide (Linux, Windows, macOS)](docs/INSTALLATION.md)
- [GPU & VoxCPM2 Setup](docs/GPU_SETUP.md)
- [AI Model Management & Licenses](docs/MODEL_MANAGEMENT.md)
- [Environment Configuration Reference](docs/CONFIGURATION.md)
- [Troubleshooting Guide](docs/TROUBLESHOOTING.md)
- [API Reference Overview](docs/API.md)
- [System Architecture](docs/ARCHITECTURE.md)
- [Development Guide](docs/DEVELOPMENT.md)
- [Contributing Guide](CONTRIBUTING.md)
- [Security Policy](SECURITY.md)

---

## License

No open-source license file (`LICENSE`) has been selected yet for the KhmerDub AI application source code. Please check with the repository maintainer before redistributing or deploying commercially.
