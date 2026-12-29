"""Application configuration, supported formats, and filesystem paths."""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from platformdirs import user_cache_dir, user_data_dir

from cadence import APP_SLUG

DEFAULT_GITHUB_REPO = "Tuborg5/Cadence"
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
    ".bmp",
    ".gif",
    ".tif",
    ".tiff",
)

DEFAULT_SETTINGS: dict[str, str] = {
    "theme": "charcoal",
    "dynamic_artwork_colors": "1",
    "volume": "80",
    "muted": "0",
    "gapless": "1",
    "exclusive_mode": "0",
    "replaygain": "off",
    "eq_enabled": "1",
    "eq_preset": "Flat",
    "eq_bands": "[0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]",
    "check_updates_on_startup": "1",
    "github_repo": DEFAULT_GITHUB_REPO,
}


def get_default_github_repo() -> str:
    """Return configured GitHub repository slug (`owner/repo`)."""
    env_override = os.environ.get(GITHUB_REPO_ENV_VAR, "").strip()
    return env_override if env_override else DEFAULT_GITHUB_REPO


def sanitized_subprocess_env(
    base_env: Mapping[str, str] | None = None,
    *,
    frozen: bool | None = None,
) -> dict[str, str]:
    """Return a copy of *base_env* stripped of PyInstaller runtime path overrides.

    When running inside a frozen PyInstaller bundle, restoring ``*_ORIG`` library
    paths (or removing entries pointing at ``sys._MEIPASS``) prevents spawned
    system binaries (``mpv``, ``pkexec``, ``xdg-open``, relaunched ``cadence``)
    from loading mismatched bundled shared libraries.
    """
    env = dict(os.environ if base_env is None else base_env)
    is_frozen = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
    if not is_frozen:
        return env

    meipass_raw = getattr(sys, "_MEIPASS", None)
    meipass = str(meipass_raw) if meipass_raw else None
    meipass_prefix = f"{meipass}{os.sep}" if meipass else None

    for var in (
        "LD_LIBRARY_PATH",
        "DYLD_LIBRARY_PATH",
        "LIBPATH",
        "QT_PLUGIN_PATH",
        "QML2_IMPORT_PATH",
    ):
        orig_key = f"{var}_ORIG"
        if orig_key in env:
            orig_val = env.pop(orig_key)
            if orig_val:
                env[var] = orig_val
            else:
                env.pop(var, None)
        elif var in env and meipass is not None and meipass_prefix is not None:
            parts = [
                p
                for p in env[var].split(os.pathsep)
                if p and p != meipass and not p.startswith(meipass_prefix)
            ]
            if parts:
                env[var] = os.pathsep.join(parts)
            else:
                env.pop(var, None)

    env.pop("_MEIPASS2", None)
    if meipass:
        for py_var in ("PYTHONHOME", "PYTHONPATH"):
            val = env.get(py_var)
            if val and meipass in val:
                env.pop(py_var, None)

    return env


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
