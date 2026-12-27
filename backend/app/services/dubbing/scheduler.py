import hashlib
import math
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple


@dataclass
class ScheduledPiece:
    """Represents a scheduled speech segment on the dubbing timeline."""
    idx: int
    segment_order: int
    segment_id: str
    start_time: float
    end_time: float
    orig_duration: float
    raw_duration: float
    audio_path: Optional[Path] = None
    allocated_start: float = 0.0
    available_window: float = 0.0
    effective_window: float = 0.0
    required_tempo: float = 1.0
    applied_tempo: float = 1.0
    status: str = "natural"  # "natural", "speed_adjusted", "needs_optimization"
    overflow_seconds: float = 0.0
    khmer_text: str = ""
    english_text: str = ""
    is_manually_edited: bool = False
    trimmed_duration: float = 0.0
    trim_start: float = 0.0
    trim_end: float = 0.0
    has_boundary_trim: bool = False
    processed_audio_path: Optional[Path] = None
    processed_duration: float = 0.0
    scheduled_start: float = 0.0
    scheduled_end: float = 0.0
    local_overflow_seconds: float = 0.0
    alignment_delay_seconds: float = 0.0


@dataclass
class ScheduledGroup:
    """Represents a conversational phrase group sharing timeline flexibility."""
    group_index: int
    pieces: List[ScheduledPiece] = field(default_factory=list)
    group_start: float = 0.0
    group_limit: float = 0.0
    group_avail: float = 0.0
    group_speech_window: float = 0.0
    sum_raw: float = 0.0
    group_required_tempo: float = 1.0
    group_applied_tempo: float = 1.0
    group_status: str = "natural"
    group_overflow: float = 0.0


class TimelineScheduler:
    """Pure deterministic scheduling engine that partitions speech segments into
    conversational phrase groups, leverages leading/trailing inter-sentence pauses,
    adaptively calculates pitch-preserving tempo factors, and distributes group slack
    to minimize timing conflicts while strictly preserving complete speech.
    """

    def __init__(
        self,
        max_tempo: float = 1.25,
        conflict_max_tempo: Optional[float] = None,
        min_pause_seconds: float = 0.08,
        safety_margin_seconds: float = 0.05,
        max_lead_borrow_seconds: float = 0.50,
        max_trail_borrow_seconds: Optional[float] = 0.50,
        max_group_gap_seconds: float = 1.5,
        max_group_pieces: int = 20,
        max_group_span_seconds: float = 75.0,
        speech_guard: Optional[Any] = None,
    ):
        self.max_tempo = max_tempo
        self.conflict_max_tempo = conflict_max_tempo
        self.min_pause_seconds = min_pause_seconds
        self.safety_margin_seconds = safety_margin_seconds
        self.max_lead_borrow_seconds = max_lead_borrow_seconds
        self.max_trail_borrow_seconds = max_trail_borrow_seconds
        self.max_group_gap_seconds = max_group_gap_seconds
        self.max_group_pieces = max_group_pieces
        self.max_group_span_seconds = max_group_span_seconds
        self._speech_guard = speech_guard

    @property
    def speech_guard(self):
        if self._speech_guard is None:
            from app.services.dubbing.speech_guard import SpeechGuardService
            self._speech_guard = SpeechGuardService(safety_margin_seconds=0.06)
        return self._speech_guard

    def _measure_variant(
        self, item: Dict[str, Any], tempo: float, trim_active: bool,
    ) -> Tuple[Optional[Path], Optional[float]]:
        """Render once from the raw master; share exact bytes with the mixer."""
        source = item.get("audio_path")
        if not source or not Path(source).is_file():
            return None, None
        from app.services.dubbing.synchronizer import AudioSynchronizationService

        source = Path(source)
        stat = source.stat()
        signature = repr(("v2_atrim", str(source.resolve()), stat.st_size, stat.st_mtime_ns,
                          tempo, trim_active, item.get("trim_start"), item.get("trim_end")))
        digest = hashlib.sha256(signature.encode()).hexdigest()[:24]
        cache = source.parent / "timing_variants"
        cache.mkdir(parents=True, exist_ok=True)
        destination = cache / f"{digest}.wav"
        sync = AudioSynchronizationService()
        if not destination.exists():
            staging = cache / f".{digest}.{uuid.uuid4().hex}.wav"
            sync.render_speech_piece(
                source, staging, tempo_factor=tempo, apply_micro_fade=True,
                trim_start=item.get("trim_start") if trim_active else None,
                trim_end=item.get("trim_end") if trim_active else None,
            )
            staging.replace(destination)
        measured = sync.video_processor.get_audio_duration(destination)
        if measured <= 0:
            raise ValueError(f"Processed speech has no measurable duration: {destination}")
        return destination, measured

    def _simulate_group_pieces(
        self,
        g_items: List[Dict[str, Any]],
        g_limit: float,
        g_deadline: float,
        actual_g_start: float,
        group_lead_borrow: float,
        initial_overflow: float,
        tempos: Dict[int, float],
        use_trim: Dict[int, bool],
        max_refit_tempo: float,
        allow_within_cap_refit: bool = True,
    ) -> Tuple[List[ScheduledPiece], float, float]:
        """Simulate measured piece placement for one phrase group."""
        p_min = self.min_pause_seconds
        margin = self.safety_margin_seconds
        k = len(g_items)
        pieces: List[ScheduledPiece] = []
        t_sim = actual_g_start
        g_overflow = initial_overflow

        for s_idx, it in enumerate(g_items):
            ord_id = int(it.get("segment_order", s_idx + 1))
            raw = float(it.get("raw_duration", 0.0))
            trimmed = float(it.get("trimmed_duration", raw))
            trim_active = use_trim[ord_id]
            active_dur = trimmed if trim_active else raw
            orig = float(it.get("orig_duration", 0.1))
            spd = tempos[ord_id]
            dur = round((active_dur / spd) if spd > 0 else 0.0, 3)

            variant_path, measured_duration = self._measure_variant(it, spd, trim_active)
            if measured_duration is not None:
                dur = measured_duration

            st = round(max(it["start_time"] - group_lead_borrow, t_sim if s_idx == 0 else (t_sim + p_min)) * 44100) / 44100
            local_limit = float(g_items[s_idx + 1]["start_time"]) if s_idx < k - 1 else g_limit
            actual_window = max(0.05, local_limit - margin - st)
            if allow_within_cap_refit and dur > actual_window + 0.05 and 1.0 < spd < max_refit_tempo:
                # Hypothetical leading slack is unavailable when the previous
                # measured take occupies it. Fit the actual allocated window.
                spd = min(max_refit_tempo, max(spd, math.ceil(active_dur / actual_window * 100) / 100))
                tempos[ord_id] = spd
                variant_path, measured_duration = self._measure_variant(it, spd, trim_active)
                dur = measured_duration if measured_duration is not None else active_dur / spd
            end_t = st + dur
            t_sim = end_t

            local_avail = round(max(0.1, local_limit - float(it["start_time"])), 2)
            local_eff = max(0.05, round(local_avail - margin, 2))
            item_req = round(active_dur / local_eff, 2) if local_eff > 0 else 1.0

            is_outdated = bool(it.get("is_outdated", False))
            is_missing = bool(it.get("is_missing", False)) or (raw <= 0.0)

            is_overflowing_item = False
            item_overflow = 0.0
            if not is_outdated and not is_missing:
                item_excess = max(0.0, end_t - (local_limit - margin))
                if item_excess > 0.05:
                    is_overflowing_item = True
                    item_overflow = round(item_excess, 2)
                elif g_overflow > 0.05 and item_excess > 0.03:
                    is_overflowing_item = True
                    item_overflow = round(item_excess, 2)

            if is_outdated:
                status = "outdated"
                overflow = 0.0
            elif is_missing:
                status = "missing"
                overflow = 0.0
            elif is_overflowing_item:
                status = "needs_optimization"
                overflow = max(0.06, item_overflow)
            elif active_dur <= local_avail and spd <= 1.01:
                status = "natural"
                overflow = 0.0
            else:
                status = "speed_adjusted"
                overflow = 0.0

            pieces.append(
                ScheduledPiece(
                    idx=it.get("idx", s_idx),
                    segment_order=ord_id,
                    segment_id=str(it.get("segment_id", "")),
                    start_time=round(it["start_time"], 2),
                    end_time=round(it["end_time"], 2),
                    orig_duration=round(orig, 2),
                    raw_duration=round(raw, 2),
                    audio_path=it.get("audio_path"),
                    allocated_start=st,
                    available_window=local_avail,
                    effective_window=local_eff,
                    required_tempo=item_req,
                    applied_tempo=spd,
                    status=status,
                    overflow_seconds=overflow,
                    khmer_text=it.get("khmer_text", "") or "",
                    english_text=it.get("english_text", "") or "",
                    is_manually_edited=bool(it.get("is_manually_edited", False)),
                    trimmed_duration=round(trimmed, 3),
                    trim_start=it.get("trim_start", 0.0),
                    trim_end=it.get("trim_end", raw),
                    has_boundary_trim=trim_active,
                    processed_audio_path=variant_path,
                    processed_duration=dur,
                    scheduled_start=st,
                    scheduled_end=end_t,
                    local_overflow_seconds=round(max(0.0, end_t - (local_limit - margin)), 3),
                    alignment_delay_seconds=round(st - float(it["start_time"]), 3),
                )
            )

        # Use measured placement rather than the prediction from refinement.
        measured_overflow = max(0.0, round(t_sim - g_deadline, 2))
        if measured_overflow <= 0.05:
            for piece in pieces:
                if piece.status == "needs_optimization":
                    piece.status = "speed_adjusted" if piece.applied_tempo > 1 else "natural"
                    piece.overflow_seconds = 0.0
        elif not any(p.status == "needs_optimization" for p in pieces):
            valid_candidates = [p for p in pieces if p.status not in ("outdated", "missing")]
            if valid_candidates:
                overflow_candidates = sorted(
                    valid_candidates,
                    key=lambda p: (p.raw_duration - p.orig_duration),
                    reverse=True,
                )
                target_p = overflow_candidates[0]
                target_p.status = "needs_optimization"
                target_p.overflow_seconds = round(measured_overflow, 2)

        return pieces, t_sim, measured_overflow

    @staticmethod
    def _boost_conflicting_group_tempos(
        pieces: List[ScheduledPiece],
        g_items_by_order: Dict[int, Dict[str, Any]],
        tempos: Dict[int, float],
        use_trim: Dict[int, bool],
        g_overflow: float,
        conflict_cap: float,
        p_min: float = 0.08,
    ) -> bool:
        """Smoothly distribute Tier-2 speedup across conflicting pieces in an overflowing group.

        Uses critical-path chain detection and minimum-peak-tempo water-filling so that:
        - Normal/natural (1.0x) segments that fit their own slots are never penalized.
        - Segments before an idle slack gap that do not contribute to group overflow are left untouched.
        - Overflowing segments share the needed time reduction at the lowest possible uniform tempo
          ceiling instead of spiking individual segments to abrupt 2.0x+ speeds.
        """
        all_candidates = [
            p for p in pieces
            if p.status not in ("outdated", "missing") and p.applied_tempo < conflict_cap - 1e-4
        ]
        if not all_candidates or g_overflow <= 0.05:
            return False

        # Identify the contiguous trailing chain actually pushing the group end past g_deadline.
        chain_orders = set()
        if pieces:
            chain_orders.add(pieces[-1].segment_order)
            for idx in range(len(pieces) - 1, 0, -1):
                if pieces[idx].scheduled_start <= pieces[idx - 1].scheduled_end + p_min + 0.03:
                    chain_orders.add(pieces[idx - 1].segment_order)
                else:
                    break

        chain_candidates = [p for p in all_candidates if p.segment_order in chain_orders]
        candidates = chain_candidates or all_candidates

        # First speed up only segments whose own duration exceeds their budget;
        # avoid penalizing a normal segment pushed late by an earlier overflowing segment.
        duration_over = [
            p for p in candidates
            if p.processed_duration > p.effective_window + 0.03
        ]
        if not duration_over and chain_candidates:
            # Fallback to any duration_over piece in the group if the chain has none
            duration_over = [
                p for p in all_candidates
                if p.processed_duration > p.effective_window + 0.03
            ]

        target_saving = g_overflow + 0.02

        def _water_fill(target_pieces: List[ScheduledPiece], enforce_own_cap: bool) -> bool:
            entries = []
            for p in target_pieces:
                it = g_items_by_order.get(p.segment_order)
                if not it:
                    continue
                active_dur = float(it["trimmed_duration"] if use_trim[p.segment_order] else it["raw_duration"])
                if active_dur <= 0.0:
                    continue
                curr_tempo = float(tempos[p.segment_order])
                curr_dur = p.processed_duration if p.processed_duration > 0 else (active_dur / max(1.0, curr_tempo))
                if enforce_own_cap:
                    own_needed = active_dur / max(0.20, p.effective_window - 0.02)
                    cap = min(conflict_cap, max(curr_tempo + 0.02, own_needed))
                else:
                    cap = conflict_cap
                if cap > curr_tempo + 1e-4:
                    entries.append((p.segment_order, active_dur, curr_tempo, curr_dur, cap))

            if not entries:
                return False

            def _saving_at(ceiling: float) -> float:
                total = 0.0
                for _, active_dur, curr_tempo, curr_dur, cap in entries:
                    t_new = min(cap, max(curr_tempo, ceiling))
                    total += max(0.0, curr_dur - (active_dur / t_new))
                return total

            lo = min(e[2] for e in entries)
            hi = max(e[4] for e in entries)
            if _saving_at(hi) <= target_saving:
                chosen_ceiling = hi
            else:
                for _ in range(28):
                    mid = (lo + hi) * 0.5
                    if _saving_at(mid) >= target_saving:
                        hi = mid
                    else:
                        lo = mid
                chosen_ceiling = hi

            changed = False
            for order, _, curr_tempo, _, cap in entries:
                t_raw = min(cap, max(curr_tempo, chosen_ceiling))
                if t_raw > curr_tempo + 1e-4:
                    t_rounded = min(conflict_cap, round(math.ceil(t_raw * 100.0) / 100.0, 2))
                    if t_rounded > tempos[order] + 1e-4:
                        tempos[order] = t_rounded
                        changed = True

            if not changed:
                # Guarantee forward progress if rounding produced no change
                best_order = max(entries, key=lambda e: e[4] - e[2])[0]
                bumped = min(conflict_cap, round(tempos[best_order] + 0.02, 2))
                if bumped > tempos[best_order] + 1e-4:
                    tempos[best_order] = bumped
                    changed = True
            return changed

        if duration_over:
            return _water_fill(duration_over, enforce_own_cap=True)

        local_over = [p for p in candidates if p.local_overflow_seconds > 0.03]
        if local_over:
            return _water_fill(local_over, enforce_own_cap=False)

        # Group overflow caused solely by delayed group start / cumulative gaps: distribute across active chain
        return _water_fill(candidates, enforce_own_cap=False)

    def schedule_timeline(
        self,
        items: List[Dict[str, Any]],
        target_duration: float,
        max_tempo: Optional[float] = None,
        fill_mode: str = "natural",
        conflict_max_tempo: Optional[float] = None,
    ) -> List[ScheduledGroup]:
        """Group speech items, compute timeline bounds, and calculate optimal
        adaptive speeds and timing budgets using quality-first boundary trimming
        and conversational phrase-group scheduling.
        """
        if not items:
            return []

        active_max_tempo = float(max_tempo) if max_tempo is not None else (float(self.max_tempo) if self.max_tempo is not None else 1.25)
        active_max_tempo = min(8.0, max(1.0, active_max_tempo))
        resolved_conflict_max = (
            float(conflict_max_tempo)
            if conflict_max_tempo is not None
            else (float(self.conflict_max_tempo) if self.conflict_max_tempo is not None else None)
        )
        effective_conflict_cap = (
            min(8.0, max(active_max_tempo, resolved_conflict_max))
            if resolved_conflict_max is not None
            else active_max_tempo
        )
        p_min = self.min_pause_seconds
        margin = self.safety_margin_seconds

        # Sort chronologically by start time and segment order
        sorted_items = sorted(
            items,
            key=lambda x: (float(x.get("start_time", 0.0)), int(x.get("segment_order", 0)))
        )

        # 1. Partition into conversational phrase groups
        raw_groups: List[List[Dict[str, Any]]] = []
        curr_g: List[Dict[str, Any]] = []

        for item in sorted_items:
            start_t = max(0.0, float(item.get("start_time", 0.0)))
            end_t = max(start_t, float(item.get("end_time", start_t + 1.0)))
            raw_dur = float(item.get("raw_duration", 0.0))
            orig_dur = max(0.1, float(item.get("orig_duration", end_t - start_t)))

            enriched_item = dict(item)
            enriched_item["start_time"] = start_t
            enriched_item["end_time"] = end_t
            enriched_item["orig_duration"] = orig_dur
            enriched_item["raw_duration"] = raw_dur

            # Safe boundary detection for TTS speech audio
            audio_p = item.get("audio_path")
            if (
                item.get("has_boundary_trim") is not None
                and item.get("trimmed_duration") is not None
            ):
                enriched_item["trimmed_duration"] = float(item["trimmed_duration"])
                enriched_item["trim_start"] = float(item.get("trim_start", 0.0))
                enriched_item["trim_end"] = float(item.get("trim_end", raw_dur))
                enriched_item["has_boundary_trim"] = bool(item["has_boundary_trim"])
            elif audio_p and Path(audio_p).exists() and Path(audio_p).is_file():
                try:
                    bound = self.speech_guard.detect_speech_boundaries(Path(audio_p))
                    if bound.raw_duration > 0:
                        enriched_item["raw_duration"] = bound.raw_duration
                    enriched_item["trimmed_duration"] = bound.trimmed_duration
                    enriched_item["trim_start"] = bound.trim_start
                    enriched_item["trim_end"] = bound.trim_end
                    enriched_item["has_boundary_trim"] = bound.has_trimming
                except Exception:
                    enriched_item["trimmed_duration"] = raw_dur
                    enriched_item["trim_start"] = 0.0
                    enriched_item["trim_end"] = raw_dur
                    enriched_item["has_boundary_trim"] = False
            else:
                enriched_item["trimmed_duration"] = raw_dur
                enriched_item["trim_start"] = 0.0
                enriched_item["trim_end"] = raw_dur
                enriched_item["has_boundary_trim"] = False

            if not curr_g:
                curr_g.append(enriched_item)
            else:
                prev_end = curr_g[-1]["end_time"]
                gap = start_t - prev_end
                span = end_t - curr_g[0]["start_time"]

                # Group if within conversational gap and bounded size.
                # Never artificially split continuous speech where gap <= min_pause_seconds unless hard ceiling reached.
                is_continuous = (gap <= self.min_pause_seconds)
                exceeds_soft_capacity = (
                    len(curr_g) >= self.max_group_pieces
                    or span > self.max_group_span_seconds
                    or gap > self.max_group_gap_seconds
                )
                exceeds_hard_capacity = (span > 85.0 or len(curr_g) >= 16)

                if (not exceeds_soft_capacity) or (is_continuous and not exceeds_hard_capacity):
                    curr_g.append(enriched_item)
                else:
                    raw_groups.append(curr_g)
                    curr_g = [enriched_item]

        if curr_g:
            raw_groups.append(curr_g)

        # 2. Analyze bounds and schedule each group with forward timeline simulation
        scheduled_groups: List[ScheduledGroup] = []
        current_timeline = 0.0

        for g_idx, g_items in enumerate(raw_groups):
            t_orig_start = g_items[0]["start_time"]
            t_orig_end = g_items[-1]["end_time"]

            # Previous and next group boundaries
            if g_idx < len(raw_groups) - 1:
                t_next_boundary = float(raw_groups[g_idx + 1][0]["start_time"])
                if target_duration > 0:
                    t_next_boundary = min(t_next_boundary, target_duration)
            else:
                t_next_boundary = target_duration if target_duration > 0 else t_orig_end

            # Prevent speech groups from spilling deep into long voice-free interludes or video outros
            # (symmetric to max_lead_borrow_seconds for preceding silence).
            # When Tier-2 conflict speedup is active, enforce tight max_trail_borrow_seconds (default 0.50s)
            # so dubbed speech finishes right where the original voice stops; in 1.25x-only Tier-1 mode,
            # allow up to 1.50s of natural trailing pause before flagging overflow.
            if self.max_trail_borrow_seconds is not None and self.max_trail_borrow_seconds >= 0.0:
                effective_trail_borrow = (
                    float(self.max_trail_borrow_seconds)
                    if effective_conflict_cap > active_max_tempo
                    else max(float(self.max_trail_borrow_seconds), 1.50)
                )
                max_allowed_end = t_orig_end + effective_trail_borrow
                if t_next_boundary > max_allowed_end:
                    t_next_boundary = max_allowed_end

            g_start = round(t_orig_start, 3)
            g_limit = round(max(g_start + 0.1, t_next_boundary), 3)
            g_avail = round(max(0.1, g_limit - g_start), 3)
            g_deadline = max(g_start + 0.05, g_limit - margin)

            k = len(g_items)
            p_total = (k - 1) * p_min
            sum_raw = sum(s["raw_duration"] for s in g_items)
            sum_trimmed = sum(s["trimmed_duration"] for s in g_items)
            g_speech_window = max(0.05, round(g_avail - p_total - margin, 3))
            req_tempo = round(sum_trimmed / g_speech_window, 3) if g_speech_window > 0 else 1.0

            # Forward-simulated placement and adaptive tempo adjustment
            if current_timeline <= g_start:
                safe_lead_gap = max(0.0, g_start - current_timeline)
                lead_borrow = min(self.max_lead_borrow_seconds, safe_lead_gap)
                actual_g_start = max(current_timeline + (p_min if current_timeline > 0 else 0.0), g_start - lead_borrow)
            else:
                actual_g_start = current_timeline + p_min

            # Quality-first initial tempo and trimming selection per item:
            # Priority A: Raw fits slot -> 1.0x, no trimming
            # Priority B: Trimmed fits slot -> 1.0x, conservative boundary trimming
            # Priority C: Pitch-preserving speed adjustment (up to 1.25x)
            tempos: Dict[int, float] = {}
            use_trim: Dict[int, bool] = {}

            for s_idx, it in enumerate(g_items):
                ord_id = int(it.get("segment_order", 0))
                raw = float(it.get("raw_duration", 0.0))
                trimmed = float(it.get("trimmed_duration", raw))
                has_trim = bool(it.get("has_boundary_trim", False))
                is_outdated = bool(it.get("is_outdated", False))
                is_missing = bool(it.get("is_missing", False)) or (raw <= 0.0)

                # Local available window before next segment or group limit
                if s_idx < k - 1:
                    local_limit = float(g_items[s_idx + 1]["start_time"])
                else:
                    local_limit = g_limit
                local_avail = round(max(0.1, local_limit - float(it["start_time"])), 2)
                local_eff = max(0.05, round(local_avail - margin, 2))

                # Safe preceding silence gap that can be borrowed without colliding with previous segment
                if s_idx > 0:
                    prev_item_end = float(g_items[s_idx - 1]["end_time"])
                    lead_gap = max(0.0, float(it["start_time"]) - prev_item_end)
                elif g_idx > 0:
                    prev_group_end = float(raw_groups[g_idx - 1][-1]["end_time"])
                    lead_gap = max(0.0, g_start - prev_group_end)
                else:
                    lead_gap = g_start
                item_lead_borrow = min(self.max_lead_borrow_seconds, lead_gap)
                tot_eff = local_eff + item_lead_borrow

                if is_outdated or is_missing:
                    tempos[ord_id] = 1.0
                    use_trim[ord_id] = False
                elif raw <= local_avail:
                    # Priority A: natural speech, untouched boundaries
                    if fill_mode == "stretch" and it.get("orig_duration", 0.0) > 0.2:
                        ratio = round(raw / float(it["orig_duration"]), 2)
                        tempos[ord_id] = max(0.50, min(1.0, ratio))
                    else:
                        tempos[ord_id] = 1.0
                    use_trim[ord_id] = False
                elif has_trim and trimmed <= local_avail:
                    # Priority B: safe boundary trimming preserves 1.0x natural speed!
                    tempos[ord_id] = 1.0
                    use_trim[ord_id] = True
                else:
                    # Priority C: gentle pitch-preserving speed adjustment
                    use_trim[ord_id] = has_trim
                    base_dur = trimmed if has_trim else raw
                    needed = round(base_dur / tot_eff, 2)
                    tempos[ord_id] = min(active_max_tempo, max(1.01, needed))

            # Iterative refinement to fit within g_deadline
            group_lead_borrow = 0.0
            t_sim_refined = actual_g_start
            for _ in range(12):
                t_sim = actual_g_start
                for s_idx, it in enumerate(g_items):
                    ord_id = int(it.get("segment_order", 0))
                    raw = float(it.get("raw_duration", 0.0))
                    trimmed = float(it.get("trimmed_duration", raw))
                    active_dur = trimmed if use_trim[ord_id] else raw
                    spd = tempos[ord_id]
                    dur = (active_dur / spd) if spd > 0 else 0.0

                    st = max(it["start_time"] - group_lead_borrow, t_sim if s_idx == 0 else (t_sim + p_min))
                    t_sim = st + dur

                t_sim_refined = t_sim
                if t_sim > g_deadline:
                    if group_lead_borrow < self.max_lead_borrow_seconds:
                        group_lead_borrow = min(self.max_lead_borrow_seconds, round(group_lead_borrow + 0.10, 2))
                    else:
                        # As last resort, enable boundary trimming on items that support it
                        can_trim = [
                            it for it in g_items
                            if it.get("has_boundary_trim") and not use_trim[int(it.get("segment_order", 0))]
                        ]
                        if can_trim:
                            for it in can_trim:
                                use_trim[int(it.get("segment_order", 0))] = True
                        else:
                            can_speed_up = [
                                it for it in g_items
                                if 1.0 < tempos[int(it.get("segment_order", 0))] < active_max_tempo
                            ]
                            if can_speed_up:
                                for it in can_speed_up:
                                    ord_id = int(it.get("segment_order", 0))
                                    tempos[ord_id] = min(active_max_tempo, round(tempos[ord_id] + 0.05, 2))
                            else:
                                break
                else:
                    break

            # Final simulation and piece creation
            initial_overflow = max(0.0, round(t_sim_refined - g_deadline, 2)) if t_sim_refined > g_deadline else 0.0
            pieces, t_sim, g_overflow = self._simulate_group_pieces(
                g_items=g_items,
                g_limit=g_limit,
                g_deadline=g_deadline,
                actual_g_start=actual_g_start,
                group_lead_borrow=group_lead_borrow,
                initial_overflow=initial_overflow,
                tempos=tempos,
                use_trim=use_trim,
                max_refit_tempo=active_max_tempo,
                allow_within_cap_refit=True,
            )

            # Tier-2 conflict resolution: only speed up segments causing remaining conflicts.
            if effective_conflict_cap > active_max_tempo and g_overflow > 0.05:
                g_items_by_order = {
                    int(it.get("segment_order", s_idx + 1)): it
                    for s_idx, it in enumerate(g_items)
                }
                for _ in range(max(10, len(g_items) + 6)):
                    if not self._boost_conflicting_group_tempos(
                        pieces=pieces,
                        g_items_by_order=g_items_by_order,
                        tempos=tempos,
                        use_trim=use_trim,
                        g_overflow=g_overflow,
                        conflict_cap=effective_conflict_cap,
                        p_min=p_min,
                    ):
                        break
                    pieces, t_sim, g_overflow = self._simulate_group_pieces(
                        g_items=g_items,
                        g_limit=g_limit,
                        g_deadline=g_deadline,
                        actual_g_start=actual_g_start,
                        group_lead_borrow=group_lead_borrow,
                        initial_overflow=g_overflow,
                        tempos=tempos,
                        use_trim=use_trim,
                        max_refit_tempo=effective_conflict_cap,
                        allow_within_cap_refit=False,
                    )
                    if g_overflow <= 0.05:
                        break

            current_timeline = t_sim
            g_overflow = max(0.0, round(t_sim - g_deadline, 2)) if t_sim > g_deadline else 0.0
            g_status = "needs_optimization" if g_overflow > 0.05 else ("speed_adjusted" if any(p.applied_tempo > 1.01 for p in pieces) else "natural")

            scheduled_groups.append(
                ScheduledGroup(
                    group_index=g_idx,
                    pieces=pieces,
                    group_start=g_start,
                    group_limit=g_limit,
                    group_avail=g_avail,
                    group_speech_window=g_speech_window,
                    sum_raw=round(sum_raw, 2),
                    group_required_tempo=round(req_tempo, 2),
                    group_applied_tempo=round(max((p.applied_tempo for p in pieces), default=1.0), 2),
                    group_status=g_status,
                    group_overflow=g_overflow,
                )
            )

        return scheduled_groups
