"""PlaybackController bridging QueueManager, AudioEngine, and LibraryDatabase."""

from __future__ import annotations

from collections.abc import Sequence

from PyQt6.QtCore import QObject, pyqtSignal

from cadence.audio.base import AudioEngine
from cadence.audio.equalizer import (
    EQ_PRESET_CUSTOM,
    EQ_PRESETS,
    detect_eq_preset,
    is_eq_flat,
    normalize_eq_bands,
    parse_eq_bands,
    serialize_eq_bands,
)
from cadence.core.models import AudioOutputStats, PlaybackState, RepeatMode, Track
from cadence.core.queue_manager import QueueManager
from cadence.library.database import LibraryDatabase


class PlaybackController(QObject):
    """Thread-safe Qt controller coordinating queue, audio backend, and persistence."""

    track_changed = pyqtSignal(object)  # Track | None
    state_changed = pyqtSignal(object)  # PlaybackState
    position_changed = pyqtSignal(float, float)  # (pos_sec, duration_sec)
    queue_changed = pyqtSignal()
    volume_changed = pyqtSignal(int, bool)  # (volume_0_100, muted)
    modes_changed = pyqtSignal(bool, object)  # (shuffle, RepeatMode)
    equalizer_changed = pyqtSignal(bool, str, list)  # (enabled, preset_name, bands_db)
    playback_error = pyqtSignal(str)

    # Internal signals marshaling callbacks from the audio engine's worker thread.
    _sig_engine_position = pyqtSignal(float, float)
    _sig_engine_state = pyqtSignal(object)
    _sig_engine_gapless_advance = pyqtSignal()
    _sig_engine_track_finished = pyqtSignal()
    _sig_engine_error = pyqtSignal(str)

    def __init__(
        self,
        engine: AudioEngine,
        db: LibraryDatabase,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._engine = engine
        self._db = db
        self.queue = QueueManager()

        self._state = PlaybackState.STOPPED
        self._position = 0.0
        self._duration = 0.0
        raw_vol = db.get_setting("volume", "80")
        try:
            self._volume = max(0, min(100, int(raw_vol or "80")))
        except (TypeError, ValueError):
            self._volume = 80
        self._muted = db.get_setting("muted", "0") == "1"
        self._gapless = db.get_setting("gapless", "1") == "1"
        self._exclusive = db.get_setting("exclusive_mode", "0") == "1"
        self._replaygain = db.get_setting("replaygain", "off")
        self._eq_enabled = db.get_setting("eq_enabled", "1") == "1"
        self._eq_bands = parse_eq_bands(db.get_setting("eq_bands", ""))
        self._eq_preset = detect_eq_preset(self._eq_bands)

        # Marshal audio-thread callbacks onto the Qt main thread via queued signals.
        self._sig_engine_position.connect(self._on_position)
        self._sig_engine_state.connect(self._on_state)
        self._sig_engine_gapless_advance.connect(self._on_gapless_advance)
        self._sig_engine_track_finished.connect(self._on_track_finished)
        self._sig_engine_error.connect(self.playback_error)

        self._engine.on_position = lambda p, d: self._sig_engine_position.emit(p, d)
        self._engine.on_state_change = lambda s: self._sig_engine_state.emit(s)
        self._engine.on_gapless_advance = lambda: self._sig_engine_gapless_advance.emit()
        self._engine.on_track_finished = lambda: self._sig_engine_track_finished.emit()
        self._engine.on_error = lambda msg: self._sig_engine_error.emit(msg)

        # Apply persisted backend settings.
        self._engine.set_volume(self._volume)
        self._engine.set_mute(self._muted)
        self._engine.set_gapless(self._gapless)
        self._engine.set_exclusive_mode(self._exclusive)
        self._engine.set_replaygain(self._replaygain)
        self._engine.set_equalizer(self._eq_enabled, self._eq_bands)

        self._restore_queue()

    @property
    def backend_name(self) -> str:
        return self._engine.backend_name

    @property
    def state(self) -> PlaybackState:
        return self._state

    @property
    def volume(self) -> int:
        return self._volume

    @property
    def muted(self) -> bool:
        return self._muted

    @property
    def eq_enabled(self) -> bool:
        return self._eq_enabled

    @property
    def eq_preset(self) -> str:
        return self._eq_preset

    @property
    def eq_bands(self) -> list[float]:
        return list(self._eq_bands)

    @property
    def eq_is_active(self) -> bool:
        return self._eq_enabled and not is_eq_flat(self._eq_bands)

    @property
    def current_track(self) -> Track | None:
        return self.queue.current_track()

    @property
    def position(self) -> float:
        return self._position

    @property
    def duration(self) -> float:
        if self._duration > 0:
            return self._duration
        cur = self.queue.current_track()
        return cur.duration if cur else 0.0

    def get_output_specs(self) -> AudioOutputStats:
        return self._engine.get_output_specs()

    # ── Queue & Playback Actions ─────────────────────────────────────────────

    def play_tracks(
        self,
        tracks: Sequence[Track],
        start_index: int = 0,
        shuffle: bool | None = None,
        random_start: bool | None = None,
    ) -> None:
        if not tracks:
            return
        if shuffle is not None:
            self.queue.set_shuffle(shuffle)
            self.modes_changed.emit(self.queue.shuffle, self.queue.repeat_mode)
        use_random = (shuffle is True and start_index == 0) if random_start is None else random_start
        track = self.queue.set_queue(tracks, start_index=start_index, random_start=use_random)
        self._start_current(track)
        self.queue_changed.emit()
        self._persist_queue()

    def play_queue_index(self, index: int) -> None:
        track = self.queue.jump_to(index)
        if track is not None:
            self._start_current(track)
            self.queue_changed.emit()
            self._persist_queue()

    def enqueue_next(self, track: Track) -> None:
        was_empty = self.queue.current_track() is None
        self.queue.enqueue_next(track)
        if was_empty:
            self._start_current(self.queue.current_track())
        else:
            self._sync_gapless_next()
        self.queue_changed.emit()
        self._persist_queue()

    def enqueue_end(self, track: Track) -> None:
        was_empty = self.queue.current_track() is None
        self.queue.enqueue_end(track)
        if was_empty:
            self._start_current(self.queue.current_track())
        else:
            self._sync_gapless_next()
        self.queue_changed.emit()
        self._persist_queue()

    def remove_from_queue(self, index: int) -> None:
        was_current = self.queue.remove_at(index)
        if was_current:
            cur = self.queue.current_track()
            if cur is None:
                self.stop()
            elif self._state in (PlaybackState.PLAYING, PlaybackState.LOADING):
                self._start_current(cur)
            else:
                self.track_changed.emit(cur)
        else:
            self._sync_gapless_next()
        self.queue_changed.emit()
        self._persist_queue()

    def move_queue_item(self, from_idx: int, to_idx: int) -> None:
        self.queue.move(from_idx, to_idx)
        self._sync_gapless_next()
        self.queue_changed.emit()
        self._persist_queue()

    def move_queue_playback_item(self, from_row: int, to_row: int) -> None:
        self.queue.move_in_playback_order(from_row, to_row)
        self._sync_gapless_next()
        self.queue_changed.emit()
        self._persist_queue()

    def clear_queue(self) -> None:
        self.queue.clear()
        self.stop()
        self.track_changed.emit(None)
        self.queue_changed.emit()
        self._persist_queue()

    def toggle_play_pause(self) -> None:
        if self._state == PlaybackState.STOPPED:
            cur = self.queue.current_track()
            if cur is not None:
                self._start_current(cur)
            return
        self._engine.toggle_pause()

    def stop(self) -> None:
        self._engine.stop()
        self._position = 0.0
        self._duration = 0.0
        self._state = PlaybackState.STOPPED
        self.state_changed.emit(PlaybackState.STOPPED)
        self.position_changed.emit(0.0, self.duration)

    def next_track(self) -> None:
        nxt = self.queue.next_track(manual=True)
        if nxt is not None:
            self._start_current(nxt)
            self.queue_changed.emit()
            self._persist_queue()

    def previous_track(self) -> None:
        prev, restart_only = self.queue.previous_track(self._position)
        if prev is None:
            return
        if restart_only and self._state in (PlaybackState.PLAYING, PlaybackState.PAUSED):
            self.seek(0.0)
        else:
            self._start_current(prev)
            self.queue_changed.emit()
            self._persist_queue()

    def seek(self, position_sec: float) -> None:
        self._position = max(0.0, position_sec)
        self._engine.seek(self._position)
        self.position_changed.emit(self._position, self.duration)

    def set_volume(self, volume: int, persist: bool = True) -> None:
        clamped = max(0, min(100, int(volume)))
        self._volume = clamped
        if self._muted and clamped > 0:
            self._muted = False
            self._engine.set_mute(False)
            if persist:
                self._db.set_setting("muted", "0")
        self._engine.set_volume(clamped)
        if persist:
            self._db.set_setting("volume", str(clamped))
        self.volume_changed.emit(self._volume, self._muted)

    def toggle_mute(self) -> None:
        self._muted = not self._muted
        self._engine.set_mute(self._muted)
        self._db.set_setting("muted", "1" if self._muted else "0")
        self.volume_changed.emit(self._volume, self._muted)

    def toggle_shuffle(self) -> None:
        self.queue.set_shuffle(not self.queue.shuffle)
        self._sync_gapless_next()
        self.modes_changed.emit(self.queue.shuffle, self.queue.repeat_mode)
        self.queue_changed.emit()
        self._persist_queue()

    def cycle_repeat(self) -> None:
        mode = self.queue.cycle_repeat()
        self._sync_gapless_next()
        self.modes_changed.emit(self.queue.shuffle, mode)
        self._persist_queue()

    # ── Audio Settings ───────────────────────────────────────────────────────

    def set_gapless(self, enabled: bool) -> None:
        self._gapless = bool(enabled)
        self._engine.set_gapless(self._gapless)
        self._db.set_setting("gapless", "1" if self._gapless else "0")
        self._sync_gapless_next()

    def set_exclusive_mode(self, enabled: bool) -> None:
        self._exclusive = bool(enabled)
        self._engine.set_exclusive_mode(self._exclusive)
        self._db.set_setting("exclusive_mode", "1" if self._exclusive else "0")

    def set_replaygain(self, mode: str) -> None:
        self._replaygain = mode
        self._engine.set_replaygain(mode)
        self._db.set_setting("replaygain", mode)

    # ── Equalizer ────────────────────────────────────────────────────────────

    def set_eq_enabled(self, enabled: bool) -> None:
        self._eq_enabled = bool(enabled)
        self._engine.set_equalizer(self._eq_enabled, self._eq_bands)
        self._db.set_setting("eq_enabled", "1" if self._eq_enabled else "0")
        self.equalizer_changed.emit(self._eq_enabled, self._eq_preset, list(self._eq_bands))

    def set_eq_band(self, index: int, gain_db: float, persist: bool = True) -> None:
        if not (0 <= index < len(self._eq_bands)):
            return
        updated = list(self._eq_bands)
        updated[index] = gain_db
        self.set_eq_bands(updated, persist=persist)

    def set_eq_bands(
        self,
        bands_db: Sequence[float],
        preset_name: str | None = None,
        persist: bool = True,
    ) -> None:
        norm = normalize_eq_bands(bands_db)
        resolved_preset = preset_name if preset_name in EQ_PRESETS else detect_eq_preset(norm)
        if preset_name == EQ_PRESET_CUSTOM:
            resolved_preset = EQ_PRESET_CUSTOM
        self._eq_bands = norm
        self._eq_preset = resolved_preset
        self._engine.set_equalizer(self._eq_enabled, self._eq_bands)
        if persist:
            self._db.set_setting("eq_bands", serialize_eq_bands(self._eq_bands))
            self._db.set_setting("eq_preset", self._eq_preset)
        self.equalizer_changed.emit(self._eq_enabled, self._eq_preset, list(self._eq_bands))

    def apply_eq_preset(self, preset_name: str) -> None:
        values = EQ_PRESETS.get(preset_name)
        if values is None:
            return
        self.set_eq_bands(values, preset_name=preset_name, persist=True)

    def reset_eq(self) -> None:
        self.apply_eq_preset("Flat")

    def shutdown(self) -> None:
        self._persist_queue()
        self._engine.shutdown()

    # ── Internals ────────────────────────────────────────────────────────────

    def _start_current(self, track: Track | None) -> None:
        if track is None:
            self.stop()
            self.track_changed.emit(None)
            return
        self._position = 0.0
        self._duration = track.duration
        self.track_changed.emit(track)
        self.position_changed.emit(0.0, track.duration)
        self._engine.play(track.file_path)
        self._sync_gapless_next()

    def _sync_gapless_next(self) -> None:
        if not self._gapless:
            self._engine.set_next_track(None)
            return
        nxt = self.queue.peek_next()
        self._engine.set_next_track(nxt.file_path if nxt else None)

    def _on_position(self, pos: float, dur: float) -> None:
        self._position = pos
        if dur > 0:
            self._duration = dur
        self.position_changed.emit(self._position, self.duration)

    def _on_state(self, state: PlaybackState) -> None:
        self._state = state
        self.state_changed.emit(state)

    def _on_gapless_advance(self) -> None:
        advanced = self.queue.commit_advance()
        if advanced is None:
            return
        self._position = 0.0
        self._duration = advanced.duration
        self.track_changed.emit(advanced)
        self.queue_changed.emit()
        self._sync_gapless_next()
        self._persist_queue()

    def _on_track_finished(self) -> None:
        nxt = self.queue.commit_advance()
        if nxt is not None:
            self._start_current(nxt)
            self.queue_changed.emit()
            self._persist_queue()
        else:
            self.stop()

    def _persist_queue(self) -> None:
        ids = [t.id for t in self.queue.tracks if t.id is not None]
        self._db.save_queue_state(
            ids,
            self.queue.current_index,
            self.queue.shuffle,
            self.queue.repeat_mode,
        )

    def _restore_queue(self) -> None:
        ids, current_idx, shuffle, repeat_mode = self._db.load_queue_state()
        self.queue.set_repeat_mode(repeat_mode)
        if ids:
            target_id = ids[current_idx] if 0 <= current_idx < len(ids) else None
            tracks = self._db.get_tracks_by_ids(ids)
            if tracks:
                resolved_idx = max(0, min(current_idx, len(tracks) - 1))
                if target_id is not None:
                    for idx, track in enumerate(tracks):
                        if track.id == target_id:
                            resolved_idx = idx
                            break
                self.queue.set_queue(tracks, start_index=resolved_idx)
        self.queue.set_shuffle(shuffle)
