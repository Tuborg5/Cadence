"""Application configuration, supported formats, and filesystem paths."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from platformdirs import user_cache_dir, user_data_dir

from cadence import APP_SLUG

DEFAULT_GITHUB_REPO = "Tuborg5/MusicPlayer"
GITHUB_REPO_ENV_VAR = "CADENCE_GITHUB_REPO"

SUPPORTED_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".flac",
        ".wav",
        ".m4a",
        ".alac",
        ".mp3",
        ".ogg",
        ".oga",
        ".opus",
    }
)

COVER_BASENAMES: tuple[str, ...] = (
    "cover",
    "folder",
    "front",
    "album",
    "artwork",
)

COVER_EXTENSIONS: tuple[str, ...] = (
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
)

DEFAULT_SETTINGS: dict[str, str] = {
    "theme": "charcoal",
    "volume": "80",
    "muted": "0",
    "gapless": "1",
    "exclusive_mode": "0",
    "replaygain": "off",
    "check_updates_on_startup": "1",
    "github_repo": DEFAULT_GITHUB_REPO,
}


def get_default_github_repo() -> str:
    """Return configured GitHub repository slug (`owner/repo`)."""
    env_override = os.environ.get(GITHUB_REPO_ENV_VAR, "").strip()
    return env_override if env_override else DEFAULT_GITHUB_REPO


@dataclass(slots=True)
class AppPaths:
    """Resolved application storage paths."""

    data_dir: Path
    cache_dir: Path
    db_path: Path
    art_cache_dir: Path
    updates_dir: Path

    @classmethod
    def resolve(cls, base_dir: Path | None = None) -> AppPaths:
        """Build application paths, optionally rooted under *base_dir* for tests."""
        if base_dir is not None:
            data_dir = base_dir / "data"
            cache_dir = base_dir / "cache"
        else:
            data_dir = Path(user_data_dir(APP_SLUG, appauthor=False))
            cache_dir = Path(user_cache_dir(APP_SLUG, appauthor=False))

        art_cache_dir = cache_dir / "artwork"
        updates_dir = cache_dir / "updates"
        db_path = data_dir / "library.db"
        paths = cls(
            data_dir=data_dir,
            cache_dir=cache_dir,
            db_path=db_path,
            art_cache_dir=art_cache_dir,
            updates_dir=updates_dir,
        )
        paths.ensure()
        return paths

    def ensure(self) -> None:
        """Create required directories if they do not exist."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.art_cache_dir.mkdir(parents=True, exist_ok=True)
        self.updates_dir.mkdir(parents=True, exist_ok=True)
