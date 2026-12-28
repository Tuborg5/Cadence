"""Abstract audio engine interface shared by all playback backends."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable, Sequence

from cadence.core.models import AudioOutputStats, PlaybackState


class AudioBackendError(RuntimeError):
    """Raised when an audio backend cannot initialize or execute a command."""


class AudioEngine(ABC):
    """Decoupled interface for native high-resolution audio playback."""

    def __init__(self) -> None:
        self.on_position: Callable[[float, float], None] | None = None
        self.on_state_change: Callable[[PlaybackState], None] | None = None
        self.on_gapless_advance: Callable[[], None] | None = None
        self.on_track_finished: Callable[[], None] | None = None
        self.on_error: Callable[[str], None] | None = None

    @property
    @abstractmethod
    def backend_name(self) -> str:
        """Human-readable backend identifier (e.g., ``libmpv``)."""

    @abstractmethod
    def play(self, file_path: str) -> None:
        """Immediately load and play *file_path*, replacing the active stream."""

    @abstractmethod
    def set_next_track(self, file_path: str | None) -> None:
        """Preload *file_path* for sample-accurate gapless transition, or clear."""

    @abstractmethod
    def pause(self) -> None:
        """Pause playback."""

    @abstractmethod
    def resume(self) -> None:
        """Resume playback."""

    @abstractmethod
    def toggle_pause(self) -> None:
        """Toggle between paused and playing."""

    @abstractmethod
    def stop(self) -> None:
        """Stop playback and clear active stream."""

    @abstractmethod
    def seek(self, position_sec: float) -> None:
        """Seek to an absolute position in seconds."""

    @abstractmethod
    def set_volume(self, volume: int) -> None:
        """Set output volume (0–100)."""

    @abstractmethod
    def set_mute(self, muted: bool) -> None:
        """Mute or unmute output."""

    @abstractmethod
    def set_gapless(self, enabled: bool) -> None:
        """Enable or disable gapless playback preloading."""

    @abstractmethod
    def set_exclusive_mode(self, enabled: bool) -> None:
        """Request bit-perfect exclusive hardware audio output if supported."""

    @abstractmethod
    def set_replaygain(self, mode: str) -> None:
        """Set ReplayGain mode: ``"off"``, ``"track"``, or ``"album"``."""

    @abstractmethod
    def set_equalizer(self, enabled: bool, bands_db: Sequence[float]) -> None:
        """Configure the 10-band graphic equalizer (gains in dB)."""

    @abstractmethod
    def get_output_specs(self) -> AudioOutputStats:
        """Query current native sample rate, format, and channel count."""

    @abstractmethod
    def shutdown(self) -> None:
        """Release all native audio resources and stop background threads."""
