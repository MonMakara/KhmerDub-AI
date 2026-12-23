"""Tests for English text-to-speech using custom VoxCPM2 cloned voices."""
import json
import subprocess
import uuid
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.core.config import settings
from app.core.storage import get_voice_profile_audio_path
from app.models.voice import VoiceConsent, VoiceProfile
from app.services.tts.registry import list_supported_voices
from app.services.tts.voxcpm import VoxCPM2TTSProvider


def _make_ref_wav(path: Path, duration: float = 2.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:duration={duration}",
            "-ar",
            "48000",
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            str(path),
        ],
        check=True,
    )
    return path


def _create_authorized_voice(db_session, tmp_path: Path) -> VoiceProfile:
    consent_id = str(uuid.uuid4())
    profile_id = str(uuid.uuid4())
    consent = VoiceConsent(
        id=consent_id,
        speaker_name="English Clone Speaker",
        authorized_by="Admin",
        consent_statement="Authorized test consent",
        is_authorized=True,
        signature_hash="hash-" + consent_id[:8],
    )
    db_session.add(consent)
    db_session.flush()

    ref_path = get_voice_profile_audio_path(profile_id)
    _make_ref_wav(ref_path)

    profile = VoiceProfile(
        id=profile_id,
        name="Alex Custom Clone",
        description="Test custom clone",
        gender="male",
        language="km",
        reference_audio_path=f"voice_profiles/{profile_id}/reference.wav",
        reference_audio_duration=2.0,
        reference_audio_sample_rate=48000,
        audio_format="wav",
        is_active=True,
        consent_id=consent_id,
    )
    db_session.add(profile)
    db_session.commit()
    return profile


def _make_worker_urlopen(sent_texts: list[str]):
    def mock_urlopen(req, timeout=None):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        mock_resp = MagicMock()
        mock_resp.status = 200
        mock_resp.__enter__.return_value = mock_resp
        if "/health" in url:
            mock_resp.read.return_value = b'{"status": "online", "gpu_name": "TestGPU", "vram_free_gb": 8.0}'
            return mock_resp
        if "/synthesize" in url:
            body = json.loads(req.data.decode("utf-8"))
            sent_texts.append(body["text"])
            out_p = Path(body["output_audio_path"])
            _make_ref_wav(out_p, duration=1.5)
            mock_resp.read.return_value = b'{"success": true, "duration_seconds": 1.5, "sample_rate": 48000}'
            return mock_resp
        raise ValueError(f"Unexpected URL: {url}")

    return mock_urlopen


def test_toolkit_english_voices_include_authorized_custom_clones(client, db_session, tmp_path: Path, monkeypatch):
    """GET /api/toolkit/tts/voices?language=en returns authorized VoxCPM custom voice clones."""
    monkeypatch.setattr(settings, "DATA_DIR", tmp_path)
    profile = _create_authorized_voice(db_session, tmp_path)

    with patch("app.services.tts.voxcpm.VoxCPM2TTSProvider.is_worker_online", return_value=True):
        resp = client.get("/api/toolkit/tts/voices?language=en")

    assert resp.status_code == 200
    voices = resp.json()
    assert all(v["language"] == "en" for v in voices)
    custom = next((v for v in voices if v["voice"] == profile.id), None)
    assert custom is not None
    assert custom["provider"] == "voxcpm"
    assert custom["is_custom"] is True
    assert custom["is_available"] is True
    assert "en" in (custom.get("supported_languages") or [])
    assert "km" in (custom.get("supported_languages") or [])


def test_voxcpm_english_terminal_punctuation_never_appends_khmer_khan(db_session, tmp_path: Path, monkeypatch):
    """VoxCPM2 synthesis preserves English periods and never appends Khmer '។' to English text."""
    monkeypatch.setattr(settings, "DATA_DIR", tmp_path)
    profile = _create_authorized_voice(db_session, tmp_path)
    sent_texts: list[str] = []

    @contextmanager
    def fake_session_local():
        yield db_session

    provider = VoxCPM2TTSProvider()
    with patch("app.services.tts.voxcpm.SessionLocal", fake_session_local), patch(
        "app.services.tts.voxcpm.urllib.request.urlopen", side_effect=_make_worker_urlopen(sent_texts)
    ):
        provider.synthesize(
            text="Hello everyone, this is a cloned voice speaking English",
            output_path=tmp_path / "en_no_dot.mp3",
            language="en",
            voice=profile.id,
        )
        provider.synthesize(
            text="Already punctuated sentence.",
            output_path=tmp_path / "en_with_dot.mp3",
            language="en",
            voice=profile.id,
        )
        provider.synthesize(
            text="សួស្តីអ្នកទាំងអស់គ្នា",
            output_path=tmp_path / "km_no_khan.mp3",
            language="km",
            voice=profile.id,
        )

    assert sent_texts[0] == "Hello everyone, this is a cloned voice speaking English."
    assert sent_texts[1] == "Already punctuated sentence."
    assert "។" not in sent_texts[0]
    assert "។" not in sent_texts[1]
    assert sent_texts[2] == "សួស្តីអ្នកទាំងអស់គ្នា។"


def test_toolkit_english_tts_preview_and_generate_with_voice_clone(
    client, db_session, tmp_path: Path, monkeypatch
):
    """Standalone Text to Speech Studio preview & multi-sentence generation work in English with VoxCPM."""
    monkeypatch.setattr(settings, "DATA_DIR", tmp_path)
    profile = _create_authorized_voice(db_session, tmp_path)
    sent_texts: list[str] = []

    @contextmanager
    def fake_session_local():
        yield db_session

    with patch("app.services.tts.voxcpm.SessionLocal", fake_session_local), patch(
        "app.services.tts.voxcpm.urllib.request.urlopen", side_effect=_make_worker_urlopen(sent_texts)
    ):
        preview_res = client.post(
            "/api/toolkit/tts/preview",
            json={
                "text": "Testing English voice cloning preview.",
                "provider": "voxcpm",
                "voice": profile.id,
                "language": "en",
            },
        )
        assert preview_res.status_code == 200
        assert len(preview_res.content) > 100

        gen_res = client.post(
            "/api/toolkit/tts/generate",
            json={
                "text": "Welcome to English voice cloning. Every sentence is synthesized cleanly!",
                "provider": "voxcpm",
                "voice": profile.id,
                "language": "en",
                "target_format": "wav",
            },
        )
        assert gen_res.status_code == 200
        task_data = gen_res.json()
        assert task_data["status"] == "completed"
        assert len(task_data["tts_segments"]) == 2
        assert task_data["output_filename"] == "narration.wav"
        assert task_data["output_duration_seconds"] > 2.5
        dl_res = client.get(f"/api/toolkit/tasks/{task_data['id']}/download")
        assert dl_res.status_code == 200
        assert len(dl_res.content) > 100

    assert sent_texts == [
        "Testing English voice cloning preview.",
        "Welcome to English voice cloning.",
        "Every sentence is synthesized cleanly!",
    ]


def test_tts_preview_endpoint_supports_english_custom_clone(client, db_session, tmp_path: Path, monkeypatch):
    """POST /api/tts/preview supports authorized custom voice clones with English text."""
    monkeypatch.setattr(settings, "DATA_DIR", tmp_path)
    profile = _create_authorized_voice(db_session, tmp_path)
    sent_texts: list[str] = []

    @contextmanager
    def fake_session_local():
        yield db_session

    with patch("app.services.tts.voxcpm.SessionLocal", fake_session_local), patch(
        "app.services.tts.voxcpm.urllib.request.urlopen", side_effect=_make_worker_urlopen(sent_texts)
    ):
        res = client.post(
            "/api/tts/preview",
            json={
                "provider": "voxcpm",
                "voice": profile.id,
                "text": "Hello from Voice Studio in English",
                "language": "en",
            },
        )

    assert res.status_code == 200
    assert sent_texts == ["Hello from Voice Studio in English."]
