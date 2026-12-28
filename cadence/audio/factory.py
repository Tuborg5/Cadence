"""Audio engine factory selecting libmpv, GStreamer fallback, or Null engine."""

from __future__ import annotations

import logging

from collections.abc import Sequence

from cadence.audio.base import AudioBackendError, AudioEngine
from cadence.audio.equalizer import normalize_eq_bands
from cadence.core.models import AudioOutputStats, PlaybackState

logger = logging.getLogger(__name__)


class NullAudioEngine(AudioEngine):
    """Inert fallback engine used when no native audio backend is available."""

    def __init__(self, reason: str | None = None) -> None:
        super().__init__()
        self._gapless = True
        self._eq_enabled = False
        self._eq_bands: list[float] = [0.0] * 10
        self._reason = reason

    @property
    def backend_name(self) -> str:
        return "Null (No Audio Backend)"

    def play(self, file_path: str) -> None:
        if self.on_error:
            if self._reason:
                self.on_error(f"No audio backend available ({self._reason}).")
            else:
                self.on_error("No audio backend available (install libmpv or GStreamer).")
        if self.on_state_change:
            self.on_state_change(PlaybackState.STOPPED)

    def set_next_track(self, file_path: str | None) -> None:
        pass

    def pause(self) -> None:
        pass

    def resume(self) -> None:
        pass

    def toggle_pause(self) -> None:
        pass

    def stop(self) -> None:
        if self.on_state_change:
            self.on_state_change(PlaybackState.STOPPED)

    def seek(self, position_sec: float) -> None:
        pass

    def set_volume(self, volume: int) -> None:
        pass

    def set_mute(self, muted: bool) -> None:
        pass

    def set_gapless(self, enabled: bool) -> None:
        self._gapless = bool(enabled)

    def set_exclusive_mode(self, enabled: bool) -> None:
        pass

    def set_replaygain(self, mode: str) -> None:
        pass

    def set_equalizer(self, enabled: bool, bands_db: Sequence[float]) -> None:
        self._eq_enabled = bool(enabled)
        self._eq_bands = normalize_eq_bands(bands_db)

    def get_output_specs(self) -> AudioOutputStats:
        return AudioOutputStats(backend_name=self.backend_name, gapless_enabled=self._gapless)

    def shutdown(self) -> None:
        pass


def create_audio_engine(audio_output: str | None = None, prefer: str = "mpv") -> AudioEngine:
    """Create the best available native audio playback engine."""
    order = ["mpv", "mpv_ipc", "gst"] if prefer == "mpv" else ["gst", "mpv", "mpv_ipc"]
    errors: list[str] = []
    for backend in order:
        try:
            if backend == "mpv":
                from cadence.audio.mpv_engine import MpvAudioEngine

                engine: AudioEngine = MpvAudioEngine(audio_output=audio_output)
                logger.info("Initialized audio engine: %s", engine.backend_name)
                return engine
            if backend == "mpv_ipc":
                from cadence.audio.mpv_ipc_engine import MpvIpcAudioEngine

                engine = MpvIpcAudioEngine(audio_output=audio_output)
                logger.info("Initialized audio engine: %s", engine.backend_name)
                return engine
            if backend == "gst":
                from cadence.audio.gst_engine import GStreamerAudioEngine

                engine = GStreamerAudioEngine()
                logger.info("Initialized audio engine: %s", engine.backend_name)
                return engine
        except AudioBackendError as exc:
            logger.warning("Audio backend '%s' unavailable: %s", backend, exc)
            errors.append(f"{backend}: {exc}")

    reason = "; ".join(errors) if errors else None
    logger.error("Falling back to NullAudioEngine%s.", f" ({reason})" if reason else "")
    return NullAudioEngine(reason=reason)
