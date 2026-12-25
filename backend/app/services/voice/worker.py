"""
KhmerDub AI — VoxCPM2 Local GPU Inference Worker
Dedicated FastAPI micro-service running on host in isolated Conda environment ('voxcpm-bench')
providing reference-conditioned Khmer voice cloning on the NVIDIA RTX 4060 GPU.
"""

import asyncio
import gc
import hashlib
import hmac
import logging
import os
import re
import sys
import time
from pathlib import Path
from typing import Optional

import psutil
import numpy as np
import soundfile as sf
import torch

# Compatibility shim for PyTorch versions that removed torch.jit.script
# while voxcpm's AudioVAE still decorates snake() with @torch.jit.script.
if not hasattr(torch.jit, "script"):
    def _noop_jit_script(obj=None, *args, **kwargs):
        if obj is None:
            return lambda fn: fn
        return obj

    torch.jit.script = _noop_jit_script

import uvicorn
from fastapi import FastAPI, Header, HTTPException, status
from pydantic import BaseModel, Field

# Workspace and storage boundaries (resolved dynamically for repository portability)
WORKSPACE_ROOT = Path(__file__).resolve().parents[4]
DATA_DIR = (WORKSPACE_ROOT / "data").resolve()
LOGS_DIR = (DATA_DIR / "logs").resolve()
LOGS_DIR.mkdir(parents=True, exist_ok=True)
WORKER_LOG_FILE = LOGS_DIR / "voxcpm_worker.log"


class SafeOutputWrapper:
    """Safely wraps stdout/stderr to prevent [Errno 5] Input/output error if terminal is closed or detached."""

    def __init__(self, original_stream, log_file_path=None):
        self.original_stream = original_stream
        self.log_file = None
        if log_file_path:
            try:
                self.log_file = open(log_file_path, "a", encoding="utf-8")
            except Exception:
                pass

    def write(self, s):
        if self.log_file:
            try:
                self.log_file.write(s)
                self.log_file.flush()
            except Exception:
                pass
        try:
            return self.original_stream.write(s)
        except (OSError, IOError):
            return len(s)

    def flush(self):
        if self.log_file:
            try:
                self.log_file.flush()
            except Exception:
                pass
        try:
            return self.original_stream.flush()
        except (OSError, IOError):
            pass

    def isatty(self):
        try:
            return self.original_stream.isatty()
        except Exception:
            return False

    def fileno(self):
        try:
            return self.original_stream.fileno()
        except Exception:
            raise OSError("No fileno")


# Protect stdout and stderr against detached TTY I/O errors
sys.stdout = SafeOutputWrapper(sys.stdout, WORKER_LOG_FILE)
sys.stderr = SafeOutputWrapper(sys.stderr, WORKER_LOG_FILE)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [VoxCPM-Worker] %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(WORKER_LOG_FILE, encoding="utf-8"),
    ],
)
logger = logging.getLogger("voxcpm_worker")

MODEL_DIR = (DATA_DIR / "model_cache" / "voxcpm2").resolve()
VOXCPM_MODEL_ID = os.environ.get("VOXCPM_MODEL_ID", "openbmb/VoxCPM2")
VOXCPM_AUTO_DOWNLOAD = os.environ.get("VOXCPM_AUTO_DOWNLOAD", "true").strip().lower() in ("1", "true", "yes")
DEFAULT_SECRET = "khmerdub-voxcpm-internal-auth-token-2026"
INTERNAL_SECRET = os.environ.get("VOXCPM_INTERNAL_SECRET", DEFAULT_SECRET)
# VoxCPM2 uses ~5.30 GB allocated at rest and ~5.52 GB peak during synthesis (~0.22 GB headroom).
MIN_INFERENCE_VRAM_GB = float(os.environ.get("VOXCPM_MIN_FREE_VRAM_GB", "0.25"))
MAX_PROMPT_CACHE_ENTRIES = int(os.environ.get("VOXCPM_MAX_PROMPT_CACHE", "3"))


def is_model_cached() -> bool:
    """Return True when required VoxCPM2 weight files exist in MODEL_DIR."""
    return (MODEL_DIR / "model.safetensors").is_file() and (MODEL_DIR / "audiovae.pth").is_file()


def ensure_model_weights() -> Path:
    """Ensure VoxCPM2 weights exist locally; download automatically from Hugging Face if enabled."""
    if is_model_cached():
        return MODEL_DIR

    if not VOXCPM_AUTO_DOWNLOAD:
        raise HTTPException(
            status_code=503,
            detail=(
                f"VoxCPM2 weights not found at {MODEL_DIR} and VOXCPM_AUTO_DOWNLOAD=false. "
                "Run './scripts/download-models.sh --voxcpm' to download the checkpoint."
            ),
        )

    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    logger.info("VoxCPM2 weights not found locally; downloading '%s' into %s...", VOXCPM_MODEL_ID, MODEL_DIR)
    try:
        from huggingface_hub import snapshot_download

        snapshot_download(
            repo_id=VOXCPM_MODEL_ID,
            local_dir=str(MODEL_DIR),
        )
    except Exception as e:
        logger.exception("Failed to download VoxCPM2 model '%s': %s", VOXCPM_MODEL_ID, e)
        raise HTTPException(
            status_code=503,
            detail=(
                f"Failed to download VoxCPM2 checkpoint '{VOXCPM_MODEL_ID}': {e}. "
                "Verify internet access or run './scripts/download-models.sh --voxcpm'."
            ),
        )

    if not is_model_cached():
        raise HTTPException(
            status_code=500,
            detail=f"VoxCPM2 download completed but required weights are missing in {MODEL_DIR}.",
        )
    return MODEL_DIR

# Global model state & concurrency lock
_model = None
_model_lock = asyncio.Lock()
_load_lock = asyncio.Lock()
_is_busy = False
_prompt_cache_store = {}

app = FastAPI(
    title="KhmerDub AI VoxCPM2 Inference Worker",
    version="1.0.0",
    docs_url="/docs",
)


class SynthesizeRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000, description="Khmer Unicode text")
    reference_audio_path: str = Field(..., description="Container or host path to reference WAV")
    output_audio_path: Optional[str] = Field(None, description="Optional container or host destination path")
    cfg_value: float = Field(2.0, ge=1.0, le=5.0)
    inference_timesteps: int = Field(10, ge=5, le=50)
    seed: Optional[int] = Field(None, description="Optional RNG seed for consistent speaker tone and diffusion noise")
    trim_silence_vad: bool = Field(True, description="Whether to apply VAD-based silence trimming before encoding reference audio")


class SynthesizeResponse(BaseModel):
    success: bool
    duration_seconds: float
    sample_rate: int
    generation_time_s: float
    output_audio_path: str
    peak_vram_gb: float
    cache_hit: bool = Field(False, description="Whether reference prompt cache was reused")


def resolve_path(path_str: str) -> Path:
    """Safely map container paths (/app/data/...) and relative paths strictly within DATA_DIR."""
    if not path_str or not path_str.strip():
        raise HTTPException(status_code=400, detail="Empty path specified")

    clean_str = path_str.strip()
    if clean_str.startswith("/app/data/"):
        rel = clean_str[len("/app/data/") :]
        candidate = DATA_DIR / rel
    else:
        p = Path(clean_str)
        candidate = (DATA_DIR / p) if not p.is_absolute() else p

    if candidate.is_symlink():
        raise HTTPException(
            status_code=403,
            detail=f"Access denied: symlink path '{clean_str}' is not allowed.",
        )

    resolved = candidate.resolve()

    # Security boundary check: restrict strictly to DATA_DIR (never repo source, .env, or .secrets)
    try:
        rel_to_data = resolved.relative_to(DATA_DIR)
    except ValueError:
        raise HTTPException(
            status_code=403,
            detail=f"Access denied: path '{clean_str}' is outside allowed data directory.",
        )

    top_part = rel_to_data.parts[0] if rel_to_data.parts else ""
    if top_part == ".secrets" or resolved.name.startswith("khmerdub.db"):
        raise HTTPException(
            status_code=403,
            detail="Access denied: sensitive internal storage path.",
        )

    return resolved


def get_optimized_reference_path(ref_path: Path, max_duration_sec: float = 15.0) -> Path:
    """Ensure reference audio does not exceed max_duration_sec to prevent CUDA OOM on long recordings,
    and trim leading/trailing dead silence to prevent conditioning the autoregressive model on hesitation pauses.
    VoxCPM2 achieves optimal voice conditioning on 5-15s clean speech samples.
    Original reference audio files are never modified.
    """
    try:
        data, sr = sf.read(str(ref_path))
        if data.ndim > 1:
            data = data.mean(axis=1)
        total_sec = len(data) / sr

        # Find first voiced frame using energy threshold (~ -36 dBFS)
        frame_len = int(0.02 * sr)
        threshold = 0.015
        start_sample = 0
        end_sample = len(data)

        # Detect start of voice (with 50ms pre-speech margin)
        for i in range(0, len(data) - frame_len, frame_len):
            if np.max(np.abs(data[i : i + frame_len])) > threshold:
                start_sample = max(0, i - int(0.05 * sr))
                break

        # Detect end of voice (with 80ms post-speech margin)
        for i in range(len(data) - frame_len, 0, -frame_len):
            if np.max(np.abs(data[i : i + frame_len])) > threshold:
                end_sample = min(len(data), i + frame_len + int(0.08 * sr))
                break

        # Cap length to max_duration_sec
        max_samples = int(max_duration_sec * sr)
        if (end_sample - start_sample) > max_samples:
            end_sample = start_sample + max_samples

        sliced_data = data[start_sample:end_sample]
        voiced_dur = len(sliced_data) / sr

        # Check if reference needed trimming (leading silence > 0.15s, trailing silence > 0.20s, or duration > 15s)
        has_trim = (
            (start_sample > int(0.15 * sr))
            or (total_sec > max_duration_sec)
            or (end_sample < (len(data) - int(0.20 * sr)))
        )

        if not has_trim:
            return ref_path

        slices_dir = DATA_DIR / "temp" / "voxcpm_worker" / "ref_slices"
        slices_dir.mkdir(parents=True, exist_ok=True)
        try:
            slices_dir.chmod(0o777)
        except OSError:
            pass

        ref_stat = ref_path.stat()
        cache_key = hashlib.md5(
            f"{ref_path.name}_{ref_stat.st_mtime}_{ref_stat.st_size}_{start_sample}_{end_sample}_{int(max_duration_sec)}".encode()
        ).hexdigest()
        sliced_path = slices_dir / f"{ref_path.stem}_{cache_key[:12]}_{voiced_dur:.1f}s.wav"

        if sliced_path.exists() and sliced_path.stat().st_size > 44:
            return sliced_path

        sf.write(str(sliced_path), sliced_data, sr, subtype="PCM_16")
        try:
            sliced_path.chmod(0o666)
        except OSError:
            pass

        logger.info(
            "Conditioning reference audio '%s' (%.1fs) voiced-trimmed (start=%.2fs, end=%.2fs) and capped to %.1fs at '%s'.",
            ref_path.name,
            total_sec,
            start_sample / sr,
            end_sample / sr,
            voiced_dur,
            sliced_path.name,
        )
        return sliced_path
    except Exception as e:
        logger.warning("Failed to optimize reference audio (%s); falling back to original: %s", e, ref_path)
        return ref_path


def verify_internal_auth(x_internal_token: Optional[str] = Header(None)):
    """Enforce shared internal authentication token using constant-time comparison."""
    if not x_internal_token or not hmac.compare_digest(x_internal_token, INTERNAL_SECRET):
        logger.warning("Unauthorized inference worker request received.")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-Internal-Token.",
        )


def get_vram_info():
    """Retrieve GPU memory statistics including PyTorch reserved-but-reusable cache."""
    if torch.cuda.is_available():
        free_b, tot_b = torch.cuda.mem_get_info(0)
        allocated_b = torch.cuda.memory_allocated(0)
        reserved_b = torch.cuda.memory_reserved(0)
        py_cached_b = max(0, reserved_b - allocated_b)
        effective_free_b = min(tot_b, free_b + py_cached_b)
        return {
            "gpu_name": torch.cuda.get_device_name(0),
            "vram_total_gb": round(tot_b / (1024**3), 3),
            "vram_free_gb": round(free_b / (1024**3), 3),
            "vram_effective_free_gb": round(effective_free_b / (1024**3), 3),
            "vram_used_gb": round((tot_b - free_b) / (1024**3), 3),
            "process_vram_allocated_gb": round(allocated_b / (1024**3), 3),
            "process_vram_reserved_gb": round(reserved_b / (1024**3), 3),
        }
    return {
        "gpu_name": "N/A",
        "vram_total_gb": 0.0,
        "vram_free_gb": 0.0,
        "vram_effective_free_gb": 0.0,
        "vram_used_gb": 0.0,
        "process_vram_allocated_gb": 0.0,
        "process_vram_reserved_gb": 0.0,
    }


async def get_or_load_model():
    """Lazily load the VoxCPM2 checkpoint into GPU VRAM with safety checks."""
    global _model
    if _model is not None:
        return _model

    async with _load_lock:
        if _model is not None:
            return _model

        if not torch.cuda.is_available():
            raise HTTPException(
                status_code=503,
                detail="CUDA is not available on worker host. Cannot load VoxCPM2.",
            )

        vram = get_vram_info()
        logger.info("VRAM before model load: Free: %s GB / Total: %s GB", vram["vram_free_gb"], vram["vram_total_gb"])
        if vram["vram_free_gb"] < 4.0:
            raise HTTPException(
                status_code=507,
                detail=f"Insufficient free VRAM ({vram['vram_free_gb']} GB < 4.0 GB requirement) to load VoxCPM2 model.",
            )

        await asyncio.to_thread(ensure_model_weights)

        logger.info("Loading official VoxCPM2 model from %s on CUDA...", MODEL_DIR)
        t_start = time.time()
        try:
            from voxcpm import VoxCPM

            # Run loading in threadpool to keep event loop responsive
            def _load():
                return VoxCPM.from_pretrained(
                    str(MODEL_DIR),
                    device="cuda",
                    load_denoiser=False,
                    optimize=False,
                )

            _model = await asyncio.to_thread(_load)
            elapsed = round(time.time() - t_start, 2)
            post_vram = get_vram_info()
            logger.info("VoxCPM2 loaded successfully in %ss. Process VRAM: %s GB", elapsed, post_vram["process_vram_allocated_gb"])
            return _model
        except Exception as e:
            logger.exception("Failed to load VoxCPM2 model: %s", e)
            _model = None
            torch.cuda.empty_cache()
            gc.collect()
            raise HTTPException(
                status_code=500,
                detail=f"Failed to load VoxCPM2 model checkpoint: {e}",
            )


@app.get("/health")
async def health_check():
    """Health check endpoint exposing hardware status and model availability."""
    global _model, _is_busy
    vram = get_vram_info()
    vm = psutil.virtual_memory()

    return {
        "status": "online",
        "worker_version": "1.0.0",
        "device": "cuda" if torch.cuda.is_available() else "cpu",
        "gpu_name": vram["gpu_name"],
        "vram_total_gb": vram["vram_total_gb"],
        "vram_free_gb": vram["vram_free_gb"],
        "vram_effective_free_gb": vram["vram_effective_free_gb"],
        "vram_used_gb": vram["vram_used_gb"],
        "process_vram_allocated_gb": vram["process_vram_allocated_gb"],
        "process_vram_reserved_gb": vram["process_vram_reserved_gb"],
        "ram_available_gb": round(vm.available / (1024**3), 2),
        "model_id": VOXCPM_MODEL_ID,
        "model_cached": is_model_cached(),
        "model_loaded": _model is not None,
        "busy": _is_busy,
    }


def _reclaim_vram_for_inference(active_cache_key: Optional[tuple] = None) -> dict:
    """Reclaim PyTorch CUDA cache and stale prompt entries when VRAM is tight."""
    vram = get_vram_info()
    if vram["vram_effective_free_gb"] >= MIN_INFERENCE_VRAM_GB:
        return vram

    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    vram = get_vram_info()
    if vram["vram_effective_free_gb"] >= MIN_INFERENCE_VRAM_GB:
        return vram

    # Evict cached prompt tensors for other speakers first, then all if still tight
    stale_keys = [k for k in list(_prompt_cache_store.keys()) if k != active_cache_key]
    if stale_keys:
        for k in stale_keys:
            _prompt_cache_store.pop(k, None)
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        vram = get_vram_info()

    if vram["vram_effective_free_gb"] < MIN_INFERENCE_VRAM_GB and _prompt_cache_store:
        _prompt_cache_store.clear()
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        vram = get_vram_info()

    return vram


@app.post("/synthesize", response_model=SynthesizeResponse)
async def synthesize_khmer_speech(
    payload: SynthesizeRequest,
    x_internal_token: Optional[str] = Header(None),
):
    """Synthesize Khmer speech conditioned on authorized reference audio."""
    verify_internal_auth(x_internal_token)
    global _model, _is_busy

    clean_text = payload.text.strip()
    if not clean_text:
        raise HTTPException(status_code=400, detail="Cannot synthesize empty text.")

    # Resolve and validate reference audio path
    ref_host_path = resolve_path(payload.reference_audio_path)
    if not ref_host_path.exists():
        raise HTTPException(
            status_code=404,
            detail=f"Reference audio file does not exist at {ref_host_path}",
        )
    if ref_host_path.stat().st_size < 44:
        raise HTTPException(
            status_code=400,
            detail=f"Reference audio file is invalid or empty at {ref_host_path}",
        )

    # Ensure shared temp dir exists with permissive permissions
    temp_dir = DATA_DIR / "temp" / "voxcpm_worker"
    temp_dir.mkdir(parents=True, exist_ok=True)
    try:
        temp_dir.chmod(0o777)
    except OSError:
        pass

    # Protect VRAM: automatically optimize reference audio duration (safe 15s conditioning slice)
    conditioning_ref_path = get_optimized_reference_path(ref_host_path, max_duration_sec=15.0)
    ref_stat = conditioning_ref_path.stat()
    prompt_cache_key = (
        str(conditioning_ref_path),
        ref_stat.st_mtime,
        ref_stat.st_size,
        payload.trim_silence_vad,
    )

    # Determine output destination path
    if payload.output_audio_path:
        out_host_path = resolve_path(payload.output_audio_path)
    else:
        # Default fallback to temp dir
        out_host_path = temp_dir / f"cloned_{int(time.time()*1000)}.wav"

    try:
        out_host_path.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass

    # Ensure model is ready
    model = await get_or_load_model()

    # Single-concurrency inference execution (includes VRAM threshold check & cache reclamation)
    async with _model_lock:
        _is_busy = True
        try:
            vram_after = _reclaim_vram_for_inference(active_cache_key=prompt_cache_key)
            effective_free_gb = vram_after.get("vram_effective_free_gb", vram_after["vram_free_gb"])
            if effective_free_gb < MIN_INFERENCE_VRAM_GB:
                raise HTTPException(
                    status_code=507,
                    detail=(
                        f"GPU free VRAM too low ({effective_free_gb} GB effective / "
                        f"{vram_after['vram_free_gb']} GB driver free < {MIN_INFERENCE_VRAM_GB} GB required; "
                        f"{vram_after['vram_used_gb']}/{vram_after['vram_total_gb']} GB in use across GPU processes). "
                        "Close other GPU applications (e.g. Jupyter kernels, browsers, games) or switch to Edge/Google TTS."
                    ),
                )

            if torch.cuda.is_available():
                torch.cuda.reset_peak_memory_stats()
            t_gen_start = time.time()

            # Efficient Prompt Cache Management: build once per reference recording and reuse across segments
            prompt_cache = _prompt_cache_store.get(prompt_cache_key)
            cache_hit = prompt_cache is not None
            if not cache_hit:
                logger.info("Encoding and caching reference prompt for '%s'...", conditioning_ref_path.name)

                def _build_cache():
                    with torch.inference_mode():
                        return model.tts_model.build_prompt_cache(
                            reference_wav_path=str(conditioning_ref_path),
                            trim_silence_vad=payload.trim_silence_vad,
                        )

                prompt_cache = await asyncio.to_thread(_build_cache)
                while len(_prompt_cache_store) >= MAX_PROMPT_CACHE_ENTRIES:
                    evict_k = next(iter(_prompt_cache_store))
                    del _prompt_cache_store[evict_k]
                _prompt_cache_store[prompt_cache_key] = prompt_cache
            else:
                logger.info("Reusing cached reference prompt for '%s' (AudioVAE re-encoding avoided).", conditioning_ref_path.name)

            logger.info(
                "Starting synthesis: '%s' (ref: %s, cache_hit=%s, seed=%s)",
                clean_text[:40],
                conditioning_ref_path.name,
                cache_hit,
                payload.seed,
            )

            from voxcpm.core import next_and_close
            from app.services.voice.generation import validate_generation_length

            def _execute_once():
                if payload.seed is not None:
                    torch.manual_seed(payload.seed)
                    if torch.cuda.is_available():
                        torch.cuda.manual_seed(payload.seed)
                        torch.cuda.manual_seed_all(payload.seed)
                gen_result = model.tts_model._generate_with_prompt_cache(
                    target_text=clean_text,
                    prompt_cache=prompt_cache,
                    min_len=2,
                    max_len=2000,
                    inference_timesteps=payload.inference_timesteps,
                    cfg_value=payload.cfg_value,
                    retry_badcase=True,
                    streaming=False,
                )
                wav, _, generated_features = next_and_close(gen_result)
                validate_generation_length(
                    generated_features.shape[0],
                    len(model.tts_model.text_tokenizer(clean_text)),
                )
                return wav.squeeze(0).cpu().numpy()

            def _run_inference():
                with torch.inference_mode():
                    try:
                        return _execute_once()
                    except torch.cuda.OutOfMemoryError as initial_oom:
                        logger.warning(
                            "Transient CUDA OOM during VoxCPM2 generation (%s). Purging cache and attempting immediate retry...",
                            initial_oom,
                        )
                        stale_keys = [k for k in list(_prompt_cache_store.keys()) if k != prompt_cache_key]
                        for k in stale_keys:
                            _prompt_cache_store.pop(k, None)
                        gc.collect()
                        if torch.cuda.is_available():
                            torch.cuda.empty_cache()
                        time.sleep(0.3)
                        return _execute_once()

            wav = await asyncio.to_thread(_run_inference)
            gen_time = round(time.time() - t_gen_start, 3)

            # Write standard 48 kHz studio mono 16-bit PCM WAV
            sample_rate = 48000
            used_fallback = False
            try:
                sf.write(str(out_host_path), wav, sample_rate, subtype="PCM_16")
            except Exception as write_err:
                logger.warning(
                    "Primary write to '%s' failed (%s). Writing to fallback in temp_dir.",
                    out_host_path,
                    write_err,
                )
                fallback_path = temp_dir / f"fallback_{int(time.time()*1000)}_{out_host_path.name}"
                sf.write(str(fallback_path), wav, sample_rate, subtype="PCM_16")
                out_host_path = fallback_path
                used_fallback = True

            # Verify generated file
            data, sr = sf.read(str(out_host_path))
            duration = round(len(data) / sr, 3)
            peak_vram = round(torch.cuda.max_memory_allocated(0) / (1024**3), 3)

            logger.info(
                "Synthesis successful: %s (%ss audio in %ss | Peak VRAM: %s GB | Cache Hit: %s)",
                out_host_path.name,
                duration,
                gen_time,
                peak_vram,
                cache_hit,
            )

            return SynthesizeResponse(
                success=True,
                duration_seconds=duration,
                sample_rate=sr,
                generation_time_s=gen_time,
                output_audio_path=str(out_host_path) if used_fallback else (payload.output_audio_path or str(out_host_path)),
                peak_vram_gb=peak_vram,
                cache_hit=cache_hit,
            )

        except HTTPException:
            raise
        except torch.cuda.OutOfMemoryError as oom:
            logger.error("CUDA Out of Memory during VoxCPM2 synthesis: %s", oom)
            torch.cuda.empty_cache()
            gc.collect()
            raise HTTPException(
                status_code=507,
                detail="GPU Out of Memory during Khmer voice cloning. Please retry or switch to Edge/Google TTS.",
            )
        except Exception as e:
            logger.exception("Synthesis failed: %s", e)
            raise HTTPException(
                status_code=500,
                detail=f"VoxCPM2 speech synthesis error: {e}",
            )
        finally:
            _is_busy = False
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()


@app.post("/release_memory")
async def release_gpu_memory(
    unload_model: bool = False,
    x_internal_token: Optional[str] = Header(None),
):
    """Clear CUDA cache and optionally unload the VoxCPM2 checkpoint from VRAM."""
    verify_internal_auth(x_internal_token)
    global _model, _prompt_cache_store

    async with _model_lock:
        _prompt_cache_store.clear()
        if unload_model:
            logger.info("Unloading VoxCPM2 model from VRAM...")
            _model = None

        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

    vram = get_vram_info()
    logger.info(
        "Memory released. Model loaded: %s | Driver Free VRAM: %s GB | Effective Free VRAM: %s GB",
        _model is not None,
        vram["vram_free_gb"],
        vram["vram_effective_free_gb"],
    )
    return {
        "success": True,
        "model_loaded": _model is not None,
        "vram_free_gb": vram["vram_free_gb"],
        "vram_effective_free_gb": vram["vram_effective_free_gb"],
    }


if __name__ == "__main__":
    port = int(os.environ.get("VOXCPM_PORT", 8002))
    host = os.environ.get("VOXCPM_HOST", "0.0.0.0")
    logger.info("Starting VoxCPM2 Inference Worker on %s:%s...", host, port)
    uvicorn.run(app, host=host, port=port, log_level="info")
