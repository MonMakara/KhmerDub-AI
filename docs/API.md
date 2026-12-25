# API Reference Overview

Interactive OpenAPI / Swagger documentation is served automatically when the backend is running:

- **Swagger UI**: http://localhost:8000/docs
- **ReDoc**: http://localhost:8000/redoc
- **OpenAPI JSON**: http://localhost:8000/openapi.json

---

## Endpoint Groups

| Prefix | Domain | Key Operations |
| --- | --- | --- |
| `GET /api/health` | Health & Readiness | Service health, FFmpeg check, timezone, Whisper/NLLB config, cached model flags |
| `/api/projects` | Dubbing Projects | Create, list, rename, safe cascading delete, MP4 upload, audio extraction, video/audio streaming |
| `/api/projects/{id}/transcribe`, `/transcript` | Whisper ASR | Trigger background transcription, list/edit/split/merge/import/resegment transcript cues |
| `/api/projects/{id}/translate`, `/translations` | AI Translation | Batch translate, inline edit, retranslate, AI improve, generate 3-style alternatives, apply |
| `/api/projects/{id}/tts`, `/generated-audio` | Speech Synthesis | Project/per-segment voice assignment, batch TTS generation, segment regeneration, audio streaming |
| `/api/projects/{id}/export*` | Dubbing Export | Trigger synchronization & remux (BGM ducking, aspect ratio, subtitle burn-in), poll status, stream/download MP4 |
| `/api/projects/{id}/subtitles*` | Subtitles | Generate, edit, export (`.srt`, `.vtt`, `.ass`), and stream subtitles |
| `/api/translation/*` | Translation Providers | List providers/styles, test API connection, save/delete encrypted credentials |
| `/api/tts/*` | System Voices & Emotions | List voices & emotions, preview voice audio, stream audio by record ID |
| `/api/voices/*` | Voice Studio | List/register/rename/delete custom voice profiles with speaker consent, stream reference audio |
| `/api/toolkit/*` | Standalone Media Toolkit | Audio extractor, transcriber, TTS studio, transcript-to-audio, transcript-to-text, video/audio trimmer, media downloader, task history & ZIP bundles |
| `/api/toolkit/audio-cleaning/*` | Audio Cleaning (Demucs) | Upload media, separate/denoise speech vs. music, preview/download cleaned output |
| `/api/system/storage/*` | Storage Management | Inspect disk usage breakdown, run targeted cleanup / SQLite VACUUM |

## VoxCPM2 GPU Inference Worker (Optional, Port `8002`)

Authenticated via `X-Internal-Token` matching `VOXCPM_INTERNAL_SECRET` in `.env`:

- `GET /health` — GPU name, total/free VRAM, `model_cached`, `model_loaded`, `busy`
- `POST /synthesize` — Reference-conditioned Khmer/English synthesis (48 kHz WAV)
- `POST /release_memory` — Free CUDA cache and optionally unload model weights
