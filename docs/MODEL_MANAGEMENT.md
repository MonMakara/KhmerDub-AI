# AI Model Management

KhmerDub AI **never stores large AI model weights in Git or inside Docker images**. All weights are cached in persistent storage so restarting containers or rebuilding images does not re-download them.

---

## Model Inventory, Sizes & Licenses

| Task | Model / Service | Source | Approx. Size | Storage Location | License / Notes |
| --- | --- | --- | ---: | --- | --- |
| Speech Recognition (ASR) | `faster-whisper` (`base` default) | Hugging Face / Systran | ~145 MB (`base`) | Docker volume `khmerdub_model_cache` (`/root/.cache`) | MIT |
| Offline Translation | Meta `facebook/nllb-200-distilled-600M` | Hugging Face | ~2.4 GB | Docker volume `khmerdub_model_cache` (`/root/.cache`) | **CC BY-NC 4.0** (non-commercial) |
| Audio Cleaning / Separation | Demucs `htdemucs` (`955717e8-8726e21a.th`) | Meta / Facebook AI | ~80 MB | Docker volume `khmerdub_model_cache` (`/root/.cache/audio_cleaning`) | MIT (SHA-256 verified) |
| Custom Voice Cloning (Optional) | OpenBMB `openbmb/VoxCPM2` | Hugging Face | ~4.8 GB | `./data/model_cache/voxcpm2/` | Upstream OpenBMB model license |
| System Voices (Default TTS) | Microsoft Edge Neural (`edge-tts`) | Online Microsoft Speech API | 0 MB local | N/A (cloud stream) | Requires internet connection |
| Cloud LLM Translation (Optional) | Gemini / OpenAI / Claude / DeepSeek / Groq / Ollama | Provider API | 0 MB local | Encrypted keys in `data/.secrets/credentials.enc` | Provider terms apply |

---

## Automatic vs. Pre-Downloaded Setup

- **Whisper & NLLB-200**: Automatically download on first transcription or offline translation into `khmerdub_model_cache`.
- **VoxCPM2**: Automatically downloads `openbmb/VoxCPM2` into `data/model_cache/voxcpm2/` on first voice-cloning load when `VOXCPM_AUTO_DOWNLOAD=true`.
- **Demucs**: Verified download via `backend/scripts/download_cleaning_model.py` (SHA-256 checksum checked).

### Pre-Download Commands (Idempotent)

To download models upfront instead of waiting during your first dubbing job:

```bash
# Pre-download core CPU models (Whisper + NLLB-200 + Demucs)
./scripts/download-models.sh

# Pre-download everything including VoxCPM2 (~4.8 GB)
./scripts/download-models.sh --all

# Individual models
./scripts/download-models.sh --whisper
./scripts/download-models.sh --nllb
./scripts/download-models.sh --demucs
./scripts/download-models.sh --voxcpm
```

Running `download-models.sh` multiple times skips models that are already cached.

---

## Changing Model Sizes

Edit `.env` and restart the backend (`docker compose restart backend`):

- **Faster/Smaller Whisper**: `WHISPER_MODEL=tiny` (~75 MB)
- **Higher-Accuracy Whisper**: `WHISPER_MODEL=small` (~465 MB) or `WHISPER_MODEL=medium` (~1.5 GB)
- **Disable VoxCPM2 Auto-Download** (offline air-gapped environments): `VOXCPM_AUTO_DOWNLOAD=false`
