"""Tests for metadata extraction, cover art caching, and incremental scanning."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from cadence.library.database import LibraryDatabase
from cadence.library.metadata import artwork_paths, extract_track_metadata
from cadence.library.scanner import LibraryScanner
from tests.helpers import (
    create_alac_track,
    create_flac_track,
    create_mp3_track,
    create_ogg_track,
    create_wav_track,
    make_cover_jpg,
    make_cover_png,
)


class MetadataAndScannerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)
        self.music_dir = self.root / "music"
        self.art_dir = self.root / "art"
        self.db = LibraryDatabase(self.root / "library.db")
        self.scanner = LibraryScanner(self.db, self.art_dir)

    def tearDown(self) -> None:
        self.db.close()
        self._td.cleanup()

    def test_extracts_all_required_formats_and_artwork(self) -> None:
        png = make_cover_png(label="HI-RES")
        jpg = make_cover_jpg(label="FOLD")

        # 24-bit / 96 kHz FLAC with embedded PNG
        f_hires = create_flac_track(
            self.music_dir / "ArtistA" / "Album1" / "01.flac",
            title="Signal Nine",
            artist="Klangwerk",
            album="Analog Reference",
            track_no=1,
            sample_rate=96000,
            bits=24,
            cover_bytes=png,
        )
        # 16-bit / 44.1 kHz FLAC using folder cover.jpg
        (self.music_dir / "ArtistA" / "Album2").mkdir(parents=True, exist_ok=True)
        (self.music_dir / "ArtistA" / "Album2" / "cover.jpg").write_bytes(jpg)
        f_cd = create_flac_track(
            self.music_dir / "ArtistA" / "Album2" / "02.flac",
            title="Redbook Study",
            artist="Klangwerk",
            album="Studio Tape",
            track_no=2,
            sample_rate=44100,
            bits=16,
        )
        f_wav = create_wav_track(
            self.music_dir / "ArtistB" / "01.wav",
            title="PCM Pulse",
            artist="R. Braun",
            album="SK4 Sessions",
            track_no=1,
            sample_rate=48000,
        )
        f_alac = create_alac_track(
            self.music_dir / "ArtistB" / "02.m4a",
            title="Cupertino Lossless",
            artist="R. Braun",
            album="SK4 Sessions",
            track_no=2,
            cover_bytes=png,
        )
        f_mp3 = create_mp3_track(
            self.music_dir / "ArtistC" / "01.mp3",
            title="Radio Edit",
            artist="Dieter",
            album="Broadcast",
            track_no=1,
            cover_bytes=jpg,
        )
        f_ogg = create_ogg_track(
            self.music_dir / "ArtistC" / "02.ogg",
            title="Open Vorbis",
            artist="Dieter",
            album="Broadcast",
            track_no=2,
        )

        # Corrupt audio file should not crash extraction or scanning
        corrupt = self.music_dir / "ArtistC" / "broken.flac"
        corrupt.write_bytes(b"not a real flac file at all")

        t_hires = extract_track_metadata(f_hires, self.art_dir)
        assert t_hires is not None
        self.assertEqual(t_hires.codec, "FLAC")
        self.assertEqual(t_hires.sample_rate, 96000)
        self.assertEqual(t_hires.bit_depth, 24)
        self.assertTrue(t_hires.is_hires)
        self.assertEqual(t_hires.spec_badge_text, "FLAC • 24-BIT / 96 kHz")
        self.assertIsNotNone(t_hires.artwork_hash)
        full, thumb = artwork_paths(self.art_dir, t_hires.artwork_hash or "")
        self.assertTrue(full.exists() and thumb.exists())

        t_cd = extract_track_metadata(f_cd, self.art_dir)
        assert t_cd is not None
        self.assertEqual(t_cd.codec, "FLAC")
        self.assertEqual(t_cd.sample_rate, 44100)
        self.assertEqual(t_cd.bit_depth, 16)
        self.assertFalse(t_cd.is_hires)
        self.assertIsNotNone(t_cd.artwork_hash)  # picked up cover.jpg

        t_wav = extract_track_metadata(f_wav, self.art_dir)
        assert t_wav is not None
        self.assertEqual(t_wav.codec, "WAV")
        self.assertEqual(t_wav.sample_rate, 48000)
        self.assertEqual(t_wav.bit_depth, 24)
        self.assertEqual(t_wav.title, "PCM Pulse")

        t_alac = extract_track_metadata(f_alac, self.art_dir)
        assert t_alac is not None
        self.assertEqual(t_alac.codec, "ALAC")
        self.assertEqual(t_alac.title, "Cupertino Lossless")
        self.assertEqual(t_alac.artwork_hash, t_hires.artwork_hash)  # SHA-256 deduped

        t_mp3 = extract_track_metadata(f_mp3, self.art_dir)
        assert t_mp3 is not None
        self.assertEqual(t_mp3.codec, "MP3")
        self.assertIsNone(t_mp3.bit_depth)
        self.assertEqual(t_mp3.title, "Radio Edit")

        t_ogg = extract_track_metadata(f_ogg, self.art_dir)
        assert t_ogg is not None
        self.assertEqual(t_ogg.codec, "OGG")
        self.assertEqual(t_ogg.title, "Open Vorbis")

        self.assertIsNone(extract_track_metadata(corrupt, self.art_dir))

        # Full incremental scan test
        self.db.add_folder(self.music_dir)
        res1 = self.scanner.scan_folders()
        self.assertEqual(res1.added, 6)
        self.assertEqual(res1.failed, 1)
        self.assertEqual(res1.removed, 0)

        # Second scan skips unchanged files
        res2 = self.scanner.scan_folders()
        self.assertEqual(res2.added, 0)
        self.assertEqual(res2.skipped, 6)

        # Remove a file and verify stale DB pruning
        f_ogg.unlink()
        res3 = self.scanner.scan_folders()
        self.assertEqual(res3.removed, 1)
        self.assertEqual(self.db.get_library_stats().track_count, 5)

    def test_flac_folder_artwork_fallback_priority_and_rescan_recovery(self) -> None:
        img_a = make_cover_png(bg=(20, 40, 60), accent=(232, 106, 23), label="SCAN")
        img_b = make_cover_jpg(bg=(70, 30, 20), accent=(240, 190, 90), label="COVR")
        img_c = make_cover_jpg(bg=(30, 60, 30), accent=(180, 220, 120), label="BACK")

        # 1. Arbitrary filename (no cover.jpg / folder.jpg) + BMP extension
        alb_any = self.music_dir / "AnyName"
        alb_any.mkdir(parents=True, exist_ok=True)
        (alb_any / "Album Scan 01.png").write_bytes(img_a)
        f_any = create_flac_track(
            alb_any / "01.flac",
            title="Arbitrary Cover",
            artist="Artist",
            album="AnyName",
            track_no=1,
        )
        t_any = extract_track_metadata(f_any, self.art_dir)
        assert t_any is not None
        self.assertIsNotNone(t_any.artwork_hash)

        alb_bmp = self.music_dir / "BmpAlbum"
        alb_bmp.mkdir(parents=True, exist_ok=True)
        from PIL import Image
        import io

        bmp_buf = io.BytesIO()
        Image.new("RGB", (64, 64), (90, 40, 30)).save(bmp_buf, format="BMP")
        (alb_bmp / "my_art.bmp").write_bytes(bmp_buf.getvalue())
        f_bmp = create_flac_track(
            alb_bmp / "01.flac",
            title="BMP Art",
            artist="Artist",
            album="BmpAlbum",
            track_no=1,
        )
        t_bmp = extract_track_metadata(f_bmp, self.art_dir)
        assert t_bmp is not None
        self.assertIsNotNone(t_bmp.artwork_hash)

        # 2. Priority: cover.png wins over random.jpg; front_cover.jpg wins over back.jpg
        alb_prio = self.music_dir / "Priority"
        alb_prio.mkdir(parents=True, exist_ok=True)
        (alb_prio / "random.jpg").write_bytes(img_c)
        (alb_prio / "cover.png").write_bytes(img_a)
        f_prio = create_flac_track(alb_prio / "01.flac", title="P1", artist="A", album="Priority")
        t_prio = extract_track_metadata(f_prio, self.art_dir)
        assert t_prio is not None
        self.assertEqual(t_prio.artwork_hash, t_any.artwork_hash)

        alb_kw = self.music_dir / "Keywords"
        alb_kw.mkdir(parents=True, exist_ok=True)
        (alb_kw / "back.jpg").write_bytes(img_c)
        (alb_kw / "front_cover.jpg").write_bytes(img_b)
        f_kw = create_flac_track(alb_kw / "01.flac", title="KW", artist="A", album="Keywords")
        t_kw = extract_track_metadata(f_kw, self.art_dir)
        assert t_kw is not None

        alb_cov_ref = self.music_dir / "CovRef"
        alb_cov_ref.mkdir(parents=True, exist_ok=True)
        (alb_cov_ref / "cover.jpg").write_bytes(img_b)
        f_ref = create_flac_track(alb_cov_ref / "01.flac", title="Ref", artist="A", album="CovRef")
        t_ref = extract_track_metadata(f_ref, self.art_dir)
        assert t_ref is not None
        self.assertEqual(t_kw.artwork_hash, t_ref.artwork_hash)

        # 3. Corrupt cover.jpg is skipped in favor of valid sibling png
        alb_corrupt = self.music_dir / "Corrupt"
        alb_corrupt.mkdir(parents=True, exist_ok=True)
        (alb_corrupt / "cover.jpg").write_bytes(b"not an image")
        (alb_corrupt / "sleeve.png").write_bytes(img_a)
        f_corrupt = create_flac_track(alb_corrupt / "01.flac", title="C1", artist="A", album="Corrupt")
        t_corrupt = extract_track_metadata(f_corrupt, self.art_dir)
        assert t_corrupt is not None
        self.assertEqual(t_corrupt.artwork_hash, t_any.artwork_hash)

        # 4. Artwork subfolder fallback (Album/Artwork/cover_scan.jpg)
        alb_sub = self.music_dir / "WithSub"
        (alb_sub / "Artwork").mkdir(parents=True, exist_ok=True)
        (alb_sub / "Artwork" / "cover_scan.jpg").write_bytes(img_b)
        f_sub = create_flac_track(alb_sub / "01.flac", title="Sub", artist="A", album="WithSub")
        t_sub = extract_track_metadata(f_sub, self.art_dir)
        assert t_sub is not None
        self.assertEqual(t_sub.artwork_hash, t_ref.artwork_hash)

        # 5. Multi-disc folder falls back to parent album folder image, without escaping stop_dir
        alb_md = self.music_dir / "MultiDisc"
        cd1 = alb_md / "CD1"
        cd1.mkdir(parents=True, exist_ok=True)
        (alb_md / "scan.png").write_bytes(img_a)
        f_md = create_flac_track(cd1 / "01.flac", title="MD", artist="A", album="MultiDisc")
        t_md = extract_track_metadata(f_md, self.art_dir, stop_dir=self.music_dir)
        assert t_md is not None
        self.assertEqual(t_md.artwork_hash, t_any.artwork_hash)

        # Must NOT escape stop_dir == cd1
        t_md_stopped = extract_track_metadata(f_md, self.art_dir, stop_dir=cd1)
        assert t_md_stopped is not None
        self.assertIsNone(t_md_stopped.artwork_hash)

        # 6. Incremental rescan recovery when a folder image is added later
        rescan_root = self.root / "rescan_music"
        alb_late = rescan_root / "LateArt"
        alb_none = rescan_root / "StillNone"
        alb_late.mkdir(parents=True, exist_ok=True)
        alb_none.mkdir(parents=True, exist_ok=True)
        f_late = create_flac_track(alb_late / "01.flac", title="Late", artist="A", album="LateArt")
        create_flac_track(alb_none / "01.flac", title="None", artist="A", album="StillNone")

        folder_entry = self.db.add_folder(rescan_root)
        r1 = self.scanner.scan_folders([folder_entry])
        self.assertEqual(r1.added, 2)
        tracks_before = {t.title: t for t in self.db.get_tracks(sort_by="title")}
        self.assertIsNone(tracks_before["Late"].artwork_hash)
        self.assertIsNone(tracks_before["None"].artwork_hash)

        # Add an arbitrary image to LateArt without modifying 01.flac
        (alb_late / "front_scan.png").write_bytes(img_a)
        r2 = self.scanner.scan_folders([folder_entry])
        self.assertEqual(r2.added, 0)
        self.assertEqual(r2.updated, 1)
        self.assertEqual(r2.skipped, 1)
        tracks_after = {t.title: t for t in self.db.get_tracks(sort_by="title")}
        self.assertEqual(tracks_after["Late"].artwork_hash, t_any.artwork_hash)
        self.assertIsNone(tracks_after["None"].artwork_hash)
        self.assertTrue(f_late.exists())
