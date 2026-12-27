"""Headless PyQt6 UI smoke test & optional screenshot renderer for visual audit."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock

import requests

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from cadence.audio.factory import NullAudioEngine
from cadence.config import AppPaths
from cadence.core.controller import PlaybackController
from cadence.core.models import PlaybackState, ReleaseAsset, ReleaseInfo, UpdateCheckResult
from cadence.library.database import LibraryDatabase
from cadence.library.scanner import LibraryScanner
from cadence.ui.icons import app_asset_path, load_app_icon
from cadence.ui.main_window import MainWindow
from tests.helpers import (
    create_alac_track,
    create_flac_track,
    create_mp3_track,
    create_ogg_track,
    create_wav_track,
    make_cover_jpg,
    make_cover_png,
)


def _get_app() -> QApplication:
    app = QApplication.instance()
    if isinstance(app, QApplication):
        return app
    return QApplication([])


class UiSmokeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = _get_app()
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)
        self.paths = AppPaths.resolve(self.root / "app")
        self.db = LibraryDatabase(self.paths.db_path)

        music_dir = self.root / "music"
        art1 = make_cover_png(bg=(26, 28, 32), accent=(232, 106, 23), label="A1")
        art2 = make_cover_jpg(bg=(42, 34, 28), accent=(224, 152, 62), label="B2")
        art3 = make_cover_png(bg=(22, 30, 34), accent=(186, 88, 42), label="C3")

        create_flac_track(
            music_dir / "Klangwerk" / "Analog Reference" / "01.flac",
            title="Signal Nine",
            artist="Klangwerk",
            album="Analog Reference",
            track_no=1,
            sample_rate=96000,
            bits=24,
            duration=0.6,
            cover_bytes=art1,
        )
        create_flac_track(
            music_dir / "Klangwerk" / "Analog Reference" / "02.flac",
            title="Tape Bias Calibration",
            artist="Klangwerk",
            album="Analog Reference",
            track_no=2,
            sample_rate=192000,
            bits=24,
            duration=0.6,
            cover_bytes=art1,
        )
        create_wav_track(
            music_dir / "Braun Ensemble" / "SK4 Sessions" / "01.wav",
            title="Dieter's Nocturne",
            artist="Braun Ensemble",
            album="SK4 Sessions",
            track_no=1,
            sample_rate=48000,
            duration=0.5,
        )
        (music_dir / "Braun Ensemble" / "SK4 Sessions" / "cover.jpg").write_bytes(art2)
        create_alac_track(
            music_dir / "Nakamura" / "Precision Loop" / "01.m4a",
            title="Anodized Horizon",
            artist="Kenji Nakamura",
            album="Precision Loop",
            track_no=1,
            duration=0.5,
            cover_bytes=art3,
        )
        create_mp3_track(
            music_dir / "Broadcast" / "01.mp3",
            title="FM Static Study",
            artist="Mono Collective",
            album="Late Night Broadcast",
            track_no=1,
            duration=0.5,
            cover_bytes=art2,
        )
        create_ogg_track(
            music_dir / "Broadcast" / "02.ogg",
            title="Open Frequency",
            artist="Mono Collective",
            album="Late Night Broadcast",
            track_no=2,
            duration=0.5,
        )

        self.db.add_folder(music_dir)
        LibraryScanner(self.db, self.paths.art_cache_dir).scan_folders()

        tracks = self.db.get_tracks(sort_by="artist")
        pl = self.db.create_playlist("Reference Hi-Res")
        self.db.add_tracks_to_playlist(pl.id, [t.id for t in tracks if t.id is not None][:3])

        self.controller = PlaybackController(NullAudioEngine(), self.db)
        self.controller.queue.set_queue(tracks, start_index=0)
        self.win = MainWindow(
            self.paths,
            self.db,
            self.controller,
            enable_startup_update_check=False,
        )

    def tearDown(self) -> None:
        self.win.close()
        self._td.cleanup()

    def test_views_search_queue_update_banner_and_themes(self) -> None:
        self.win.show()
        self.app.processEvents()

        # Simulate active Hi-Res playback & available update banner
        cur = self.controller.current_track
        assert cur is not None
        self.win._on_track_changed(cur)
        self.win._on_state_changed(PlaybackState.PLAYING)
        self.win._on_position_changed(42.0, 248.0)

        fake_update = UpdateCheckResult(
            status="update_available",
            current_version="0.1.0",
            update_available=True,
            release=ReleaseInfo(
                tag_name="v0.2.0",
                version="0.2.0",
                name="CADENCE v0.2.0",
                body="- Improved gapless buffer\n- Added DSD indicator",
                summary="Improved gapless buffer & DSD indicator",
                html_url="https://github.com/Tuborg5/MusicPlayer/releases/tag/v0.2.0",
                published_at="2026-12-27T10:00:00Z",
                assets=[ReleaseAsset("cadence-linux-x86_64.AppImage", "https://example.com/a", 25_000_000)],
            ),
            selected_asset=ReleaseAsset("cadence-linux-x86_64.AppImage", "https://example.com/a", 25_000_000),
        )
        self.win.apply_update_result(fake_update)
        self.win.toggle_queue_panel()
        self.app.processEvents()

        self.assertTrue(self.win._update_banner.isVisible())
        self.assertTrue(self.win.queue_panel.isVisible())

        # Exercise search filter
        self.win._search_input.setText("Signal Nine")
        self.app.processEvents()
        self.assertEqual(len(self.win.library_view.current_tracks()), 1)
        self.win._search_input.setText("")
        self.app.processEvents()
        self.assertEqual(len(self.win.library_view.current_tracks()), 6)

        # Optional screenshot export when CADENCE_SCREENSHOT_DIR is set
        shot_dir = os.environ.get("CADENCE_SCREENSHOT_DIR")
        if shot_dir:
            out = Path(shot_dir)
            out.mkdir(parents=True, exist_ok=True)
            self.win.grab().save(str(out / "01_library_charcoal.png"))

            self.win.toggle_queue_panel()
            self.win.navigate_to("albums")
            self.app.processEvents()
            self.win.grab().save(str(out / "02_albums_charcoal.png"))

            self.win.navigate_to("now_playing")
            self.app.processEvents()
            self.win.grab().save(str(out / "03_now_playing_charcoal.png"))

            self.win.navigate_to("settings")
            self.app.processEvents()
            self.win.grab().save(str(out / "04_settings_charcoal.png"))

            self.win.apply_theme("aluminum", persist=False)
            self.win.navigate_to("library")
            self.win.toggle_queue_panel()
            self.app.processEvents()
            self.win.grab().save(str(out / "05_library_aluminum.png"))
        else:
            for view in ("albums", "artists", "now_playing", "settings", "library"):
                self.win.navigate_to(view)
                self.app.processEvents()
            self.win.apply_theme("aluminum", persist=False)
            self.app.processEvents()

    def test_qthread_workers_exit_cleanly_without_abort(self) -> None:
        mock_session = MagicMock()
        mock_session.get.side_effect = requests.ConnectionError("offline")
        self.win._updater._session = mock_session

        for _ in range(3):
            self.win.start_library_scan()
            self.win.trigger_update_check(silent=True)

            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline and (
                self.win._active_workers
                or self.win._scan_worker is not None
                or self.win._update_worker is not None
            ):
                self.app.processEvents()
                time.sleep(0.01)

            self.assertFalse(self.win._active_workers)
            self.assertIsNone(self.win._scan_worker)
            self.assertIsNone(self.win._update_worker)

    def test_app_icon_assets_load(self) -> None:
        for name in ("cadence.svg", "cadence.png", "cadence_256.png", "cadence.ico", "cadence.icns"):
            self.assertTrue(app_asset_path(name).exists(), f"Missing icon asset: {name}")
        icon = load_app_icon()
        self.assertFalse(icon.isNull())
