# Installation Guide

This guide covers clean installation of **KhmerDub AI** across supported operating systems using Docker Compose.

## Prerequisites (All Platforms)

- **Git**
- **Docker Engine / Docker Desktop** with **Docker Compose v2** (`docker compose version`)
- **Disk Space**: At least **10 GB free** for CPU mode, or **20 GB+ free** if enabling VoxCPM2 voice cloning.

---

## 1. Ubuntu / Linux (Tested & Verified)

1. Install Docker Engine and the Docker Compose plugin following Docker's official Linux instructions, and ensure your user can run `docker ps` without `sudo`.
2. Clone and run the automated setup script:
   ```bash
   git clone https://github.com/MonMakara/KhmerDub-AI.git
   cd KhmerDub-AI
   ./scripts/setup.sh
   ```
3. Verify the installation:
   ```bash
   ./scripts/doctor.sh
   ```
4. Open http://localhost:5173 in your browser.

---

## 2. Windows 10 / 11 (Docker Desktop + WSL2 — Supported, Untested in Audit)

1. Install **Docker Desktop for Windows** with the **WSL 2 backend** enabled.
2. Start Docker Desktop and wait until the engine reports Running.
3. In PowerShell (or inside your WSL2 Ubuntu terminal using `./scripts/setup.sh`):
   ```powershell
   git clone https://github.com/MonMakara/KhmerDub-AI.git
   cd KhmerDub-AI
   .\scripts\setup.ps1
   ```
4. Verify with:
   ```powershell
   .\scripts\doctor.ps1
   ```
5. Open http://localhost:5173.

> **Tip**: For faster file I/O on Windows, clone the repository inside your WSL2 filesystem (`~/projects/KhmerDub-AI`) and run `./scripts/setup.sh` from WSL2.

---

## 3. macOS (Docker Desktop — CPU Mode Only, Untested in Audit)

1. Install **Docker Desktop for Mac** (Apple Silicon or Intel) and allocate at least **6–8 GB RAM** in Docker Desktop Settings → Resources.
2. Clone and run:
   ```bash
   git clone https://github.com/MonMakara/KhmerDub-AI.git
   cd KhmerDub-AI
   ./scripts/setup.sh
   ```
3. Note: Custom Voice Cloning (**VoxCPM2**) requires an NVIDIA CUDA GPU and is **not supported on macOS**; Microsoft Edge Neural voices (`Piseth`, `Sreymom`, `Aria`, `Guy`) work normally on macOS.

---

## 4. Customizing Ports

If ports `8000` or `5173` are already in use on your machine, edit `.env` before starting:

```env
BACKEND_PORT=8010
FRONTEND_PORT=5174
CORS_ORIGINS=["http://localhost:5174","http://127.0.0.1:5174"]
```

Then restart:
```bash
docker compose up -d
```

---

## 5. Backing Up & Uninstalling

- **Backup user data**: Back up the `data/` directory (contains `khmerdub.db`, `projects/`, `voice_profiles/`, `uploads/`, `outputs/`, and encrypted `.secrets/`).
- **Stop containers (keeps all data & models)**:
  ```bash
  ./scripts/stop.sh
  ```
- **Uninstall containers, local images, and model cache volume**:
  ```bash
  docker compose down --rmi local -v
  ```
  Your `data/` folder remains on disk unless you explicitly remove it.
