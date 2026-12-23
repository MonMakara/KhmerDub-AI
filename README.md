# KhmerDub AI

**KhmerDub AI** is a Dockerized web platform for **automated English-to-Khmer video dubbing**, **speaker voice cloning**, and **bilingual (Khmer & English) Text-to-Speech Studio** built with FastAPI, React, Whisper, NLLB-200 / Cloud LLMs, Microsoft Edge Neural TTS, VoxCPM2, and FFmpeg.

---

## Key Features

- **5-Stage Dubbing Studio (`Media`, `Transcript`, `Translation`, `Voice`, `Export`)**:
  - **ASR Transcription**: Timestamped English speech recognition using `faster-whisper` (plus Khmer ASR support via fine-tuned Whisper CT2).
  - **Flexible AI Translation**: Free offline Meta NLLB-200 (`eng_Latn` → `khm_Khmr`), or optional Cloud AI credentials (Gemini, OpenAI, Anthropic Claude, DeepSeek, Groq, OpenRouter, Mistral, Ollama) encrypted locally in `data/.secrets/credentials.enc`.
  - **Speaker Detection & Multi-Speaker Voice Cloning**: Auto-detect speakers from uploaded videos, assign or clone distinct reference voices per speaker/segment, and speak in Khmer or English using **VoxCPM2**.
  - **Adaptive Conflict Speedup (Zero Word-Cutting / Zero Silent Truncation)**: Normal segments remain at natural speed (`1.0x`–`1.25x`), while only overflowing segments automatically accelerate using pitch-preserving chained FFmpeg `atempo` filters to fit exact video timestamps.
  - **Video Export, BGM Ducking & Khmer Subtitle Burn-In**: Remuxes synchronized dialogue onto MP4 with optional background music preservation, aspect ratio reframing (`9:16`, `1:1`, `16:9`), and bundled Khmer typography (`fonts/`).
- **Standalone Media Toolkit**:
  - **Text-to-Speech Studio**: Convert Khmer or **English** text into segmented speech and assembled `MP3` / `WAV` narration using Microsoft Edge voices or your **Custom Cloned Voices (`voxcpm`)**.
  - **Transcript-to-Audio**: Synthesize timestamped `.srt` / `.vtt` subtitles using global or per-segment system or cloned voices.
  - **Media Downloader, Audio/Video Converter, Whisper Transcriber, Subtitle Translator**.
- **Voice Studio**: Register and manage custom 48 kHz reference voice profiles with cryptographic speaker consent tracking.

---

## Tech Stack

- **Frontend**: React 18, Vite, TypeScript, Tailwind CSS
- **Backend**: Python 3.11, FastAPI, Pydantic v2, SQLAlchemy 2.0, SQLite (WAL)
- **Media & AI**: FFmpeg, `faster-whisper`, Meta `nllb-200-distilled-600M`, `edge-tts`, `VoxCPM2` (optional host GPU worker)
- **Containerization**: Docker & Docker Compose

---

## Installation & Quick Start

### Prerequisites

- **Git**
- **Docker Engine** & **Docker Compose v2** (`docker compose version`)
- **Optional (only for Custom Voice Cloning / VoxCPM2)**:
  - NVIDIA GPU (6 GB+ VRAM recommended) with CUDA drivers
  - Conda (`Miniconda` / `Miniforge` / `Anaconda`)

### Step 1: Clone the Repository

```bash
git clone https://github.com/MonMakara/KhmerDub-AI.git
cd KhmerDub-AI
```

### Step 2: Create Local Environment File

```bash
cp .env.example .env
```

> `.env` and `data/.secrets/` are excluded from Git (`.gitignore`). Default settings work out of the box without adding any API keys.

### Step 3: Start the Application (Docker)

```bash
docker compose up -d --build
```

Wait ~15–30 seconds on first startup for containers to become healthy. Verify health:

```bash
docker compose ps
curl -s http://localhost:8000/api/health
```

### Step 4: Open in Browser

- **Web App**: [http://localhost:5173](http://localhost:5173)
- **Backend API**: [http://localhost:8000](http://localhost:8000)
- **Swagger API Docs**: [http://localhost:8000/docs](http://localhost:8000/docs)

---

## Optional: Local GPU Voice Cloning Setup (VoxCPM2)

System voices (**Microsoft Edge Neural**: Piseth/Sreymom for Khmer, Aria/Guy for English) work immediately inside Docker with no GPU needed.

To enable **Custom Voice Cloning** (in both Video Dubbing and English/Khmer Text-to-Speech Studio), run the VoxCPM2 GPU worker on the host machine:

1. Create the isolated Conda environment on your host:
   ```bash
   conda create -n voxcpm-bench python=3.11 -y
   conda activate voxcpm-bench
   pip install voxcpm fastapi uvicorn psutil soundfile numpy torch
   ```

2. Ensure your `.env` matches the Docker host gateway URL (already set in `.env.example`):
   ```env
   VOXCPM_WORKER_ENABLED=true
   VOXCPM_WORKER_URL=http://host.docker.internal:8002
   ```

3. Start the GPU worker in a terminal:
   ```bash
   chmod +x scripts/run_voxcpm_worker.sh
   ./scripts/run_voxcpm_worker.sh
   ```

4. Check **Settings → System Status** in the Web UI — **Voice Cloning Worker** will switch to **Online**, and custom cloned voices will become selectable for Khmer & English synthesis.

---

## Optional: Cloud AI Translation Keys

All translation works offline out of the box using local **Meta NLLB-200** (`facebook/nllb-200-distilled-600M`, cached in Docker volume `khmerdub_model_cache`).

To use faster/higher-quality cloud translation (**Google Gemini**, **DeepSeek**, **Groq**, **OpenRouter**, **OpenAI**, **Anthropic Claude**):

1. Open [http://localhost:5173](http://localhost:5173) → **Settings → AI Translation & APIs**.
2. Paste your API key and click **Save Credentials** & **Test Connection**.
3. Keys are encrypted at rest inside `data/.secrets/credentials.enc` (never committed to Git).

---

## Development & Testing

All backend and frontend verification commands run inside Docker:

```bash
# View container status & logs
docker compose ps
docker compose logs -f backend

# Run full backend pytest suite inside Docker
docker compose exec -T backend pytest -v

# Run frontend TypeScript check and production build inside Docker
docker compose exec -T frontend sh -c "npm run typecheck && npm run build"

# Stop containers (preserves database & model cache)
docker compose down
```

---

## Project Structure

```text
KhmerDub-AI/
├── backend/
│   ├── app/
│   │   ├── api/            # FastAPI routes (projects, toolkit, voices, tts, settings)
│   │   ├── core/           # Config, storage boundaries, startup job recovery
│   │   ├── models/         # SQLAlchemy ORM models
│   │   ├── schemas/        # Pydantic request/response contracts
│   │   ├── services/       # Whisper ASR, NLLB/LLM translation, TTS, Dubbing & FFmpeg
│   │   └── workers/        # Background pipeline workers
│   ├── alembic/            # SQLite schema migrations
│   ├── tests/              # Pytest unit & integration tests
│   └── Dockerfile
├── frontend/
│   ├── src/                # React + Vite + TypeScript UI
│   └── Dockerfile
├── data/                   # Runtime media, SQLite DB, logs, encrypted keys (gitignored)
├── fonts/                  # Bundled Khmer fonts for subtitle burn-in
├── scripts/
│   └── run_voxcpm_worker.sh # Portable host launcher for VoxCPM2 GPU worker
├── docs/                   # Architecture, changelog, roadmap, development notes
├── compose.yaml            # Docker Compose service orchestration
├── compose.audio-cleaning.yaml # Optional Demucs BGM separation override
├── .env.example            # Safe template environment file
├── AGENTS.md               # Repository engineering rules
└── README.md
```

---

## Troubleshooting

- **First run takes longer**: On first transcription or offline translation, `faster-whisper` and Meta `nllb-200-distilled-600M` download weights once into the persistent Docker volume `khmerdub_model_cache`. Subsequent runs are fast.
- **Database setup**: SQLite (`/app/data/khmerdub.db`) and required tables/folders initialize automatically when the `backend` container starts (`init_db()`). No manual migration step is needed on a fresh clone.
- **Custom Voice Cloning shows `Offline`**: Make sure your GPU worker is running on the host via `./scripts/run_voxcpm_worker.sh` on port `8002` and `VOXCPM_WORKER_URL=http://host.docker.internal:8002` is set in `.env`. System voices (Edge Neural Khmer & English) work without the GPU worker.
- **Audio/Demucs BGM separation image (optional)**:
  ```bash
  docker compose -f compose.yaml -f compose.audio-cleaning.yaml up -d --build
  ```

---

## Further Documentation

- [System Architecture](docs/ARCHITECTURE.md)
- [Development Guide](docs/DEVELOPMENT.md)
- [Project Roadmap](docs/ROADMAP.md)
- [Changelog](docs/CHANGELOG.md)
- [AI Agent Rules](AGENTS.md)

