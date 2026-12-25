# KhmerDub AI — Project Organization, Installation Automation, Audit & GitHub Readiness Report

**Audit Date**: 2026-12-25  
**Repository**: `KhmerDub-AI` (`main` @ `b25938c` + audit & installation automation updates)  
**Test Host**: Ubuntu Linux (`x86_64`), Docker Engine `29.10.2`, Docker Compose `v5.8.1`, NVIDIA GeForce RTX 4060 Laptop GPU (`8188 MiB`, driver `620.73.04`, no `nvidia-container-toolkit`)

---

## 1. Project Overview

- **Architecture**: Modular monolith orchestrated by Docker Compose (`compose.yaml`) separating a React/Vite/TypeScript SPA (`frontend/`, port `5173`) from a FastAPI/SQLAlchemy/SQLite/FFmpeg API & AI service (`backend/`, port `8000`), plus an optional CUDA **VoxCPM2** voice-cloning inference worker (`backend/app/services/voice/worker.py`, port `8002`) runnable either via Docker GPU override (`compose.gpu.yaml`) or host Conda (`./scripts/run_voxcpm_worker.sh`).
- **Technology Stack**:
  - Frontend: React 18, Vite 5, TypeScript (strict), Tailwind CSS 3, Lucide icons
  - Backend: Python 3.11, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic, SQLite (WAL)
  - Media & AI: FFmpeg/FFprobe, `faster-whisper`, Meta `facebook/nllb-200-distilled-600M`, Cloud LLM adapters (Gemini, OpenAI, Claude, DeepSeek, Groq, OpenRouter, Ollama), Microsoft Edge Neural TTS (`edge-tts`), Demucs 4, OpenBMB `VoxCPM2`
- **Application Features**: 5-stage Dubbing Studio (`Media`, `Transcript`, `Translation`, `Voice`, `Export`), Voice Studio (custom speaker profiles + consent tracking), Subtitle authoring & burn-in, and Standalone Media Toolkit (TTS Studio, Transcript-to-Audio, Audio Cleaning/Demucs, Video/Audio Trimmers, Media Downloader, Whisper Transcriber, Transcript-to-Text).
- **AI Models**: Cached persistently outside Git and Docker images (`khmerdub_model_cache` Docker volume for Whisper/NLLB/Demucs; `./data/model_cache/voxcpm2/` for optional VoxCPM2).

---

## 2. Project Organization

### Previous Structure Gaps
- No automated setup, diagnostics, lifecycle, or model pre-download scripts (`scripts/` held only `run_voxcpm_worker.sh` and a hardcoded screenshot script).
- No Docker GPU override (`compose.gpu.yaml`) or dedicated VoxCPM2 Dockerfile (`docker/voxcpm.Dockerfile`).
- `compose.yaml` used hardcoded `container_name:` (blocking parallel/fresh-clone runs), fixed ports (`8000`/`5173`), and Linux-only `/etc/localtime` & `/etc/timezone` bind mounts (failing on Windows/macOS).
- Missing `.dockerignore` files, `backend/pytest.ini`, `frontend/package-lock.json`, `.github/` CI & templates, `CONTRIBUTING.md`, `SECURITY.md`, and focused `docs/` guides (`INSTALLATION.md`, `GPU_SETUP.md`, `MODEL_MANAGEMENT.md`, `CONFIGURATION.md`, `TROUBLESHOOTING.md`, `API.md`).

### Updated Structure
```text
KhmerDub-AI/
├── backend/              # FastAPI app, SQLAlchemy models, AI/FFmpeg services, Alembic, pytest.ini, .dockerignore, tests/
├── frontend/             # React + Vite + TS app, package-lock.json, .dockerignore
├── docker/               # voxcpm.Dockerfile (Dockerized CUDA VoxCPM2 worker)
├── scripts/              # setup.sh, setup.ps1, doctor.sh, doctor.ps1, start.sh, stop.sh, update.sh, download-models.sh, run_voxcpm_worker.sh
├── fonts/                # Bundled Khmer typography
├── data/                 # Gitignored persistent SQLite DB, media, voice profiles, logs, encrypted secrets, voxcpm2 cache
├── docs/                 # INSTALLATION.md, GPU_SETUP.md, MODEL_MANAGEMENT.md, CONFIGURATION.md, TROUBLESHOOTING.md, API.md, ARCHITECTURE.md, DEVELOPMENT.md, ROADMAP.md, CHANGELOG.md
├── .github/              # workflows/ci.yml, ISSUE_TEMPLATE/, PULL_REQUEST_TEMPLATE.md
├── compose.yaml          # Cross-platform default Docker Compose stack
├── compose.gpu.yaml      # Optional NVIDIA GPU Docker Compose override
├── compose.audio-cleaning.yaml
├── .env.example
├── .gitignore
├── .dockerignore
├── CONTRIBUTING.md
├── SECURITY.md
├── PROJECT_AUDIT_REPORT.md
└── README.md
```

### Reasons for Changes
Preserved the existing modular monolith layout (`backend/`, `frontend/`, `data/`, `fonts/`, `docs/`) without breaking any imports or tests, while eliminating cross-platform Docker blockers, adding turnkey installation/diagnostic automation, and organizing GPU containerization under `docker/` + `compose.gpu.yaml`.

---

## 3. Installation Improvements

- **Automated Idempotent Setup (`scripts/setup.sh`, `scripts/setup.ps1`)**: Detects OS/Docker/Compose/daemon/disk/GPU, creates `data/` folders, generates `.env` with a unique random `VOXCPM_INTERNAL_SECRET` only when missing (never overwrites existing `.env`), builds/starts containers, waits for backend `/api/health` and frontend HTTP 200, and displays exact URLs.
- **Diagnostics & Lifecycle (`scripts/doctor.sh`, `doctor.ps1`, `start.sh`, `stop.sh`, `update.sh`)**: Checks Docker, ports, disk space, container health, FFmpeg, model cache status, NVIDIA GPU/runtime, and VoxCPM2 availability with clear `[PASS]`/`[WARN]`/`[FAIL]` summaries.
- **Docker Improvements**:
  - Cross-platform `compose.yaml` (removed Linux-only `/etc/localtime`/`/etc/timezone` mounts, parameterized `BACKEND_PORT`/`FRONTEND_PORT`/`TIMEZONE`/`MODEL_CACHE_VOLUME_NAME`, removed hardcoded `container_name:`, added `frontend` healthcheck & `stop_grace_period`).
  - Added `compose.gpu.yaml` + `docker/voxcpm.Dockerfile` using container-to-container networking (`VOXCPM_WORKER_URL=http://voxcpm:8002`).
  - Hardened `backend/Dockerfile` (`--extra-index-url https://download.pytorch.org/whl/cpu` to prevent accidental 2.5 GB CUDA wheel replacement) and `frontend/Dockerfile` (`npm ci --fetch-retries=5 ...` using `package-lock.json`).
  - Added root, backend, and frontend `.dockerignore` files (cut backend build context from 9.9 MB → 3.5 MB and frontend from 4.5 MB → 2.4 MB).
- **AI Model Management (`scripts/download-models.sh` & `worker.py`)**:
  - Idempotent pre-downloader supporting `--whisper`, `--nllb`, `--demucs` (SHA-256 verified), `--voxcpm`, and `--all`.
  - Added automatic Hugging Face download (`VOXCPM_AUTO_DOWNLOAD=true`) in `worker.py` when `data/model_cache/voxcpm2/` is empty on a fresh clone, plus `model_cached` / `audio_cleaning_env_ready` / `demucs_model_cached` readiness flags in `/health` and `/api/health`.
  - Updated `run_voxcpm_worker.sh` to automatically read `VOXCPM_*` overrides from `.env`.
- **Dependency Management**: Added missing direct Python imports (`numpy`, `aiohttp`, `anyio`) to `backend/requirements.txt`; generated `frontend/package-lock.json` for reproducible `npm ci` builds.

---

## 4. Problems and Solutions

| Problem | Severity | Root Cause | Solution | Status |
| --- | --- | --- | --- | --- |
| Arbitrary file overwrite (Path Traversal → RCE under `--reload`) in Transcript-to-Text | **Critical** | Unsanitized `request.filename` written via `input_dir / source_filename` (`toolkit.py`) | Basename + safe regex sanitization + `is_relative_to()` check | **Fixed** |
| Arbitrary file read/copy via `cached_upload_path` in Trimmer | **Critical** | No containment in `/trimmer/trim`; broken `or c_path.is_file()` in `/trimmer/thumbnails` | Strict containment inside `TEMP_DIR/trimmer_uploads` + symlink rejection | **Fixed** |
| VoxCPM2 worker `WORKSPACE_ROOT` overwrite, timing attack, PyTorch 2.16 crash, missing weights on fresh clone | **Critical** | `resolve_path` allowed repo root & `.secrets`/`khmerdub.db`; `!=` token compare; `torch.jit.script` removed in PyTorch 2.16; no auto-download | Restricted `resolve_path` to `DATA_DIR` (blocking `.secrets`/`khmerdub.db`/symlinks), `hmac.compare_digest`, backward-compatible `torch.jit.script` shim, `VOXCPM_AUTO_DOWNLOAD` | **Fixed** |
| Silent API key deletion when editing model or Base URL in Settings | **Critical** | Empty `api_key: ""` triggered `remove_api_key()` in `credentials.save_api_key()` | Preserved existing key when `model`/`base_url` is updated with empty `api_key` | **Fixed** |
| SSRF via unvalidated `base_url` in translation endpoints | **High** | Arbitrary schemes and cloud metadata IPs (`169.254.169.254`) accepted | Added `_validate_provider_base_url` enforcing `http`/`https` & blocking link-local/metadata hosts while preserving local Ollama | **Fixed** |
| Path traversal via `VoiceProfile.name` in `POST /api/tts/preview` | **High** | Unsanitized `voice` interpolated in filename | Sanitized `provider`/`voice` + `is_relative_to(temp_dir)` check | **Fixed** |
| Downloader SSRF guard gaps | **High** | IPv6 6to4/Teredo unchecked; `connect_ex` unhooked; hostname bypassed `_guarded_socket_connect`; `metadata.py` lacked redirect hook | Added 6to4/Teredo checks, hooked `connect_ex`, resolved hostnames, added redirect hook in `metadata.py` | **Fixed** |
| Unbounded file uploads (memory/disk DoS) & unclosed handles | **High** | Unbounded `await file.read()` and `shutil.copyfileobj` before size checks | Bounded chunked streaming uploads (`MAX_UPLOAD_SIZE_MB` / 10 MB text cap) + `file.close()` | **Fixed** |
| Credential store permission race & CORS `["*"]` + credentials fallback | **High** | Default umask before `chmod`; `["*"]` fallback with `allow_credentials=True` | `0o700` dir, atomic `os.open(..., 0o600)` + `os.replace()`; explicit localhost CORS fallback | **Fixed** |
| `compose.yaml` Linux-only `/etc/timezone` mounts, hardcoded container names, `npm ci` transient `ECONNRESET` | **High** | Host bind mounts fail on Windows/macOS; fixed `container_name` collides on fresh clone; default npm retry insufficient on flaky networks | Removed `/etc/localtime` & `/etc/timezone` mounts, parameterized ports, dropped fixed `container_name:`, added `npm ci --fetch-retries=5` | **Fixed** |
| Frontend runtime, perf & UX bugs (`ExportTab`, `PersistentVideoPlayer`, `AIImproveModal`, `VoiceStudio`, `Trimmer`, `Settings`, `App.tsx`, modals) | **High** | Attachment stream URL, disabled Smart Overlap, `<video>` unmount on collapse, 3 blob leaks, hidden `required` input, 877 kB unsplit bundle, 1Hz `Settings` re-renders, missing Escape/ARIA | Fixed all items; initial JS chunk reduced **76.2%** (`877 kB` → `209 kB`) with 0 Rollup warnings | **Fixed** |
| `UnboundLocalError` (`workers/translation.py`), `AttributeError`s (`downloader/engine.py`, `dubbing/pipeline.py`), SQLite connection leaks (`storage_manager.py`), ASS `{}` injection, leaked FFmpeg trimmer processes, legacy file leaks on delete, inverted `HTTP_413`, invalid `profile_id` 500, hardcoded `/home/mark` & `172.18.0.1` | **Medium** | Local `import json`, wrong attribute names, unclosed `raw_connection`, unescaped braces, blocking `communicate()`, incomplete glob cleanup, wrong constant, hardcoded paths | Fixed all 10 root causes and verified via regression suite | **Fixed** |
| Missing `-protocol_whitelist file,pipe` on some FFmpeg calls; synchronous `/trimmer/trim`; dev-only `esbuild`/`vite` npm audit advisory | **Medium** | Legacy FFmpeg wrappers; sync endpoint; Vite 8 breaking upgrade required | Documented transparently in Limitations & Security Policy | **Remaining** |

---

## 5. Compatibility Matrix

| Platform | CPU Mode (Docker) | NVIDIA GPU Mode (VoxCPM2) | Verification Status |
| --- | --- | --- | --- |
| **Ubuntu Linux (`x86_64`)** | Supported | Supported (Host Conda or Docker GPU) | **Tested & Verified Live** (CPU Docker + Fresh-Clone E2E + Host Conda RTX 4060 GPU; `compose.gpu.yaml` config-validated, Docker GPU runtime untested due to no `nvidia-container-toolkit` on audit host) |
| **Windows 10/11 (Docker Desktop + WSL2)** | Supported (`setup.ps1` / `compose.yaml`) | Supported with WSL2 NVIDIA GPU | **Untested on Windows hardware** (cross-platform mounts & PowerShell scripts provided) |
| **macOS (Apple Silicon / Intel Docker Desktop)** | Supported (`setup.sh` / `compose.yaml`) | **Not supported** (VoxCPM2 requires NVIDIA CUDA) | **Untested on macOS hardware** |
| **AMD ROCm GPUs** | Supported (CPU fallback) | **Not supported** | Explicitly documented as unsupported |

---

## 6. Feature Verification

| Feature | Result | Verification Method |
| --- | --- | --- |
| Automated Setup (`./scripts/setup.sh`) & Idempotency | **PASS** | Executed twice in clean `/tmp/khmerdub-fresh-test` (created `.env` with random secret on run 1; preserved `.env` on run 2; built & verified `/api/health` + `:5173`) |
| Diagnostics (`./scripts/doctor.sh`) | **PASS** | Executed on both workspace (`14 passed, 3 warnings, 0 failures`) and clean fresh clone (`12 passed, 5 warnings, 0 failures`) |
| Complete Video Dubbing Pipeline (Upload → Extract → Transcript → Translation → Edge TTS → Export → Download) | **PASS** | Verified live on clean `/tmp/khmerdub-fresh-test` (`4.0s` dubbed MP4, `50,537 bytes` downloaded) + 572 automated backend tests |
| Restart Persistence (`docker compose restart`) | **PASS** | Verified live on `/tmp/khmerdub-fresh-test`: project `status=completed` and `50,537`-byte MP4 download persisted cleanly after container restart |
| VoxCPM2 GPU Voice Cloning (CUDA) | **PASS** | Verified live on host RTX 4060 via `./scripts/run_voxcpm_worker.sh` + `POST /api/tts/preview` (`HTTP 200`, `28,268` bytes, `4.945 GB` VRAM loaded, `5.327 GB` peak) |
| Live Browser UI (Dashboard, Projects CRUD + Escape, Voice Studio, Media Toolkit, Settings) | **PASS** | Verified live in browser at `http://localhost:5173` (0 console errors, 0 page errors, 0 HTTP 4xx/5xx responses) |
| Full Backend Test Suite & Security Regression Tests | **PASS** | `docker compose exec -T backend pytest -v`: **572 passed, 2 skipped, 0 failed, 0 warnings** (`91.98s`) |
| Frontend Typecheck & Production Build | **PASS** | `npm run typecheck && npm run build`: 0 errors, `208.74 kB` initial JS chunk (`−76.2%`), 0 warnings |
| Docker Compose Configs (`compose.yaml`, `compose.gpu.yaml`, `compose.audio-cleaning.yaml`) & Shell Scripts | **PASS** | `docker compose config -q` across all 3 combinations + `bash -n scripts/*.sh` passed |

---

## 7. Fresh Installation Results

### Exact Commands Executed
```bash
# 1. Stage clean repository copy with NO .env, NO data/*, NO node_modules, NO dist
./scripts/stop.sh
rsync -a --exclude='.git' --exclude='.env' --exclude='data/*' \
  --exclude='frontend/node_modules' --exclude='frontend/dist' \
  --exclude='**/__pycache__' --exclude='.pytest_cache' ./ /tmp/khmerdub-fresh-test/

# 2. Run automated setup script from README Quick Start
cd /tmp/khmerdub-fresh-test && ./scripts/setup.sh

# 3. Run diagnostics
./scripts/doctor.sh

# 4. Run full synthetic video dubbing workflow (Create -> Upload 4s MP4 -> Audio Extract
#    -> Import Transcript & Translation -> Edge TTS -> Export MP4 -> Download MP4)
# 5. Restart stack & verify persistence
docker compose restart
# Verified GET /api/projects/{id} == completed and GET /export/download == 50,537 bytes

# 6. Clean up temporary fresh-test stack & directory
./scripts/stop.sh
```

### Problems Discovered & Resolved During Fresh Installation Test
1. **Transient `npm ci` `ECONNRESET`** during parallel backend+frontend Docker builds → Resolved by adding `--fetch-retries=5 --fetch-retry-mintimeout=2000 --fetch-retry-maxtimeout=15000` in `frontend/Dockerfile`, after which the clean build completed with exit code `0`.
2. **Idempotency verified**: Re-running `./scripts/setup.sh` preserved the previously generated `.env` and `VOXCPM_INTERNAL_SECRET` without overwriting user configuration.
3. **Remaining limitation**: Because `nvidia-container-toolkit` is not installed on this audit host, the fresh-clone test ran in CPU Docker mode (with real Microsoft Edge Neural TTS); live VoxCPM2 CUDA synthesis was verified separately on the same host via `./scripts/run_voxcpm_worker.sh`.

---

## 8. GitHub Readiness

- **Documentation**: Complete beginner-friendly `README.md` + `docs/{INSTALLATION,GPU_SETUP,MODEL_MANAGEMENT,CONFIGURATION,TROUBLESHOOTING,API,ARCHITECTURE,DEVELOPMENT,ROADMAP,CHANGELOG}.md` + `CONTRIBUTING.md` + `SECURITY.md`.
- **Git Configuration & History**: `.gitignore` and `.dockerignore` files exclude all secrets, `.env`, `data/*`, DBs, caches, and build artifacts. Git history scan found **0 secrets** (1 historical `5.4 MB` `data/khmerdub.db-wal` blob exists in older history, already removed from `HEAD`; history was not rewritten).
- **Security**: All 4 Critical vulnerabilities fixed & regression-tested; local-first threat model and secret rotation documented in `SECURITY.md`.
- **Licensing**: **No `LICENSE` file added** — awaiting maintainer's license choice. Upstream model licenses (including Meta NLLB-200 CC BY-NC 4.0) are explicitly documented in `README.md` and `docs/MODEL_MANAGEMENT.md`.
- **CI/CD**: `.github/workflows/ci.yml` validates shell scripts (`bash -n`), all 3 Compose configurations (`docker compose config`), frontend (`npm ci`, `npm run typecheck`, `npm run build`), Alembic (`alembic heads`), and backend `pytest -v` (offline/mocked suite).
- **Dependency Management**: `frontend/package-lock.json` committed for `npm ci`; `backend/requirements.txt` includes all direct runtime imports.

---

## 9. Final Verdict

### **READY WITH KNOWN LIMITATIONS**

**Evidence-Based Explanation**: A clean copy of the repository installed, built, started, passed diagnostics, executed an end-to-end dubbed MP4 export, and persisted data across container restarts using a single command (`./scripts/setup.sh`). All 4 Critical vulnerabilities and major runtime/UI/performance bugs are fixed, with **572 passed, 2 skipped, 0 failed, 0 warnings** in Docker `pytest`, `0` TypeScript/Vite build errors (`−76.2%` initial JS bundle), and `0` console/network errors in live browser verification. Known limitations are transparently documented:
1. Maintainer must still choose and add a `LICENSE` file before public promotion.
2. `compose.gpu.yaml` runtime execution (Docker GPU mode) and Windows/macOS hosts are config-validated/supported but untested on this Ubuntu host without `nvidia-container-toolkit`.
3. `npm audit` reports 2 dev-server-only `esbuild`/`vite` advisories requiring a breaking Vite 8 upgrade.
4. Remaining optional polish items (`-protocol_whitelist` on legacy FFmpeg calls, async `/trimmer/trim`, `MediaToolkit.tsx` decomposition, and refreshing older Phase 10.2 narrative docs) are tracked cleanly without blocking GitHub publication.
