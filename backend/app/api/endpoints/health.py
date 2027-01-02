from pathlib import Path
import shutil
from fastapi import APIRouter
from app.core.config import settings
from app.core.timezone import get_cambodia_now
from app.schemas.health import HealthResponse

router = APIRouter(tags=["Health"])


def _safe_is_file(path: Path) -> bool:
    """Return True if path is a regular file, treating permission/OS errors as False."""
    try:
        return path.is_file()
    except OSError:
        return False


@router.get("/health", response_model=HealthResponse)
def get_health() -> HealthResponse:
    """Check backend service health and system readiness."""
    ffmpeg_available = shutil.which("ffmpeg") is not None
    storage_ready = settings.DATA_DIR.exists()
    voxcpm_dir = settings.DATA_DIR / "model_cache" / "voxcpm2"
    voxcpm_model_cached = _safe_is_file(voxcpm_dir / "model.safetensors") and _safe_is_file(voxcpm_dir / "audiovae.pth")
    audio_cleaning_env_ready = _safe_is_file(Path("/opt/audio-cleaning-env/bin/python"))
    demucs_model_cached = _safe_is_file(settings.MODEL_CACHE_DIR / "audio_cleaning" / "955717e8-8726e21a.th")

    return HealthResponse(
        status="ok",
        app_name=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.APP_ENV,
        system_info={
            "ffmpeg_available": ffmpeg_available,
            "storage_ready": storage_ready,
            "timezone": getattr(settings, "TIMEZONE", "Asia/Phnom_Penh"),
            "current_time": get_cambodia_now().isoformat(),
            "whisper_device": settings.WHISPER_DEVICE,
            "whisper_model": settings.WHISPER_MODEL or settings.WHISPER_MODEL_SIZE,
            "translation_provider": settings.TRANSLATION_PROVIDER,
            "translation_model": settings.TRANSLATION_MODEL,
            "translation_device": settings.TRANSLATION_DEVICE,
            "voxcpm_model_cached": voxcpm_model_cached,
            "audio_cleaning_env_ready": audio_cleaning_env_ready,
            "demucs_model_cached": demucs_model_cached,
        },
    )
