"""Audio metadata and album artwork extraction using mutagen and Pillow."""

from __future__ import annotations

import base64
import hashlib
import io
import logging
import re
from pathlib import Path
from typing import Any

from mutagen import File as MutagenFile
from mutagen.flac import FLAC, Picture
from mutagen.id3 import ID3
from mutagen.mp3 import MP3
from mutagen.mp4 import MP4
from mutagen.oggopus import OggOpus
from mutagen.oggvorbis import OggVorbis
from mutagen.wave import WAVE
from PIL import Image, UnidentifiedImageError

from cadence.config import COVER_BASENAMES, COVER_EXTENSIONS
from cadence.core.models import Track

logger = logging.getLogger(__name__)

_INT_PREFIX_RE = re.compile(r"^\s*(\d+)")
_YEAR_RE = re.compile(r"(\d{4})")
_DISC_SUBDIR_RE = re.compile(r"^(?:cd|disc|disk|d)\s*\d+\b", re.IGNORECASE)
_ARTWORK_SUBDIRS: frozenset[str] = frozenset({"artwork", "cover", "covers", "scans", "art"})
_SECONDARY_ART_KEYWORDS: tuple[str, ...] = (
    "back",
    "rear",
    "inlay",
    "tray",
    "matrix",
    "booklet",
    "disc",
    "cd",
    "inside",
)

FULL_ART_MAX_PX = 800
THUMB_ART_MAX_PX = 256


def artwork_paths(art_cache_dir: Path, artwork_hash: str) -> tuple[Path, Path]:
    """Return ``(full_path, thumb_path)`` for a cached artwork hash."""
    return (
        art_cache_dir / f"{artwork_hash}.jpg",
        art_cache_dir / f"{artwork_hash}_thumb.jpg",
    )


def _parse_int_prefix(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, (list, tuple)) and value:
        value = value[0]
    if isinstance(value, (list, tuple)) and value:
        value = value[0]
    if isinstance(value, int):
        return value if value > 0 else None
    text = str(value).strip()
    match = _INT_PREFIX_RE.match(text)
    if not match:
        return None
    num = int(match.group(1))
    return num if num > 0 else None


def _parse_year(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, (list, tuple)) and value:
        value = value[0]
    text = str(value).strip()
    match = _YEAR_RE.search(text)
    if not match:
        return None
    year = int(match.group(1))
    return year if 1000 <= year <= 2999 else None


def _first_str(mapping: Any, *keys: str) -> str:
    if mapping is None:
        return ""
    for key in keys:
        if key not in mapping:
            continue
        raw = mapping.get(key)
        if raw is None:
            continue
        if isinstance(raw, (list, tuple)):
            for item in raw:
                text = str(item).strip()
                if text:
                    return text
        else:
            text = str(raw).strip()
            if text:
                return text
    return ""


def _cache_artwork_bytes(raw_bytes: bytes, art_cache_dir: Path) -> str | None:
    """Validate, hash, resize, and store cover artwork bytes on disk."""
    if not raw_bytes:
        return None
    art_hash = hashlib.sha256(raw_bytes).hexdigest()[:24]
    full_path, thumb_path = artwork_paths(art_cache_dir, art_hash)
    if full_path.exists() and thumb_path.exists():
        return art_hash

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            if img.mode in ("RGBA", "LA", "P"):
                rgba = img.convert("RGBA")
                background = Image.new("RGB", rgba.size, (18, 19, 22))
                background.paste(rgba, mask=rgba.split()[-1])
                rgb = background
            else:
                rgb = img.convert("RGB")

            art_cache_dir.mkdir(parents=True, exist_ok=True)
            if not full_path.exists():
                full_img = rgb.copy()
                full_img.thumbnail((FULL_ART_MAX_PX, FULL_ART_MAX_PX), Image.Resampling.LANCZOS)
                full_img.save(full_path, format="JPEG", quality=90, optimize=True)
            if not thumb_path.exists():
                thumb_img = rgb.copy()
                thumb_img.thumbnail((THUMB_ART_MAX_PX, THUMB_ART_MAX_PX), Image.Resampling.LANCZOS)
                thumb_img.save(thumb_path, format="JPEG", quality=86, optimize=True)
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        logger.warning("Skipping corrupt artwork bytes: %s", exc)
        return None
    return art_hash


def _extract_embedded_art(audio: Any) -> bytes | None:
    """Extract primary embedded cover image bytes from a mutagen object."""
    try:
        if isinstance(audio, FLAC):
            if audio.pictures:
                non_empty = [p for p in audio.pictures if getattr(p, "data", None)]
                if non_empty:
                    front = [p for p in non_empty if getattr(p, "type", 0) == 3]
                    chosen = front[0] if front else non_empty[0]
                    return bytes(chosen.data)
            encoded_pics = audio.get("metadata_block_picture") if audio.tags else None
            if encoded_pics:
                pic = Picture(base64.b64decode(encoded_pics[0]))
                return bytes(pic.data) if pic.data else None
            return None

        if isinstance(audio, MP4):
            covers = audio.tags.get("covr") if audio.tags else None
            if covers:
                return bytes(covers[0])
            return None

        if isinstance(audio, (OggVorbis, OggOpus)):
            encoded_pics = audio.get("metadata_block_picture") if audio.tags else None
            if encoded_pics:
                pic = Picture(base64.b64decode(encoded_pics[0]))
                return bytes(pic.data) if pic.data else None
            return None

        tags = getattr(audio, "tags", None)
        if isinstance(tags, ID3):
            apics = tags.getall("APIC")
            if apics:
                front = [a for a in apics if getattr(a, "type", 0) == 3]
                chosen = front[0] if front else apics[0]
                return bytes(chosen.data) if chosen.data else None
    except Exception as exc:  # noqa: BLE001
        logger.warning("Failed to parse embedded artwork: %s", exc)
    return None


def _candidate_rank(path: Path) -> tuple[int, int, int, str]:
    """Rank an image file inside an album folder so canonical covers win first."""
    name_lower = path.name.lower()
    stem = path.stem.lower()
    ext = path.suffix.lower()

    if stem in COVER_BASENAMES:
        base_idx = COVER_BASENAMES.index(stem)
        ext_idx = COVER_EXTENSIONS.index(ext) if ext in COVER_EXTENSIONS else len(COVER_EXTENSIONS)
        return (0, base_idx, ext_idx, name_lower)

    for kw_idx, kw in enumerate(COVER_BASENAMES):
        if kw in stem:
            return (1, kw_idx, 0, name_lower)

    if any(sec in stem for sec in _SECONDARY_ART_KEYWORDS):
        return (3, 0, 0, name_lower)

    return (2, 0, 0, name_lower)


def _pick_image_in_dir(directory: Path, art_cache_dir: Path) -> str | None:
    """Return the cached hash of the best valid image file in *directory*, if any."""
    try:
        entries = list(directory.iterdir())
    except OSError:
        return None

    image_files = [
        entry
        for entry in entries
        if not entry.name.startswith(".")
        and entry.is_file()
        and entry.suffix.lower() in COVER_EXTENSIONS
    ]
    if not image_files:
        return None

    image_files.sort(key=_candidate_rank)
    for target in image_files:
        try:
            raw = target.read_bytes()
            art_hash = _cache_artwork_bytes(raw, art_cache_dir)
            if art_hash:
                return art_hash
        except OSError as exc:
            logger.warning("Could not read folder artwork %s: %s", target, exc)
    return None


def find_folder_artwork(
    directory: Path,
    art_cache_dir: Path,
    folder_art_cache: dict[Path, str | None],
    stop_dir: Path | None = None,
) -> str | None:
    """Look up cover image in an album folder, artwork subfolders, or disc parent."""
    if directory in folder_art_cache:
        return folder_art_cache[directory]

    found_hash = _pick_image_in_dir(directory, art_cache_dir)

    if found_hash is None:
        try:
            subdirs = sorted(
                (
                    entry
                    for entry in directory.iterdir()
                    if entry.is_dir() and entry.name.lower() in _ARTWORK_SUBDIRS
                ),
                key=lambda p: p.name.lower(),
            )
        except OSError:
            subdirs = []
        for sub in subdirs:
            found_hash = _pick_image_in_dir(sub, art_cache_dir)
            if found_hash is not None:
                break

    if found_hash is None and _DISC_SUBDIR_RE.match(directory.name):
        allow_parent = stop_dir is None
        if not allow_parent and stop_dir is not None:
            try:
                allow_parent = directory.resolve() != stop_dir.resolve()
            except OSError:
                allow_parent = False
        if allow_parent and directory.parent != directory:
            found_hash = _pick_image_in_dir(directory.parent, art_cache_dir)

    folder_art_cache[directory] = found_hash
    return found_hash


_find_folder_artwork = find_folder_artwork


def _detect_codec(file_path: Path, audio: Any) -> str:
    ext = file_path.suffix.lower()
    if isinstance(audio, FLAC) or ext == ".flac":
        return "FLAC"
    if isinstance(audio, WAVE) or ext == ".wav":
        return "WAV"
    if isinstance(audio, MP3) or ext == ".mp3":
        return "MP3"
    if isinstance(audio, OggOpus) or ext == ".opus":
        return "OPUS"
    if isinstance(audio, OggVorbis) or ext in (".ogg", ".oga"):
        return "OGG"
    if isinstance(audio, MP4) or ext in (".m4a", ".alac"):
        codec_str = str(getattr(audio.info, "codec", "") or "").lower()
        codec_desc = str(getattr(audio.info, "codec_description", "") or "").lower()
        if ext == ".alac" or "alac" in codec_str or "alac" in codec_desc:
            return "ALAC"
        return "AAC"
    return ext.lstrip(".").upper() or "AUDIO"


def _extract_tags(audio: Any) -> tuple[str, str, str, str, int | None, int | None, int | None, str]:
    tags = getattr(audio, "tags", None)
    if isinstance(audio, MP4):
        title = _first_str(tags, "\xa9nam")
        artist = _first_str(tags, "\xa9ART")
        album_artist = _first_str(tags, "aART")
        album = _first_str(tags, "\xa9alb")
        track_no = _parse_int_prefix(tags.get("trkn") if tags else None)
        disc_no = _parse_int_prefix(tags.get("disk") if tags else None)
        year = _parse_year(tags.get("\xa9day") if tags else None)
        genre = _first_str(tags, "\xa9gen")
        return title, artist, album_artist, album, track_no, disc_no, year, genre

    if isinstance(tags, ID3):
        title = _first_str(tags, "TIT2")
        artist = _first_str(tags, "TPE1")
        album_artist = _first_str(tags, "TPE2")
        album = _first_str(tags, "TALB")
        track_no = _parse_int_prefix(tags.get("TRCK"))
        disc_no = _parse_int_prefix(tags.get("TPOS"))
        year = _parse_year(tags.get("TDRC") or tags.get("TYER"))
        genre = _first_str(tags, "TCON")
        return title, artist, album_artist, album, track_no, disc_no, year, genre

    # Vorbis comments (FLAC, OGG, Opus)
    title = _first_str(tags, "title", "TITLE")
    artist = _first_str(tags, "artist", "ARTIST")
    album_artist = _first_str(tags, "albumartist", "ALBUMARTIST", "album artist")
    album = _first_str(tags, "album", "ALBUM")
    track_no = _parse_int_prefix(
        tags.get("tracknumber") or tags.get("TRACKNUMBER") if tags else None
    )
    disc_no = _parse_int_prefix(
        tags.get("discnumber") or tags.get("DISCNUMBER") if tags else None
    )
    year = _parse_year(
        (tags.get("date") or tags.get("DATE") or tags.get("year") or tags.get("YEAR"))
        if tags
        else None
    )
    genre = _first_str(tags, "genre", "GENRE")
    return title, artist, album_artist, album, track_no, disc_no, year, genre


def extract_track_metadata(
    file_path: Path,
    art_cache_dir: Path,
    folder_art_cache: dict[Path, str | None] | None = None,
    folder_id: int | None = None,
    stop_dir: Path | None = None,
) -> Track | None:
    """Extract metadata and artwork for a single audio file.

    Returns ``None`` if the file is unreadable or corrupt.
    """
    cache = folder_art_cache if folder_art_cache is not None else {}
    try:
        stat = file_path.stat()
    except OSError as exc:
        logger.warning("Cannot stat audio file %s: %s", file_path, exc)
        return None

    if stat.st_size <= 0:
        logger.warning("Skipping empty audio file: %s", file_path)
        return None

    try:
        audio = MutagenFile(str(file_path))
    except Exception as exc:  # noqa: BLE001
        logger.warning("Skipping corrupt audio file %s: %s", file_path, exc)
        return None

    if audio is None or getattr(audio, "info", None) is None:
        logger.warning("Unrecognized or corrupt audio file: %s", file_path)
        return None

    info = audio.info
    codec = _detect_codec(file_path, audio)
    duration = float(getattr(info, "length", 0.0) or 0.0)
    sample_rate_raw = getattr(info, "sample_rate", None)
    sample_rate = int(sample_rate_raw) if sample_rate_raw else None
    bit_depth_raw = getattr(info, "bits_per_sample", None)
    bit_depth = int(bit_depth_raw) if bit_depth_raw else None
    channels_raw = getattr(info, "channels", None)
    channels = int(channels_raw) if channels_raw else None
    bitrate_raw = getattr(info, "bitrate", None)
    bitrate = int(bitrate_raw) if bitrate_raw else None

    if (not bitrate or bitrate <= 0) and duration > 0:
        bitrate = int(round((stat.st_size * 8) / duration))

    # For MP3/OGG/Opus, bits_per_sample is not meaningful as PCM bit depth
    if codec in ("MP3", "OGG", "OPUS", "AAC"):
        bit_depth = None

    title, artist, album_artist, album, track_no, disc_no, year, genre = _extract_tags(audio)

    if not title:
        title = file_path.stem
    if not artist:
        artist = album_artist or "Unknown Artist"
    if not album_artist:
        album_artist = artist
    if not album:
        album = file_path.parent.name or "Unknown Album"

    art_bytes = _extract_embedded_art(audio)
    artwork_hash = _cache_artwork_bytes(art_bytes, art_cache_dir) if art_bytes else None
    if artwork_hash is None:
        artwork_hash = find_folder_artwork(
            file_path.parent,
            art_cache_dir,
            cache,
            stop_dir=stop_dir,
        )

    return Track(
        id=None,
        file_path=str(file_path),
        title=title,
        artist=artist,
        album_artist=album_artist,
        album=album,
        track_number=track_no,
        disc_number=disc_no,
        year=year,
        genre=genre,
        duration=duration,
        codec=codec,
        sample_rate=sample_rate,
        bit_depth=bit_depth,
        bitrate=bitrate,
        channels=channels,
        file_size=stat.st_size,
        mtime=stat.st_mtime,
        artwork_hash=artwork_hash,
        folder_id=folder_id,
    )
