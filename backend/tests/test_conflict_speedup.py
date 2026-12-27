"""Tests for selective per-segment conflict speedup during voice clone dubbing."""
import subprocess
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from app.core.config import settings
from app.models.project import (
    GeneratedAudio,
    Project,
    ProjectStatus,
    TranscriptSegment,
    TranslationSegment,
    Video,
)
from app.services.dubbing.duration_repair import DurationRepairService
from app.services.dubbing.pipeline import DubbingPipeline
from app.services.dubbing.scheduler import TimelineScheduler
from app.services.video.ffmpeg import FFmpegVideoProcessor


def _make_wav(path: Path, duration_seconds: float, freq: int = 440) -> Path:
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
            f"sine=frequency={freq}:duration={duration_seconds}",
            str(path),
        ],
        check=True,
    )
    return path


def _make_mp4(path: Path, duration_seconds: float) -> Path:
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
            f"color=c=blue:s=320x240:d={duration_seconds}",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:duration={duration_seconds}",
            "-c:v",
            "libx264",
            "-t",
            str(duration_seconds),
            str(path),
        ],
        check=True,
    )
    return path


def test_only_conflicting_segment_accelerates_above_1_25x(tmp_path: Path):
    """Normal segments remain at 1.0x while only the conflicting segment speeds up."""
    wav1 = _make_wav(tmp_path / "seg1.wav", 1.5, 440)
    wav2 = _make_wav(tmp_path / "seg2.wav", 9.0, 520)
    wav3 = _make_wav(tmp_path / "seg3.wav", 1.4, 600)

    items = [
        {
            "segment_order": 1,
            "segment_id": "s1",
            "start_time": 0.0,
            "end_time": 2.0,
            "orig_duration": 2.0,
            "raw_duration": 1.5,
            "audio_path": wav1,
        },
        {
            "segment_order": 2,
            "segment_id": "s2",
            "start_time": 2.2,
            "end_time": 4.7,
            "orig_duration": 2.5,
            "raw_duration": 9.0,
            "audio_path": wav2,
        },
        {
            "segment_order": 3,
            "segment_id": "s3",
            "start_time": 5.0,
            "end_time": 7.0,
            "orig_duration": 2.0,
            "raw_duration": 1.4,
            "audio_path": wav3,
        },
    ]

    scheduler = TimelineScheduler(max_tempo=1.25, conflict_max_tempo=6.0)
    groups = scheduler.schedule_timeline(items, target_duration=7.5)
    pieces = {p.segment_order: p for g in groups for p in g.pieces}

    assert pieces[1].applied_tempo == 1.0
    assert pieces[1].status == "natural"
    assert pieces[1].overflow_seconds == 0.0

    assert pieces[3].applied_tempo == 1.0
    assert pieces[3].status == "natural"
    assert pieces[3].overflow_seconds == 0.0

    # Conflicting segment accelerates beyond 2.0x via chained atempo without failing
    assert pieces[2].applied_tempo > 2.0
    assert pieces[2].status == "speed_adjusted"
    assert pieces[2].overflow_seconds == 0.0
    assert pieces[2].processed_audio_path is not None
    measured = FFmpegVideoProcessor().get_audio_duration(pieces[2].processed_audio_path)
    assert measured <= 4.35


def test_multiple_conflicting_segments_share_speedup_fairly(tmp_path: Path):
    """When two adjacent segments both conflict, each scales to its own slot proportionally."""
    wav1 = _make_wav(tmp_path / "m1.wav", 4.0, 440)
    wav2 = _make_wav(tmp_path / "m2.wav", 4.0, 520)

    items = [
        {
            "segment_order": 1,
            "segment_id": "m1",
            "start_time": 0.0,
            "end_time": 2.0,
            "orig_duration": 2.0,
            "raw_duration": 4.0,
            "audio_path": wav1,
        },
        {
            "segment_order": 2,
            "segment_id": "m2",
            "start_time": 2.1,
            "end_time": 4.2,
            "orig_duration": 2.1,
            "raw_duration": 4.0,
            "audio_path": wav2,
        },
    ]

    scheduler = TimelineScheduler(max_tempo=1.25, conflict_max_tempo=6.0)
    groups = scheduler.schedule_timeline(items, target_duration=4.5)
    pieces = [p for g in groups for p in g.pieces]

    assert all(p.status == "speed_adjusted" for p in pieces)
    assert all(p.overflow_seconds == 0.0 for p in pieces)
    # Neither piece should be crushed to >= 4.0x while leaving the other at 1.25x
    assert all(1.7 <= p.applied_tempo <= 2.6 for p in pieces)


def test_sync_and_pipeline_resolve_voxcpm_conflict_with_chained_atempo(
    db_session, tmp_path: Path, monkeypatch
):
    """DubbingPipeline exports cleanly even under strict_validation when conflict_max_tempo is set."""
    monkeypatch.setattr(settings, "DATA_DIR", tmp_path)

    video_path = _make_mp4(tmp_path / "source.mp4", 8.0)
    wav_normal = _make_wav(tmp_path / "u1.wav", 1.2, 440)
    wav_conflict = _make_wav(tmp_path / "u2.wav", 6.0, 520)

    project = Project(
        title="VoxCPM Conflict Auto-Speedup",
        status=ProjectStatus.VOICE_GENERATED,
        tts_provider="voxcpm",
        tts_voice="voice-clone-1",
        pipeline_version="v2.3",
    )
    db_session.add(project)
    db_session.flush()

    db_session.add(
        Video(
            project_id=project.id,
            filename="source.mp4",
            file_path=str(video_path),
            file_size_bytes=video_path.stat().st_size,
            duration_seconds=8.0,
        )
    )
    t1 = TranscriptSegment(
        project_id=project.id, segment_order=1, start_time=0.0, end_time=2.0, text="Hello there"
    )
    t2 = TranscriptSegment(
        project_id=project.id,
        segment_order=2,
        start_time=2.5,
        end_time=5.0,
        text="A much longer sentence when translated and cloned in Khmer",
    )
    db_session.add_all([t1, t2])
    db_session.flush()

    tr1 = TranslationSegment(
        project_id=project.id,
        transcript_segment_id=t1.id,
        segment_order=1,
        start_time=0.0,
        end_time=2.0,
        khmer_text="សួស្តី",
    )
    tr2 = TranslationSegment(
        project_id=project.id,
        transcript_segment_id=t2.id,
        segment_order=2,
        start_time=2.5,
        end_time=5.0,
        khmer_text="ប្រយោគវែងជាងពេលដើមបន្តិចប៉ុន្តែត្រូវរក្សាពាក្យទាំងអស់",
    )
    db_session.add_all([tr1, tr2])
    db_session.flush()

    db_session.add_all([
        GeneratedAudio(
            project_id=project.id,
            translation_segment_id=tr1.id,
            audio_path=str(wav_normal),
            duration_seconds=1.2,
            provider="voxcpm",
            voice="voice-clone-1",
        ),
        GeneratedAudio(
            project_id=project.id,
            translation_segment_id=tr2.id,
            audio_path=str(wav_conflict),
            duration_seconds=6.0,
            provider="voxcpm",
            voice="voice-clone-1",
        ),
    ])
    db_session.commit()

    result = DubbingPipeline().run(
        project.id,
        db_session,
        strict_validation=True,
        max_tempo_factor=1.25,
        conflict_max_tempo=6.0,
    )

    assert result.timing_conflicts == []
    assert result.export_result.video_path.exists()
    out_dur = FFmpegVideoProcessor().get_audio_duration(result.sync_result.timeline_path)
    assert out_dur == pytest.approx(8.0, abs=0.05)


def test_export_status_api_auto_resolves_voice_clone_conflicts(
    client, db_session, tmp_path: Path, monkeypatch
):
    """GET /export/status and POST /export auto-resolve conflicting cloned segments without blocking export."""
    monkeypatch.setattr(settings, "DATA_DIR", tmp_path)

    video_path = _make_mp4(tmp_path / "src.mp4", 4.5)
    wav1 = _make_wav(tmp_path / "api1.wav", 1.2, 440)
    wav2 = _make_wav(tmp_path / "api2.wav", 7.0, 520)

    project = Project(
        title="API Voice Clone Conflict Test",
        status=ProjectStatus.VOICE_GENERATED,
        tts_provider="voxcpm",
        tts_voice="clone-ref-abc",
        pipeline_version="v2.3",
    )
    db_session.add(project)
    db_session.flush()
    db_session.add(
        Video(
            project_id=project.id,
            filename="src.mp4",
            file_path=str(video_path),
            file_size_bytes=video_path.stat().st_size,
            duration_seconds=4.5,
        )
    )
    t1 = TranscriptSegment(project_id=project.id, segment_order=1, start_time=0.0, end_time=1.8, text="Hi")
    t2 = TranscriptSegment(project_id=project.id, segment_order=2, start_time=2.0, end_time=4.2, text="Long line")
    db_session.add_all([t1, t2])
    db_session.flush()
    tr1 = TranslationSegment(
        project_id=project.id,
        transcript_segment_id=t1.id,
        segment_order=1,
        start_time=0.0,
        end_time=1.8,
        khmer_text="សួស្តី",
    )
    tr2 = TranslationSegment(
        project_id=project.id,
        transcript_segment_id=t2.id,
        segment_order=2,
        start_time=2.0,
        end_time=4.2,
        khmer_text="ឃ្លាវែងដែលមិនត្រូវការកាត់ពាក្យទេ",
    )
    db_session.add_all([tr1, tr2])
    db_session.flush()
    db_session.add_all([
        GeneratedAudio(
            project_id=project.id,
            translation_segment_id=tr1.id,
            audio_path=str(wav1),
            duration_seconds=1.2,
            provider="voxcpm",
            voice="clone-ref-abc",
        ),
        GeneratedAudio(
            project_id=project.id,
            translation_segment_id=tr2.id,
            audio_path=str(wav2),
            duration_seconds=7.0,
            provider="voxcpm",
            voice="clone-ref-abc",
        ),
    ])
    db_session.commit()

    res = client.get(f"/api/projects/{project.id}/export/status")
    assert res.status_code == 200
    data = res.json()
    assert data["timing_conflicts"] == []
    assert data["timing_summary"]["unresolved_conflicts"] == 0
    assert data["timing_summary"]["status"] == "ready"
    schedule_by_order = {u["segment_order"]: u for u in data["timing_summary"]["schedule"]}
    assert schedule_by_order[1]["tempo_factor"] == 1.0
    assert schedule_by_order[2]["tempo_factor"] > 2.0

    with patch("app.api.endpoints.projects.process_dubbing") as mock_dub:
        export_res = client.post(f"/api/projects/{project.id}/export")
        assert export_res.status_code == 200
        assert mock_dub.called
        assert mock_dub.call_args.kwargs["conflict_max_tempo"] == 6.0


def test_duration_repair_preserves_voxcpm_wording(db_session, tmp_path: Path):
    """DurationRepairService does not rewrite/shorten VoxCPM voice-cloned segments."""
    project = Project(
        title="VoxCPM Preserve Text",
        translation_provider="custom",
        tts_provider="voxcpm",
        tts_voice="clone-ref-1",
    )
    db_session.add(project)
    db_session.flush()
    original_khmer = "ប្រយោគពេញលេញដែលត្រូវរក្សាទុកទាំងស្រុង"
    segment = TranslationSegment(
        project_id=project.id,
        segment_order=1,
        source_text="Full sentence to preserve",
        khmer_text=original_khmer,
    )
    db_session.add(segment)
    db_session.commit()

    fake_analysis = [
        Mock(
            translation_segment_id=segment.id,
            raw_duration=6.0,
            trimmed_duration=6.0,
            effective_window=2.5,
            english_text="Full sentence to preserve",
            segment_order=1,
        )
    ]
    translator = Mock(improve_translation=Mock())
    with patch("app.services.dubbing.duration_repair.get_translation_provider", return_value=translator):
        res = DurationRepairService(Mock(analyze_timeline=Mock(return_value=fake_analysis))).repair_project(
            project.id, db_session
        )

    assert res == {"attempted": 0, "updated": 0}
    translator.improve_translation.assert_not_called()
    db_session.refresh(segment)
    assert segment.khmer_text == original_khmer


def test_final_group_does_not_spill_into_silent_outro(tmp_path: Path):
    """Overflowing final segments must finish near original voice end instead of spilling into a long silent outro."""
    from app.services.dubbing.speech_guard import SpeechGuardService

    wav1 = _make_wav(tmp_path / "outro1.wav", 4.5, 440)
    wav2 = _make_wav(tmp_path / "outro2.wav", 4.5, 520)
    wav3 = _make_wav(tmp_path / "outro3.wav", 4.0, 600)

    # Original voice runs 10.0s -> 16.5s, followed by a 15.0s silent outro (target_duration=31.5s)
    items = [
        {"segment_order": 1, "segment_id": "o1", "start_time": 10.0, "end_time": 12.2, "orig_duration": 2.2, "raw_duration": 4.5, "audio_path": wav1},
        {"segment_order": 2, "segment_id": "o2", "start_time": 12.3, "end_time": 14.5, "orig_duration": 2.2, "raw_duration": 4.5, "audio_path": wav2},
        {"segment_order": 3, "segment_id": "o3", "start_time": 14.6, "end_time": 16.5, "orig_duration": 1.9, "raw_duration": 4.0, "audio_path": wav3},
    ]

    scheduler = TimelineScheduler(max_tempo=1.25, conflict_max_tempo=6.0)
    groups = scheduler.schedule_timeline(items, target_duration=31.5)
    assert len(groups) == 1
    pieces = groups[0].pieces

    # Dubbed voice must finish within 0.55s of original voice end (16.5s), leaving 17.1s..31.5s voice-free
    assert pieces[-1].scheduled_end <= 17.05
    assert all(p.overflow_seconds == 0.0 for p in pieces)

    # Verify every rendered piece is intact and non-silent
    guard = SpeechGuardService()
    for p in pieces:
        assert p.processed_audio_path is not None
        insp = guard.inspect_speech_audio(Path(p.processed_audio_path), "សួស្តី")
        assert insp.is_decodable is True
        assert insp.is_silent is False
        assert insp.duration_seconds > 0.5


def test_middle_group_does_not_spill_into_long_music_interlude(tmp_path: Path):
    """A speech group before a long musical interlude must not drift deep into the voice-free section."""
    wav1 = _make_wav(tmp_path / "mid1.wav", 4.5, 440)
    wav2 = _make_wav(tmp_path / "mid2.wav", 4.5, 520)
    wav3 = _make_wav(tmp_path / "mid3.wav", 1.5, 600)

    # Group 0 ends at 10.0s, followed by a 15.0s silent/music interlude before Group 1 at 25.0s
    items = [
        {"segment_order": 1, "segment_id": "m1", "start_time": 5.0, "end_time": 7.4, "orig_duration": 2.4, "raw_duration": 4.5, "audio_path": wav1},
        {"segment_order": 2, "segment_id": "m2", "start_time": 7.5, "end_time": 10.0, "orig_duration": 2.5, "raw_duration": 4.5, "audio_path": wav2},
        {"segment_order": 3, "segment_id": "m3", "start_time": 25.0, "end_time": 27.0, "orig_duration": 2.0, "raw_duration": 1.5, "audio_path": wav3},
    ]

    scheduler = TimelineScheduler(max_tempo=1.25, conflict_max_tempo=6.0)
    groups = scheduler.schedule_timeline(items, target_duration=30.0)
    assert len(groups) == 2

    # Group 0 must finish near 10.0s (<= 10.55s) rather than spilling into the 10s..25s interlude
    assert groups[0].pieces[-1].scheduled_end <= 10.55
    assert groups[1].pieces[0].applied_tempo == 1.0
    assert groups[1].pieces[0].scheduled_start == pytest.approx(25.0, abs=0.05)


def test_water_filling_smooths_peak_tempo_across_overflowing_group(tmp_path: Path):
    """Overflowing segments share speed reduction smoothly instead of spiking one segment past 2.0x."""
    wav1 = _make_wav(tmp_path / "wf1.wav", 4.2, 440)
    wav2 = _make_wav(tmp_path / "wf2.wav", 4.2, 520)
    wav3 = _make_wav(tmp_path / "wf3.wav", 4.0, 600)

    # 3 consecutive segments over 7.5s -> 15.0s (7.5s original span + 0.5s lead + 0.5s trail = ~8.3s budget)
    # Segment 3 alone has a tight 1.9s slot (raw 4.0s -> 2.1x if isolated),
    # while total trimmed 12.4s fits smoothly around ~1.5x when water-filled across the overflowing chain.
    items = [
        {"segment_order": 1, "segment_id": "w1", "start_time": 7.5, "end_time": 10.3, "orig_duration": 2.8, "raw_duration": 4.2, "audio_path": wav1},
        {"segment_order": 2, "segment_id": "w2", "start_time": 10.4, "end_time": 13.0, "orig_duration": 2.6, "raw_duration": 4.2, "audio_path": wav2},
        {"segment_order": 3, "segment_id": "w3", "start_time": 13.1, "end_time": 15.0, "orig_duration": 1.9, "raw_duration": 4.0, "audio_path": wav3},
    ]

    scheduler = TimelineScheduler(max_tempo=1.25, conflict_max_tempo=6.0)
    groups = scheduler.schedule_timeline(items, target_duration=25.0)
    assert len(groups) == 1
    pieces = groups[0].pieces

    assert pieces[-1].scheduled_end <= 15.55
    assert all(p.overflow_seconds == 0.0 for p in pieces)
    # Peak tempo stays smooth (< 1.75x) instead of spiking segment 3 past 2.0x
    assert max(p.applied_tempo for p in pieces) < 1.75
    assert max(p.applied_tempo for p in pieces) - min(p.applied_tempo for p in pieces) <= 0.30
