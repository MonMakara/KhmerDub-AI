"""Regression and security tests for issues identified during the project audit."""

import importlib
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.core import credentials
from app.core.storage import delete_project_storage
from app.services.downloader.security import is_safe_ip
from app.services.subtitles.generator import SubtitleCue, generate_ass


def test_transcript_to_text_blocks_path_traversal(client: TestClient, tmp_path):
    """C1: Malicious filenames in transcript-to-text must never write outside task input dir."""
    from app.core.storage import delete_toolkit_task_storage

    payload = {
        "content": "1\n00:00:00,000 --> 00:00:02,000\nHello world\n",
        "filename": "../../../../tmp/pwned_audit_escape.txt",
        "target_format": "txt",
    }
    resp = client.post("/api/toolkit/transcript-to-text", json=payload)
    assert resp.status_code == 200
    assert not Path("/tmp/pwned_audit_escape.txt").exists()
    data = resp.json()
    try:
        assert "/" not in (data.get("source_filename") or "")
        assert ".." not in (data.get("source_filename") or "")
    finally:
        if data.get("id"):
            delete_toolkit_task_storage(data["id"])


def test_trimmer_rejects_arbitrary_cached_upload_path(client: TestClient):
    """C2: cached_upload_path outside TEMP_DIR/trimmer_uploads must be rejected."""
    resp_trim = client.post(
        "/api/toolkit/trimmer/trim",
        data={
            "tool_type": "video_trimmer",
            "start_time": "0",
            "end_time": "2",
            "cached_upload_path": "/etc/passwd",
        },
    )
    assert resp_trim.status_code == 400
    assert "cached upload path" in resp_trim.json()["detail"].lower()

    resp_thumb = client.post(
        "/api/toolkit/trimmer/thumbnails",
        json={
            "cached_upload_path": "/etc/passwd",
            "count": 2,
        },
    )
    assert resp_thumb.status_code == 200
    assert resp_thumb.json()["thumbnails"] == []


def test_voxcpm_worker_resolve_path_blocks_repo_and_secrets():
    """C3: VoxCPM worker must block paths outside DATA_DIR and internal secret/DB paths."""
    import torch  # noqa: F401 - ensure torch stays loaded in sys.modules
    from fastapi import HTTPException

    had_soundfile = "soundfile" in sys.modules
    if not had_soundfile:
        sys.modules["soundfile"] = MagicMock()
    try:
        voxcpm_worker = importlib.import_module("app.services.voice.worker")
    finally:
        if not had_soundfile:
            sys.modules.pop("soundfile", None)

    for forbidden in [
        "/app/.env",
        "/app/app/main.py",
        "/etc/passwd",
        "/app/data/.secrets/.fernet_key",
        "/app/data/khmerdub.db",
        "/app/data/khmerdub.db-wal",
        "../.env",
    ]:
        with pytest.raises(HTTPException) as exc:
            voxcpm_worker.resolve_path(forbidden)
        assert exc.value.status_code == 403


def test_save_api_key_preserves_existing_key_when_updating_model_or_url(tmp_path):
    """Critical: Updating model/base_url with empty api_key must preserve existing key."""
    secrets_dir = tmp_path / ".secrets"
    key_file = secrets_dir / ".fernet_key"
    creds_file = secrets_dir / "credentials.enc"

    with patch.object(credentials, "SECRETS_DIR", secrets_dir), \
         patch.object(credentials, "KEY_FILE", key_file), \
         patch.object(credentials, "CREDENTIALS_FILE", creds_file), \
         patch.dict(os.environ, {}, clear=True):

        credentials.save_api_key("custom", "sk-secret-key-987654", base_url="https://api.deepseek.com/v1", model="deepseek-chat")
        assert credentials.get_api_key("custom") == "sk-secret-key-987654"

        # Update only model with empty api_key (mirrors Settings UI behavior)
        credentials.save_api_key("custom", "", base_url="https://api.deepseek.com/v1", model="deepseek-reasoner")
        assert credentials.get_api_key("custom") == "sk-secret-key-987654"
        cfg = credentials.get_provider_credentials("custom")
        assert cfg["model"] == "deepseek-reasoner"

        # Explicit empty save without model/base_url still removes the key
        credentials.save_api_key("custom", "")
        assert credentials.get_api_key("custom") is None


def test_translation_base_url_blocks_unsafe_schemes_and_metadata(client: TestClient):
    """H1: Translation endpoints must block non-HTTP(S) schemes and cloud metadata IPs."""
    for bad_url in [
        "file:///etc/passwd",
        "ftp://example.com/v1",
        "http://169.254.169.254/latest/meta-data",
        "http://metadata.google.internal/computeMetadata/v1",
    ]:
        resp = client.post(
            "/api/translation/test-connection",
            json={"provider": "custom", "api_key": "test", "base_url": bad_url, "model": "test"},
        )
        assert resp.status_code == 400


def test_downloader_is_safe_ip_blocks_ipv6_6to4_and_teredo():
    """H3: IPv6 6to4 and Teredo addresses wrapping private/loopback IPv4 must be blocked."""
    # 2002:7f00:0001::1 embeds 127.0.0.1 via 6to4
    assert is_safe_ip("2002:7f00:0001::1") is False
    # 2002:0a00:0001::1 embeds 10.0.0.1 via 6to4
    assert is_safe_ip("2002:0a00:0001::1") is False
    # Public IPv4 remains allowed
    assert is_safe_ip("93.184.216.34") is True


def test_generate_ass_escapes_override_braces():
    """M6: User subtitle text with ASS override tags must be escaped."""
    ass = generate_ass(
        cues=[SubtitleCue(sequence=1, start_time=0.0, end_time=2.0, text="Hello {\\fs999}World")],
        style_name="tiktok_yellow",
    )
    assert r"\{\fs999\}World" in ass
    assert "{\\fs999}" not in ass


def test_delete_project_storage_removes_legacy_upload_and_temp_audio(tmp_path):
    """M9: delete_project_storage must remove legacy {project_id}.mp4 and {project_id}_audio.wav."""
    from app.core.config import settings

    data_dir = tmp_path / "data"
    uploads_dir = data_dir / "uploads"
    temp_dir = data_dir / "temp"
    (data_dir / "projects").mkdir(parents=True)
    uploads_dir.mkdir(parents=True)
    temp_dir.mkdir(parents=True)

    pid = "proj_legacy_cleanup_123"
    legacy_mp4 = uploads_dir / f"{pid}.mp4"
    legacy_wav = temp_dir / f"{pid}_audio.wav"
    legacy_mp4.write_bytes(b"fake mp4")
    legacy_wav.write_bytes(b"fake wav")

    with patch.object(settings, "DATA_DIR", data_dir), \
         patch.object(settings, "UPLOADS_DIR", uploads_dir), \
         patch.object(settings, "TEMP_DIR", temp_dir):
        res = delete_project_storage(pid)
        assert res["deleted_count"] >= 2
        assert not legacy_mp4.exists()
        assert not legacy_wav.exists()


def test_voice_profile_invalid_id_returns_400_not_500(client: TestClient):
    """M11: Invalid profile IDs should return HTTP 400 instead of unhandled 500."""
    resp = client.get("/api/voices/..invalid..")
    assert resp.status_code == 400
