"""Audio fixture builders using ffmpeg and mutagen for real-format testing."""

from __future__ import annotations

import io
import subprocess
from pathlib import Path

from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, ID3, TALB, TCON, TDRC, TIT2, TPE1, TPE2, TRCK
from mutagen.mp3 import MP3
from mutagen.mp4 import MP4, MP4Cover
from mutagen.oggvorbis import OggVorbis
from mutagen.wave import WAVE
from PIL import Image, ImageDraw


def make_cover_png(
    bg: tuple[int, int, int] = (24, 26, 30),
    accent: tuple[int, int, int] = (232, 106, 23),
    size: int = 320,
    label: str = "01",
) -> bytes:
    """Generate crisp geometric retro-DAP test album art bytes."""
    img = Image.new("RGB", (size, size), bg)
    draw = ImageDraw.Draw(img)
    pad = size // 10
    draw.rectangle((pad, pad, size - pad, size - pad), outline=(90, 94, 102), width=2)
    cx, cy = size // 2, size // 2
    r1 = int(size * 0.28)
    r2 = int(size * 0.14)
    draw.ellipse((cx - r1, cy - r1, cx + r1, cy + r1), outline=(140, 144, 152), width=2)
    draw.ellipse((cx - r2, cy - r2, cx + r2, cy + r2), fill=accent)
    draw.line((pad, size - pad - 18, size - pad, size - pad - 18), fill=accent, width=3)
    draw.text((pad + 6, pad + 6), f"CADENCE // {label}", fill=(236, 235, 230))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def make_cover_jpg(
    bg: tuple[int, int, int] = (32, 34, 38),
    accent: tuple[int, int, int] = (232, 106, 23),
    size: int = 320,
    label: str = "02",
) -> bytes:
    png = make_cover_png(bg=bg, accent=accent, size=size, label=label)
    with Image.open(io.BytesIO(png)) as img:
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=90)
        return buf.getvalue()


def _ffmpeg(args: list[str]) -> None:
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", *args],
        check=True,
    )


def create_flac_track(
    path: Path,
    *,
    title: str,
    artist: str,
    album: str,
    track_no: int = 1,
    year: str = "2025",
    genre: str = "Electronic",
    sample_rate: int = 96000,
    bits: int = 24,
    duration: float = 0.6,
    freq: int = 440,
    cover_bytes: bytes | None = None,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    sample_fmt = "s32" if bits >= 24 else "s16"
    _ffmpeg(
        [
            "-f", "lavfi",
            "-i", f"sine=frequency={freq}:sample_rate={sample_rate}:duration={duration}",
            "-ac", "2",
            "-sample_fmt", sample_fmt,
            "-bits_per_raw_sample", str(bits),
            str(path),
        ]
    )
    audio = FLAC(str(path))
    audio["title"] = title
    audio["artist"] = artist
    audio["albumartist"] = artist
    audio["album"] = album
    audio["tracknumber"] = str(track_no)
    audio["date"] = year
    audio["genre"] = genre
    if cover_bytes:
        pic = Picture()
        pic.type = 3
        pic.mime = "image/png"
        pic.data = cover_bytes
        audio.add_picture(pic)
    audio.save()
    return path


def create_wav_track(
    path: Path,
    *,
    title: str,
    artist: str,
    album: str,
    track_no: int = 1,
    sample_rate: int = 48000,
    duration: float = 0.5,
    freq: int = 523,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    _ffmpeg(
        [
            "-f", "lavfi",
            "-i", f"sine=frequency={freq}:sample_rate={sample_rate}:duration={duration}",
            "-ac", "2",
            "-c:a", "pcm_s24le",
            str(path),
        ]
    )
    audio = WAVE(str(path))
    audio.add_tags()
    assert isinstance(audio.tags, ID3)
    audio.tags.add(TIT2(encoding=3, text=title))
    audio.tags.add(TPE1(encoding=3, text=artist))
    audio.tags.add(TPE2(encoding=3, text=artist))
    audio.tags.add(TALB(encoding=3, text=album))
    audio.tags.add(TRCK(encoding=3, text=str(track_no)))
    audio.tags.add(TDRC(encoding=3, text="2024"))
    audio.tags.add(TCON(encoding=3, text="Jazz"))
    audio.save()
    return path


def create_alac_track(
    path: Path,
    *,
    title: str,
    artist: str,
    album: str,
    track_no: int = 1,
    sample_rate: int = 44100,
    duration: float = 0.5,
    cover_bytes: bytes | None = None,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    _ffmpeg(
        [
            "-f", "lavfi",
            "-i", f"sine=frequency=330:sample_rate={sample_rate}:duration={duration}",
            "-ac", "2",
            "-c:a", "alac",
            str(path),
        ]
    )
    audio = MP4(str(path))
    audio["\xa9nam"] = [title]
    audio["\xa9ART"] = [artist]
    audio["aART"] = [artist]
    audio["\xa9alb"] = [album]
    audio["trkn"] = [(track_no, 10)]
    audio["\xa9day"] = ["2023"]
    audio["\xa9gen"] = ["Ambient"]
    if cover_bytes:
        audio["covr"] = [MP4Cover(cover_bytes, imageformat=MP4Cover.FORMAT_PNG)]
    audio.save()
    return path


def create_mp3_track(
    path: Path,
    *,
    title: str,
    artist: str,
    album: str,
    track_no: int = 1,
    bitrate: str = "320k",
    duration: float = 0.5,
    cover_bytes: bytes | None = None,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    _ffmpeg(
        [
            "-f", "lavfi",
            "-i", f"sine=frequency=660:sample_rate=44100:duration={duration}",
            "-ac", "2",
            "-b:a", bitrate,
            str(path),
        ]
    )
    audio = MP3(str(path))
    if audio.tags is None:
        audio.add_tags()
    assert audio.tags is not None
    audio.tags.add(TIT2(encoding=3, text=title))
    audio.tags.add(TPE1(encoding=3, text=artist))
    audio.tags.add(TPE2(encoding=3, text=artist))
    audio.tags.add(TALB(encoding=3, text=album))
    audio.tags.add(TRCK(encoding=3, text=str(track_no)))
    audio.tags.add(TDRC(encoding=3, text="2022"))
    audio.tags.add(TCON(encoding=3, text="Rock"))
    if cover_bytes:
        audio.tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=cover_bytes))
    audio.save()
    return path


def create_ogg_track(
    path: Path,
    *,
    title: str,
    artist: str,
    album: str,
    track_no: int = 1,
    duration: float = 0.5,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    _ffmpeg(
        [
            "-f", "lavfi",
            "-i", f"sine=frequency=392:sample_rate=48000:duration={duration}",
            "-ac", "2",
            "-c:a", "libvorbis",
            "-q:a", "5",
            str(path),
        ]
    )
    audio = OggVorbis(str(path))
    audio["title"] = title
    audio["artist"] = artist
    audio["albumartist"] = artist
    audio["album"] = album
    audio["tracknumber"] = str(track_no)
    audio["date"] = "2021"
    audio["genre"] = "Instrumental"
    audio.save()
    return path
