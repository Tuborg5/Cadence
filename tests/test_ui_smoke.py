"""Headless PyQt6 UI smoke test & optional screenshot renderer for visual audit."""

from __future__ import annotations

import ast
import contextlib
import importlib.util
import io
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock

import requests

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from cadence import APP_NAME, __version__
from cadence.__main__ import main as cli_main

from cadence.audio.equalizer import EQ_PRESET_CUSTOM, EQ_PRESETS
from cadence.audio.factory import NullAudioEngine
from cadence.config import AppPaths
from cadence.core.controller import PlaybackController
from cadence.core.models import PlaybackState, ReleaseAsset, ReleaseInfo, UpdateCheckResult
from cadence.library.database import LibraryDatabase
from cadence.library.scanner import LibraryScanner
from cadence.ui.icons import app_asset_path, load_app_icon
from cadence.ui.main_window import MainWindow
from cadence.ui.theme import ALUMINUM, CHARCOAL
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
        create_flac_track(
            music_dir / "Klangwerk" / "Signal Lab" / "01.flac",
            title="Phase Drift",
            artist="Klangwerk",
            album="Signal Lab",
            track_no=1,
            sample_rate=96000,
            bits=24,
            duration=0.5,
            cover_bytes=art3,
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
                html_url="https://github.com/Tuborg5/Cadence/releases/tag/v0.2.0",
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
        self.assertEqual(len(self.win.library_view.current_tracks()), 7)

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

            self.win.navigate_to("artists")
            self.app.processEvents()
            klang_idx = next(i for i, a in enumerate(self.win.artists_view._artists) if a.name == "Klangwerk")
            self.win.artists_view._artist_list.setCurrentRow(klang_idx)
            self.app.processEvents()
            self.win.grab().save(str(out / "03_artists_grid_charcoal.png"))

            self.win.artists_view.open_album(self.win.artists_view.albums()[0])
            self.app.processEvents()
            self.win.grab().save(str(out / "04_artists_detail_charcoal.png"))

            self.win.navigate_to("now_playing")
            self.app.processEvents()
            self.win.grab().save(str(out / "05_now_playing_charcoal.png"))

            self.win.navigate_to("equalizer")
            self.win.equalizer_view.preset_buttons["BassBoost"].click()
            self.app.processEvents()
            self.win.grab().save(str(out / "05b_equalizer_charcoal.png"))

            self.win.navigate_to("settings")
            self.app.processEvents()
            self.win.grab().save(str(out / "06_settings_charcoal.png"))

            self.win.apply_theme("aluminum", persist=False)
            self.win.navigate_to("artists")
            self.win.artists_view._show_artist_albums()
            self.app.processEvents()
            self.win.grab().save(str(out / "07_artists_grid_aluminum.png"))

            self.win.navigate_to("now_playing")
            self.app.processEvents()
            self.win.grab().save(str(out / "08_now_playing_aluminum.png"))

            self.win.navigate_to("equalizer")
            self.app.processEvents()
            self.win.grab().save(str(out / "08b_equalizer_aluminum.png"))

            self.win.navigate_to("library")
            self.win.toggle_queue_panel()
            self.app.processEvents()
            self.win.grab().save(str(out / "09_library_aluminum.png"))
        else:
            for view in ("albums", "artists", "now_playing", "equalizer", "settings", "library"):
                self.win.navigate_to(view)
                self.app.processEvents()
            self.win.apply_theme("aluminum", persist=False)
            self.app.processEvents()

    def test_qthread_workers_exit_cleanly_without_abort(self) -> None:
        mock_session = MagicMock()
        self.win._updater._session = mock_session

        side_effects: list[BaseException] = [
            requests.ConnectionError("offline"),
            requests.ConnectionError("offline"),
            ImportError("Can't connect to HTTPS URL because the SSL module is not available."),
        ]
        for exc in side_effects:
            mock_session.get.side_effect = exc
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

    def test_artists_tab_album_grid_and_detail_navigation(self) -> None:
        self.win.show()
        self.win.navigate_to("artists")
        self.app.processEvents()

        av = self.win.artists_view
        self.assertFalse(av.is_detail_open())
        self.assertGreaterEqual(len(av.albums()), 1)

        klang_idx = next(i for i, a in enumerate(av._artists) if a.name == "Klangwerk")
        av._artist_list.setCurrentRow(klang_idx)
        self.app.processEvents()
        self.assertFalse(av.is_detail_open())
        albums = av.albums()
        self.assertEqual(len(albums), 2)
        self.assertEqual({a.album for a in albums}, {"Analog Reference", "Signal Lab"})

        analog = next(a for a in albums if a.album == "Analog Reference")
        av.open_album(analog)
        self.app.processEvents()
        self.assertTrue(av.is_detail_open())
        self.assertEqual(av._detail_pane._detail_table.rowCount(), 2)

        # Double-clicking a track plays that album track through controller
        av._detail_pane._detail_table.cellDoubleClicked.emit(1, 1)
        self.app.processEvents()
        cur = self.controller.current_track
        assert cur is not None
        self.assertEqual(cur.title, "Tape Bias Calibration")

        # Back button returns to the artist's album grid
        av._detail_pane._btn_back.click()
        self.app.processEvents()
        self.assertFalse(av.is_detail_open())

        # Opening detail then switching artist resets back to album grid
        av.open_album(analog)
        self.app.processEvents()
        self.assertTrue(av.is_detail_open())
        other_idx = next(i for i, a in enumerate(av._artists) if a.name != "Klangwerk")
        av._artist_list.setCurrentRow(other_idx)
        self.app.processEvents()
        self.assertFalse(av.is_detail_open())
        self.assertGreaterEqual(len(av.albums()), 1)

    def test_now_playing_displays_full_queue_and_interactions(self) -> None:
        self.win.show()
        self.win.navigate_to("now_playing")
        self.app.processEvents()

        npv = self.win.now_playing_view
        table = npv._queue_table
        self.assertEqual(table.rowCount(), 7)
        self.assertEqual(npv._queue_stack.currentIndex(), 0)
        it0 = table.item(0, 0)
        assert it0 is not None
        self.assertEqual(it0.text(), "▶")
        self.assertIn("7 TRACKS", npv._queue_summary.text())

        # Double-clicking row 3 activates that queued track
        target_title = self.controller.queue.tracks[3].title
        table.cellDoubleClicked.emit(3, 1)
        self.app.processEvents()
        cur = self.controller.current_track
        assert cur is not None
        self.assertEqual(cur.title, target_title)
        it3 = table.item(3, 0)
        assert it3 is not None
        self.assertEqual(it3.text(), "▶")

        # Shuffle updates queue summary and anchors active track at visual row 0
        self.controller.toggle_shuffle()
        self.app.processEvents()
        self.assertIn("SHUFFLE", npv._queue_summary.text())
        it_shuf0 = table.item(0, 0)
        assert it_shuf0 is not None
        self.assertEqual(it_shuf0.text(), "▶")
        it_shuf0_title = table.item(0, 1)
        assert it_shuf0_title is not None
        self.assertEqual(it_shuf0_title.text(), target_title)

        # Removing a track shrinks the queue table
        self.controller.remove_from_queue(0)
        self.app.processEvents()
        self.assertEqual(table.rowCount(), 6)

        # Clearing empties the queue and switches to empty state
        npv._btn_clear_queue.click()
        self.app.processEvents()
        self.assertEqual(table.rowCount(), 0)
        self.assertEqual(npv._queue_stack.currentIndex(), 1)
        self.assertEqual(npv._queue_summary.text(), "EMPTY")
        self.assertFalse(npv._btn_clear_queue.isEnabled())

    def test_equalizer_view_presets_graph_and_persistence(self) -> None:
        self.win.show()
        self.win.navigate_to("equalizer")
        self.app.processEvents()

        ev = self.win.equalizer_view
        expected_presets = ("Flat", "BassBoost", "Vocals", "V shape", "Vinyl")
        self.assertEqual(set(ev.preset_buttons.keys()), set(expected_presets))
        self.assertEqual(len(ev.faders), 10)
        self.assertFalse(self.controller.eq_is_active)

        for name in expected_presets:
            ev.preset_buttons[name].click()
            self.app.processEvents()
            self.assertEqual(self.controller.eq_preset, name)
            self.assertEqual(self.controller.eq_bands, list(EQ_PRESETS[name]))
            self.assertEqual(ev.graph.preset_name, name)
            self.assertEqual(ev.graph.bands, list(EQ_PRESETS[name]))
            self.assertEqual(self.db.get_setting("eq_preset"), name)
            if name == "Flat":
                self.assertFalse(self.controller.eq_is_active)
                self.assertTrue(all(abs(v) < 1e-6 for v in ev.graph.curve_db))
            else:
                self.assertTrue(self.controller.eq_is_active)
                self.assertTrue(any(abs(v) > 0.5 for v in ev.graph.curve_db))

        # Adjusting a single band fader moves preset to Custom and updates graph + DB
        ev.faders[3].gain_committed.emit(3, 5.0)
        self.app.processEvents()
        self.assertEqual(self.controller.eq_preset, EQ_PRESET_CUSTOM)
        self.assertEqual(self.controller.eq_bands[3], 5.0)
        self.assertEqual(ev.graph.bands[3], 5.0)
        self.assertEqual(self.db.get_setting("eq_preset"), EQ_PRESET_CUSTOM)

        # Toggling bypass updates controller and graph state
        ev._btn_power.setChecked(False)
        self.app.processEvents()
        self.assertFalse(self.controller.eq_enabled)
        self.assertFalse(ev.graph.eq_enabled)
        self.assertFalse(self.controller.eq_is_active)
        self.assertEqual(self.db.get_setting("eq_enabled"), "0")

        ev._btn_power.setChecked(True)
        self.app.processEvents()
        self.assertTrue(self.controller.eq_enabled)
        self.assertTrue(ev.graph.eq_enabled)
        self.assertTrue(self.controller.eq_is_active)

        # Theme switch renders cleanly on Equalizer view
        self.win.apply_theme("aluminum", persist=False)
        self.app.processEvents()
        self.win.apply_theme("charcoal", persist=False)
        self.app.processEvents()

    def test_ambient_theme_adapts_to_artwork_and_restores_retro(self) -> None:
        self.win.show()
        self.win.apply_theme("ambient", persist=False)
        self.app.processEvents()

        self.assertTrue(self.win._palette.is_modern)
        self.assertLess(self.win.windowOpacity(), 1.0)

        tracks = self.controller.queue.tracks
        distinct_art = []
        seen_hashes: set[str] = set()
        for trk in tracks:
            if trk.artwork_hash and trk.artwork_hash not in seen_hashes:
                seen_hashes.add(trk.artwork_hash)
                distinct_art.append(trk)
        self.assertGreaterEqual(len(distinct_art), 2)

        self.win._on_track_changed(distinct_art[0])
        self.app.processEvents()
        accent_first = self.win._palette.accent

        self.win._on_track_changed(distinct_art[1])
        self.app.processEvents()
        accent_second = self.win._palette.accent
        self.assertNotEqual(accent_first, accent_second)

        self.win.apply_theme("charcoal", persist=False)
        self.app.processEvents()
        self.assertFalse(self.win._palette.is_modern)
        self.assertAlmostEqual(self.win.windowOpacity(), 1.0, delta=0.01)

    def test_retro_themes_adapt_colors_to_artwork_and_toggle_off(self) -> None:
        self.win.show()
        tracks = self.controller.queue.tracks
        distinct_art = []
        seen_hashes: set[str] = set()
        for trk in tracks:
            if trk.artwork_hash and trk.artwork_hash not in seen_hashes:
                seen_hashes.add(trk.artwork_hash)
                distinct_art.append(trk)
        self.assertGreaterEqual(len(distinct_art), 2)

        # Retro Charcoal (dark) adapts accent to artwork while keeping flat style & full opacity.
        self.win.set_dynamic_colors(True, persist=False)
        self.win.apply_theme("charcoal", persist=False)
        self.win._on_track_changed(distinct_art[0])
        self.app.processEvents()
        self.assertFalse(self.win._palette.is_modern)
        self.assertAlmostEqual(self.win.windowOpacity(), 1.0, delta=0.01)
        dark_accent_1 = self.win._palette.accent

        self.win._on_track_changed(distinct_art[1])
        self.app.processEvents()
        dark_accent_2 = self.win._palette.accent
        self.assertNotEqual(dark_accent_1, dark_accent_2)

        # Retro Aluminum (light) adapts accent while keeping flat light chassis & full opacity.
        self.win.apply_theme("aluminum", persist=False)
        self.win._on_track_changed(distinct_art[0])
        self.app.processEvents()
        self.assertFalse(self.win._palette.is_modern)
        self.assertAlmostEqual(self.win.windowOpacity(), 1.0, delta=0.01)
        light_accent_1 = self.win._palette.accent

        self.win._on_track_changed(distinct_art[1])
        self.app.processEvents()
        light_accent_2 = self.win._palette.accent
        self.assertNotEqual(light_accent_1, light_accent_2)

        # Disabling dynamic artwork colors restores exact classic retro accents.
        self.win.set_dynamic_colors(False, persist=False)
        self.app.processEvents()
        self.assertEqual(self.win._palette.accent, ALUMINUM.accent)
        self.win.apply_theme("charcoal", persist=False)
        self.app.processEvents()
        self.assertEqual(self.win._palette.accent, CHARCOAL.accent)

    def test_queue_panel_reflects_shuffle_order(self) -> None:
        self.win.show()
        self.win.toggle_queue_panel()
        self.app.processEvents()

        self.controller.toggle_shuffle()
        self.app.processEvents()
        entries, active_row = self.controller.queue.ordered_queue()
        self.assertEqual(self.win.queue_panel._list.count(), len(entries))
        self.assertIn("SHF", self.win.queue_panel._count_label.text())
        if active_row >= 0:
            active_item = self.win.queue_panel._list.item(active_row)
            assert active_item is not None
            self.assertTrue(active_item.text().startswith("▶ "))

    def test_app_icon_assets_load(self) -> None:
        for name in ("cadence.svg", "cadence.png", "cadence_256.png", "cadence.ico", "cadence.icns"):
            self.assertTrue(app_asset_path(name).exists(), f"Missing icon asset: {name}")
        icon = load_app_icon()
        self.assertFalse(icon.isNull())


class PackagingIntegrityTests(unittest.TestCase):
    def test_all_internal_cadence_imports_resolve(self) -> None:
        cadence_root = Path(__file__).resolve().parent.parent / "cadence"
        missing: list[str] = []
        for path in sorted(cadence_root.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name.startswith("cadence") and importlib.util.find_spec(alias.name) is None:
                            missing.append(f"{path}: import {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("cadence"):
                    if importlib.util.find_spec(node.module) is None:
                        missing.append(f"{path}: from {node.module} import ...")
        self.assertEqual(missing, [], f"Unresolved internal cadence imports: {missing}")

    def test_cli_version_flag_exits_cleanly(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = cli_main(["--version"])
        self.assertEqual(code, 0)
        self.assertEqual(buf.getvalue().strip(), f"{APP_NAME} {__version__}")
