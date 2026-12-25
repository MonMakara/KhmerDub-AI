# Security Policy

## Deployment & Threat Model

**KhmerDub AI** is designed as a **local-first, single-user studio** running on localhost (`http://localhost:5173` and `http://localhost:8000`). It does not include built-in multi-user authentication or role-based access control.

- **Do not expose ports `8000`, `5173`, or `8002` directly to the public internet** without placing them behind an authenticated reverse proxy (e.g., TLS + OAuth/Basic Auth/VPN).
- **Rotate `VOXCPM_INTERNAL_SECRET`**: If you enable the optional local VoxCPM2 GPU worker (`./scripts/run_voxcpm_worker.sh`), change `VOXCPM_INTERNAL_SECRET` in your local `.env` from the example placeholder value and avoid exposing port `8002` on untrusted networks.
- **Encrypted Cloud API Keys**: Cloud translation keys saved through the Settings UI are encrypted at rest with Fernet (`AES-128-CBC` + `HMAC-SHA256`) inside `data/.secrets/credentials.enc` (gitignored). You can also supply keys via environment variables (`GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GROQ_API_KEY`, `DEEPSEEK_API_KEY`, `CUSTOM_AI_API_KEY`).
- **Voice Cloning Consent**: Custom voice profiles require explicit speaker authorization metadata before registration and synthesis.

## Reporting a Vulnerability

If you discover a security vulnerability:

1. **Do not** open a public GitHub issue with exploit details.
2. Report the issue privately via GitHub Security Advisories on this repository (or contact the repository maintainer directly).
3. Include steps to reproduce, affected files/endpoints, and potential impact.

We will review and respond as promptly as possible to coordinate a fix before public disclosure.
