"""Domain dataclasses and formatting helpers."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class RepeatMode(str, Enum):
    """Playback repeat behavior."""

    OFF = "off"
    ALL = "all"
    ONE = "one"

    def next_mode(self) -> RepeatMode:
        order = (RepeatMode.OFF, RepeatMode.ALL, RepeatMode.ONE)
        return order[(order.index(self) + 1) % len(order)]


class PlaybackState(str, Enum):
    """Current transport playback state."""

    STOPPED = "stopped"
    LOADING = "loading"
    PLAYING = "playing"
    PAUSED = "paused"


def format_duration(seconds: float | None) -> str:
    """Format seconds as tabular ``MM:SS`` or ``H:MM:SS``."""
    if seconds is None or seconds < 0:
        return "--:--"
    total = int(round(seconds))
    hours, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def format_sample_rate(sample_rate: int | None) -> str:
    """Format sample rate Hz into compact kHz display."""
    if not sample_rate or sample_rate <= 0:
        return "— kHz"
    khz = sample_rate / 1000.0
    if khz.is_integer():
        return f"{int(khz)} kHz"
    return f"{khz:.1f} kHz"


def format_bitrate(bitrate_bps: int | None) -> str:
    """Format bitrate in bits/sec into ``XXX kbps``."""
    if not bitrate_bps or bitrate_bps <= 0:
        return "— kbps"
    kbps = int(round(bitrate_bps / 1000.0))
    return f"{kbps} kbps"


@dataclass(slots=True)
class Track:
    """Indexed audio track."""

    id: int | None
    file_path: str
    title: str
    artist: str
    album_artist: str
    album: str
    track_number: int | None = None
    disc_number: int | None = None
    year: int | None = None
    genre: str = ""
    duration: float = 0.0
    codec: str = "UNKNOWN"
    sample_rate: int | None = None
    bit_depth: int | None = None
    bitrate: int | None = None
    channels: int | None = None
    file_size: int = 0
    mtime: float = 0.0
    artwork_hash: str | None = None
    folder_id: int | None = None

    @property
    def is_hires(self) -> bool:
        """True for 24-bit+ or >48 kHz audio."""
        return (self.bit_depth or 0) >= 24 or (self.sample_rate or 0) > 48000

    @property
    def spec_badge_text(self) -> str:
        """Prominent hardware spec readout (e.g., ``FLAC • 24-BIT / 96 kHz``)."""
        codec = (self.codec or "AUDIO").upper()
        if self.bit_depth and self.bit_depth > 0:
            return f"{codec} • {self.bit_depth}-BIT / {format_sample_rate(self.sample_rate)}"
        if self.bitrate and self.bitrate > 0:
            return f"{codec} • {format_bitrate(self.bitrate)} / {format_sample_rate(self.sample_rate)}"
        return f"{codec} • {format_sample_rate(self.sample_rate)}"

    @property
    def spec_short_text(self) -> str:
        """Compact table cell readout (e.g., ``FLAC 24/96`` or ``MP3 320k``)."""
        codec = (self.codec or "—").upper()
        if self.bit_depth and self.bit_depth > 0 and self.sample_rate:
            khz = self.sample_rate / 1000.0
            khz_str = f"{int(khz)}" if khz.is_integer() else f"{khz:.1f}"
            return f"{codec} {self.bit_depth}/{khz_str}"
        if self.bitrate and self.bitrate > 0:
            return f"{codec} {int(round(self.bitrate / 1000.0))}k"
        return codec


@dataclass(slots=True)
class Album:
    """Aggregated album view model."""

    album: str
    artist: str
    year: int | None
    track_count: int
    total_duration: float
    artwork_hash: str | None
    codec_summary: str
    is_hires: bool = False


@dataclass(slots=True)
class Artist:
    """Aggregated artist view model."""

    name: str
    album_count: int
    track_count: int
    artwork_hash: str | None = None


@dataclass(slots=True)
class Playlist:
    """User-created custom playlist."""

    id: int
    name: str
    track_count: int = 0
    total_duration: float = 0.0
    created_at: float = 0.0
    updated_at: float = 0.0


@dataclass(slots=True)
class FolderEntry:
    """Watched local music folder."""

    id: int
    path: str
    added_at: float


@dataclass(slots=True)
class LibraryStats:
    """High-level summary counts for the local library."""

    track_count: int
    album_count: int
    artist_count: int
    total_duration: float
    hires_count: int


@dataclass(slots=True)
class ScanProgress:
    """Incremental scan progress snapshot."""

    current_file: str
    processed: int
    total: int
    added: int
    updated: int
    skipped: int
    failed: int


@dataclass(slots=True)
class ScanResult:
    """Final result of a library scan."""

    total_seen: int
    added: int
    updated: int
    skipped: int
    removed: int
    failed: int
    cancelled: bool = False


@dataclass(slots=True)
class AudioOutputStats:
    """Runtime output properties queried from the audio backend."""

    backend_name: str
    sample_rate: int | None = None
    sample_format: str | None = None
    channels: int | None = None
    exclusive_mode: bool = False
    gapless_enabled: bool = True


@dataclass(slots=True)
class ReleaseAsset:
    """A downloadable binary asset attached to a GitHub release."""

    name: str
    download_url: str
    size: int
    content_type: str = ""
    sha256: str | None = None
    checksum_url: str | None = None


@dataclass(slots=True)
class ReleaseInfo:
    """Parsed metadata from GitHub Releases ``/releases/latest``."""

    tag_name: str
    version: str
    name: str
    body: str
    summary: str
    html_url: str
    published_at: str
    assets: list[ReleaseAsset] = field(default_factory=list)


@dataclass(slots=True)
class UpdateCheckResult:
    """Outcome of checking GitHub for a newer release."""

    status: str  # "up_to_date" | "update_available" | "silent_error" | "error"
    current_version: str
    update_available: bool = False
    release: ReleaseInfo | None = None
    selected_asset: ReleaseAsset | None = None
    message: str = ""


@dataclass(slots=True)
class ApplyResult:
    """Outcome of applying a downloaded update package."""

    success: bool
    should_quit: bool
    message: str
    file_path: str = ""
