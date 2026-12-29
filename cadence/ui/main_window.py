"""MainWindow assembling the complete CADENCE (DAP-01) retro-DAP shell."""

from __future__ import annotations

import logging
from pathlib import Path

from PyQt6.QtCore import QPointF, QRectF, Qt, QThread, QTimer
from PyQt6.QtGui import (
    QCloseEvent,
    QColor,
    QFont,
    QKeySequence,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QRadialGradient,
    QResizeEvent,
    QShortcut,
)
from PyQt6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from cadence import APP_MODEL, APP_NAME, __version__
from cadence.config import AppPaths, get_default_github_repo
from cadence.core.controller import PlaybackController
from cadence.core.models import (
    PlaybackState,
    RepeatMode,
    ScanProgress,
    ScanResult,
    Track,
    UpdateCheckResult,
    format_duration,
)
from cadence.library.database import LibraryDatabase
from cadence.library.scanner import ScanWorker
from cadence.ui.icons import render_icon
from cadence.ui.theme import (
    ThemePalette,
    build_dynamic_theme,
    build_qt_palette,
    build_stylesheet,
    mono_font_family,
)
from cadence.ui.views.albums_view import AlbumsView
from cadence.ui.views.artists_view import ArtistsView
from cadence.ui.views.equalizer_view import EqualizerView
from cadence.ui.views.library_view import LibraryView
from cadence.ui.views.now_playing_view import NowPlayingView
from cadence.ui.views.playlist_view import PlaylistView
from cadence.ui.views.queue_panel import QueuePanel
from cadence.ui.views.settings_view import SettingsView
from cadence.ui.widgets.album_art import AlbumArtFrame, load_ambient_backdrop_pixmap
from cadence.ui.widgets.seek_bar import PrecisionSeekBar
from cadence.ui.widgets.spec_badge import SpecBadge
from cadence.ui.widgets.transport_button import TransportButton
from cadence.ui.widgets.update_dialog import UpdateBanner, UpdateDialog
from cadence.ui.widgets.volume_fader import HardwareVolumeFader
from cadence.updater.github_updater import GitHubUpdater
from cadence.updater.worker import UpdateCheckWorker

logger = logging.getLogger(__name__)


class _ElidedLabel(QLabel):
    """QLabel that gracefully elides long text on resize and exposes full text via tooltip."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self._full_text = text

    def set_full_text(self, text: str) -> None:
        self._full_text = text
        self._apply_elide()

    def resizeEvent(self, event: QResizeEvent | None) -> None:
        super().resizeEvent(event)
        self._apply_elide()

    def _apply_elide(self) -> None:
        avail = max(40, self.width() - 2)
        elided = self.fontMetrics().elidedText(self._full_text, Qt.TextElideMode.ElideRight, avail)
        super().setText(elided)
        self.setToolTip(self._full_text if elided != self._full_text else "")


class _AmbientCanvas(QWidget):
    """Root canvas painting solid chassis for retro themes or artwork glow for Ambient Glass."""

    def __init__(self, palette: ThemePalette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AmbientRoot")
        self._palette = palette
        self._backdrop_hash: str | None = None
        self._backdrop_pm = None

    def set_backdrop(
        self,
        palette: ThemePalette,
        art_cache_dir: Path,
        art_hash: str | None,
    ) -> None:
        self._palette = palette
        if not palette.is_modern:
            self._backdrop_hash = None
            self._backdrop_pm = None
        elif art_hash != self._backdrop_hash:
            self._backdrop_hash = art_hash
            self._backdrop_pm = load_ambient_backdrop_pixmap(art_cache_dir, art_hash) if art_hash else None
        self.update()

    def paintEvent(self, _event: object) -> None:
        painter = QPainter(self)
        p = self._palette
        w = float(self.width())
        h = float(self.height())
        if not p.is_modern:
            painter.fillRect(QRectF(0.0, 0.0, w, h), QColor(p.bg_chassis))
            painter.end()
            return

        grad = QLinearGradient(0.0, 0.0, 0.0, h)
        grad.setColorAt(0.0, QColor(p.ambient_bg_top or p.bg_chassis))
        grad.setColorAt(1.0, QColor(p.ambient_bg_bottom or p.bg_recessed))
        painter.fillRect(QRectF(0.0, 0.0, w, h), grad)

        if self._backdrop_pm is not None and not self._backdrop_pm.isNull():
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            painter.setOpacity(0.14)
            pm = self._backdrop_pm
            pm_w = float(pm.width())
            pm_h = float(pm.height())
            if pm_w > 0 and pm_h > 0:
                scale = max(w / pm_w, h / pm_h)
                draw_w = pm_w * scale
                draw_h = pm_h * scale
                dx = (w - draw_w) / 2.0
                dy = (h - draw_h) / 2.0
                painter.drawPixmap(QRectF(dx, dy, draw_w, draw_h).toRect(), pm)
            painter.restore()

        radius_main = max(w, h) * 0.72
        glow1 = QRadialGradient(QPointF(w * 0.14, h * 0.16), radius_main)
        g1 = QColor(p.ambient_glow_primary or p.accent)
        g1.setAlpha(72)
        g1_end = QColor(g1)
        g1_end.setAlpha(0)
        glow1.setColorAt(0.0, g1)
        glow1.setColorAt(1.0, g1_end)
        painter.fillRect(QRectF(0.0, 0.0, w, h), glow1)

        radius_sec = max(w, h) * 0.65
        glow2 = QRadialGradient(QPointF(w * 0.88, h * 0.84), radius_sec)
        g2 = QColor(p.ambient_glow_secondary or p.bg_elevated)
        g2.setAlpha(68)
        g2_end = QColor(g2)
        g2_end.setAlpha(0)
        glow2.setColorAt(0.0, g2)
        glow2.setColorAt(1.0, g2_end)
        painter.fillRect(QRectF(0.0, 0.0, w, h), glow2)
        painter.end()


class _ClickableTimeLabel(QLabel):
    """Monospace time readout that toggles elapsed/remaining display when clicked."""

    def __init__(self, text: str = "00:00", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self._show_remaining = False
        self._pos = 0.0
        self._dur = 0.0
        self.setObjectName("MonoReadout")
        self.setFont(QFont(mono_font_family(), 10))
        self.setFixedWidth(48)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Click to toggle remaining / total time")

    def update_time(self, pos: float, dur: float) -> None:
        self._pos = pos
        self._dur = dur
        if dur <= 0:
            self.setText("--:--")
        elif self._show_remaining:
            rem = max(0.0, dur - pos)
            self.setText(f"-{format_duration(rem)}")
        else:
            self.setText(format_duration(dur))

    def mouseReleaseEvent(self, event: QMouseEvent | None) -> None:
        if event and event.button() == Qt.MouseButton.LeftButton:
            self._show_remaining = not self._show_remaining
            self.update_time(self._pos, self._dur)
            event.accept()
            return
        super().mouseReleaseEvent(event)


class MainWindow(QMainWindow):
    """Primary desktop window for CADENCE (DAP-01)."""

    def __init__(
        self,
        paths: AppPaths,
        db: LibraryDatabase,
        controller: PlaybackController,
        enable_startup_update_check: bool = True,
    ) -> None:
        super().__init__()
        self._paths = paths
        self._db = db
        self._controller = controller
        stored_theme = db.get_setting("theme", "charcoal").lower()
        self._theme_mode: str = stored_theme if stored_theme in ("charcoal", "aluminum", "ambient") else "charcoal"
        self._dynamic_colors: bool = db.get_setting("dynamic_artwork_colors", "1") == "1"
        initial_track = controller.current_track
        initial_art_hash = initial_track.artwork_hash if initial_track else None
        self._applied_art_hash: str | None = (
            initial_art_hash if (self._theme_mode == "ambient" or self._dynamic_colors) else None
        )
        self._palette: ThemePalette = build_dynamic_theme(
            self._theme_mode,
            paths.art_cache_dir,
            initial_art_hash,
            dynamic_colors=self._dynamic_colors,
        )

        repo_slug = db.get_setting("github_repo", get_default_github_repo())
        self._updater = GitHubUpdater(__version__, repo_slug)
        self._latest_update: UpdateCheckResult | None = None
        self._scan_worker: ScanWorker | None = None
        self._update_worker: UpdateCheckWorker | None = None
        self._active_workers: set[QThread] = set()

        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(120)
        self._search_timer.timeout.connect(self._flush_pending_search)
        self._pending_search_text: str | None = None
        self._last_edited_text: str | None = None
        self._applied_search: str = ""
        self._dirty_search_views: set[str] = set()
        self._is_scrubbing: bool = False

        self.setWindowTitle(f"{APP_NAME}  {APP_MODEL}")
        self.resize(1220, 760)
        self.setMinimumSize(980, 620)

        self._build_ui()
        self._connect_signals()
        self._setup_shortcuts()
        self.apply_theme(self._theme_mode, persist=False)

        self._refresh_all_views()
        self._refresh_playlists_sidebar()
        self._sync_transport_from_controller()

        if enable_startup_update_check and db.get_setting("check_updates_on_startup", "1") == "1":
            QTimer.singleShot(1200, lambda: self.trigger_update_check(silent=True))

    # ── UI Construction ──────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        self._ambient_canvas = _AmbientCanvas(self._palette, self)
        self.setCentralWidget(self._ambient_canvas)
        root_col = QVBoxLayout(self._ambient_canvas)
        root_col.setContentsMargins(0, 0, 0, 0)
        root_col.setSpacing(0)

        # Upper body: Sidebar + Center Stage + Queue Drawer
        body_row = QHBoxLayout()
        body_row.setContentsMargins(0, 0, 0, 0)
        body_row.setSpacing(0)

        # ── Left Sidebar ──
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(212)
        sl = QVBoxLayout(sidebar)
        sl.setContentsMargins(12, 16, 12, 12)
        sl.setSpacing(4)

        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(4, 0, 4, 12)
        brand_col = QVBoxLayout()
        brand_col.setSpacing(1)
        wordmark = QLabel(APP_NAME)
        wordmark.setObjectName("BrandWordmark")
        model = QLabel(f"{APP_MODEL}  •  v{__version__}")
        model.setObjectName("BrandModel")
        brand_col.addWidget(wordmark)
        brand_col.addWidget(model)
        brand_row.addLayout(brand_col)
        brand_row.addStretch(1)
        sl.addLayout(brand_row)

        nav_legend = QLabel("LIBRARY")
        nav_legend.setObjectName("SectionLegend")
        nav_legend.setContentsMargins(6, 4, 0, 4)
        sl.addWidget(nav_legend)

        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        self._nav_buttons: dict[str, QPushButton] = {}
        nav_items = [
            ("library", "Tracks", "library"),
            ("albums", "Albums", "albums"),
            ("artists", "Artists", "artists"),
            ("now_playing", "Now Playing", "now_playing"),
            ("equalizer", "Equalizer", "equalizer"),
            ("settings", "Settings", "settings"),
        ]
        for key, label, icon in nav_items:
            btn = QPushButton(f"  {label}")
            btn.setObjectName("NavButton")
            btn.setCheckable(True)
            btn.setProperty("icon_name", icon)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked, k=key: self.navigate_to(k))
            self._nav_group.addButton(btn)
            self._nav_buttons[key] = btn
            sl.addWidget(btn)

        sl.addSpacing(12)
        pl_hdr = QHBoxLayout()
        pl_hdr.setContentsMargins(6, 4, 2, 4)
        pl_legend = QLabel("PLAYLISTS")
        pl_legend.setObjectName("SectionLegend")
        self._btn_new_pl = QPushButton()
        self._btn_new_pl.setObjectName("GhostButton")
        self._btn_new_pl.setFixedSize(22, 22)
        self._btn_new_pl.setToolTip("Create new playlist")
        self._btn_new_pl.clicked.connect(self._create_playlist)
        pl_hdr.addWidget(pl_legend)
        pl_hdr.addStretch(1)
        pl_hdr.addWidget(self._btn_new_pl)
        sl.addLayout(pl_hdr)

        self._pl_sidebar_list = QListWidget()
        self._pl_sidebar_list.setObjectName("SidebarList")
        self._pl_sidebar_list.itemClicked.connect(self._on_sidebar_playlist_clicked)
        sl.addWidget(self._pl_sidebar_list, 1)

        # Subtle GitHub update badge at bottom of sidebar
        self._update_nav_badge = QPushButton("UPDATE AVAILABLE")
        self._update_nav_badge.setObjectName("UpdateNavBadge")
        self._update_nav_badge.setCursor(Qt.CursorShape.PointingHandCursor)
        self._update_nav_badge.clicked.connect(self.open_update_dialog)
        self._update_nav_badge.hide()
        sl.addWidget(self._update_nav_badge)

        body_row.addWidget(sidebar)

        # ── Center Stage ──
        center_col = QVBoxLayout()
        center_col.setContentsMargins(0, 0, 0, 0)
        center_col.setSpacing(0)

        self._update_banner = UpdateBanner(self)
        self._update_banner.details_requested.connect(self.open_update_dialog)
        center_col.addWidget(self._update_banner)

        # Top Utility Bar
        topbar = QFrame()
        topbar.setObjectName("TopBar")
        topbar.setFixedHeight(50)
        tl = QHBoxLayout(topbar)
        tl.setContentsMargins(20, 0, 20, 0)
        tl.setSpacing(14)

        self._view_title = QLabel("LIBRARY")
        self._view_title.setObjectName("ViewTitle")
        self._view_count = QLabel("0 TRACKS")
        self._view_count.setObjectName("MonoReadout")

        self._search_input = QLineEdit()
        self._search_input.setPlaceholderText("Filter tracks, albums, artists, codec…  (Ctrl+F)")
        self._search_input.setClearButtonEnabled(True)
        self._search_input.setFixedWidth(290)
        self._search_input.textEdited.connect(self._on_search_edited)
        self._search_input.textChanged.connect(self._on_search_changed)

        tl.addWidget(self._view_title)
        tl.addWidget(self._view_count)
        tl.addStretch(1)
        tl.addWidget(self._search_input)
        center_col.addWidget(topbar)

        # Stacked Views
        self._stack = QStackedWidget()
        self.library_view = LibraryView(self._db, self._palette)
        self.albums_view = AlbumsView(self._db, self._paths.art_cache_dir, self._palette)
        self.artists_view = ArtistsView(self._db, self._paths.art_cache_dir, self._palette)
        self.now_playing_view = NowPlayingView(
            self._paths.art_cache_dir, self._controller.backend_name, self._palette
        )
        self.equalizer_view = EqualizerView(self._controller, self._palette)
        self.playlist_view = PlaylistView(self._db, self._palette)
        self.settings_view = SettingsView(self._db, self._controller.backend_name)

        self._view_indices: dict[str, int] = {
            "library": self._stack.addWidget(self.library_view),
            "albums": self._stack.addWidget(self.albums_view),
            "artists": self._stack.addWidget(self.artists_view),
            "now_playing": self._stack.addWidget(self.now_playing_view),
            "equalizer": self._stack.addWidget(self.equalizer_view),
            "playlist": self._stack.addWidget(self.playlist_view),
            "settings": self._stack.addWidget(self.settings_view),
        }
        center_col.addWidget(self._stack, 1)
        body_row.addLayout(center_col, 1)

        # ── Right Queue Drawer ──
        self.queue_panel = QueuePanel(self._controller, self._db, self._palette)
        self.queue_panel.hide()
        body_row.addWidget(self.queue_panel)

        root_col.addLayout(body_row, 1)

        # ── Bottom Transport Deck ──
        deck = QFrame()
        deck.setObjectName("TransportDeck")
        deck.setFixedHeight(80)
        dl = QHBoxLayout(deck)
        dl.setContentsMargins(16, 10, 16, 10)
        dl.setSpacing(18)

        # Left: Mini cover art + track info
        now_row = QHBoxLayout()
        now_row.setSpacing(12)
        self._deck_art = AlbumArtFrame(
            self._paths.art_cache_dir,
            size=52,
            palette=self._palette,
            clickable=True,
        )
        self._deck_art.setToolTip("Open Now Playing signal monitor")
        self._deck_art.clicked.connect(lambda: self.navigate_to("now_playing"))

        meta_v = QVBoxLayout()
        meta_v.setSpacing(2)
        meta_v.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self._deck_title = _ElidedLabel("No track loaded")
        self._deck_title.setStyleSheet("font-size: 13px; font-weight: 600;")
        self._deck_title.setFixedWidth(186)
        self._deck_artist = _ElidedLabel("CADENCE DAP-01")
        self._deck_artist.setObjectName("SecondaryText")
        self._deck_artist.setFixedWidth(186)
        meta_v.addWidget(self._deck_title)
        meta_v.addWidget(self._deck_artist)
        now_row.addWidget(self._deck_art)
        now_row.addLayout(meta_v)
        dl.addLayout(now_row)

        # Center: Transport buttons + precision seek bar
        center_v = QVBoxLayout()
        center_v.setSpacing(5)
        center_v.setContentsMargins(0, 0, 0, 0)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        btn_row.addStretch(1)
        self._btn_shuffle = TransportButton("shuffle", size=28, led=True, palette=self._palette, tooltip="Shuffle (S)")
        self._btn_prev = TransportButton("prev", size=30, palette=self._palette, tooltip="Previous (Ctrl+Left)")
        self._btn_play = TransportButton("play", size=32, primary=True, palette=self._palette, tooltip="Play / Pause (Space)")
        self._btn_next = TransportButton("next", size=30, palette=self._palette, tooltip="Next (Ctrl+Right)")
        self._btn_repeat = TransportButton("repeat", size=28, led=True, palette=self._palette, tooltip="Repeat Off / All / One (R)")
        btn_row.addWidget(self._btn_shuffle)
        btn_row.addWidget(self._btn_prev)
        btn_row.addWidget(self._btn_play)
        btn_row.addWidget(self._btn_next)
        btn_row.addWidget(self._btn_repeat)
        btn_row.addStretch(1)

        seek_row = QHBoxLayout()
        seek_row.setSpacing(8)
        self._time_elapsed = QLabel("00:00")
        self._time_elapsed.setObjectName("MonoReadout")
        self._time_elapsed.setFont(QFont(mono_font_family(), 10))
        self._time_elapsed.setFixedWidth(44)
        self._time_elapsed.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self._seek_bar = PrecisionSeekBar(self._palette)

        self._time_total = _ClickableTimeLabel("--:--")
        self._time_total.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        seek_row.addWidget(self._time_elapsed)
        seek_row.addWidget(self._seek_bar, 1)
        seek_row.addWidget(self._time_total)

        center_v.addLayout(btn_row)
        center_v.addLayout(seek_row)
        dl.addLayout(center_v, 1)

        # Right: Spec badge + Volume fader + Queue toggle
        right_row = QHBoxLayout()
        right_row.setSpacing(10)
        self._deck_spec = SpecBadge(self._palette)
        self._vol_fader = HardwareVolumeFader(self._palette)
        self._btn_eq = TransportButton(
            "equalizer", size=28, led=True, palette=self._palette, tooltip="Equalizer (E)"
        )
        self._btn_queue = TransportButton(
            "queue", size=28, led=True, palette=self._palette, tooltip="Toggle Queue (Q)"
        )
        right_row.addWidget(self._deck_spec)
        right_row.addWidget(self._vol_fader)
        right_row.addWidget(self._btn_eq)
        right_row.addWidget(self._btn_queue)
        dl.addLayout(right_row)

        root_col.addWidget(deck)

        # Initial nav state
        self._nav_buttons["library"].setChecked(True)

    # ── Signal Wiring ────────────────────────────────────────────────────────

    def _connect_signals(self) -> None:
        c = self._controller
        c.track_changed.connect(self._on_track_changed)
        c.state_changed.connect(self._on_state_changed)
        c.position_changed.connect(self._on_position_changed)
        c.queue_changed.connect(self._on_queue_changed)
        c.volume_changed.connect(self._vol_fader.set_state)
        c.modes_changed.connect(self._on_modes_changed)
        c.equalizer_changed.connect(self._on_equalizer_changed)
        c.playback_error.connect(self._on_playback_error)

        # Transport deck
        self._btn_play.clicked.connect(c.toggle_play_pause)
        self._btn_prev.clicked.connect(c.previous_track)
        self._btn_next.clicked.connect(c.next_track)
        self._btn_shuffle.clicked.connect(c.toggle_shuffle)
        self._btn_repeat.clicked.connect(c.cycle_repeat)
        self._seek_bar.seek_requested.connect(c.seek)
        self._seek_bar.preview_changed.connect(self._on_seek_preview)
        self._seek_bar.preview_ended.connect(self._on_seek_preview_ended)
        self._vol_fader.volume_changed.connect(lambda v: c.set_volume(v, persist=False))
        self._vol_fader.volume_committed.connect(lambda v: c.set_volume(v, persist=True))
        self._vol_fader.mute_toggled.connect(c.toggle_mute)
        self._btn_eq.clicked.connect(self.toggle_equalizer_view)
        self._btn_queue.clicked.connect(self.toggle_queue_panel)

        # Views
        self.library_view.play_requested.connect(lambda trks, i: c.play_tracks(trks, i))
        self.library_view.enqueue_next_requested.connect(c.enqueue_next)
        self.library_view.enqueue_end_requested.connect(c.enqueue_end)
        self.library_view.add_to_playlist_requested.connect(self._add_to_playlist)
        self.library_view.open_settings_requested.connect(lambda: self.navigate_to("settings"))
        self.library_view.clear_search_requested.connect(self._search_input.clear)

        self.albums_view.play_requested.connect(lambda trks, i, sh: c.play_tracks(trks, i, shuffle=sh))
        self.albums_view.enqueue_next_requested.connect(c.enqueue_next)
        self.albums_view.enqueue_end_requested.connect(c.enqueue_end)
        self.albums_view.add_to_playlist_requested.connect(self._add_to_playlist)

        self.artists_view.play_requested.connect(lambda trks, i, sh: c.play_tracks(trks, i, shuffle=sh))
        self.artists_view.enqueue_next_requested.connect(c.enqueue_next)
        self.artists_view.enqueue_end_requested.connect(c.enqueue_end)
        self.artists_view.add_to_playlist_requested.connect(self._add_to_playlist)
        self.now_playing_view.queue_track_activated.connect(c.play_queue_index)
        self.now_playing_view.queue_remove_requested.connect(c.remove_from_queue)
        self.now_playing_view.queue_clear_requested.connect(c.clear_queue)
        self.playlist_view.play_requested.connect(lambda trks, i, sh: c.play_tracks(trks, i, shuffle=sh))
        self.playlist_view.playlists_changed.connect(self._refresh_playlists_sidebar)
        self.playlist_view.playlist_deleted.connect(lambda _pid: self.navigate_to("library"))
        self.queue_panel.playlists_changed.connect(self._refresh_playlists_sidebar)

        # Settings
        s = self.settings_view
        s.scan_requested.connect(self.start_library_scan)
        s.theme_changed.connect(lambda name: self.apply_theme(name, persist=True))
        s.dynamic_colors_changed.connect(self.set_dynamic_colors)
        s.gapless_changed.connect(c.set_gapless)
        s.exclusive_changed.connect(c.set_exclusive_mode)
        s.replaygain_changed.connect(c.set_replaygain)
        s.check_updates_requested.connect(lambda: self.trigger_update_check(silent=False))
        s.view_update_requested.connect(self.open_update_dialog)
        s.github_repo_changed.connect(self._on_github_repo_changed)
        s.auto_update_changed.connect(
            lambda on: self._db.set_setting("check_updates_on_startup", "1" if on else "0")
        )

    def _is_text_input_focused(self) -> bool:
        focus = QApplication.focusWidget()
        return isinstance(focus, (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox))

    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence(Qt.Key.Key_Space), self).activated.connect(
            lambda: None if self._is_text_input_focused() else self._controller.toggle_play_pause()
        )
        QShortcut(QKeySequence("Ctrl+F"), self).activated.connect(self._focus_search)
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self).activated.connect(self._on_escape_pressed)
        QShortcut(QKeySequence("Q"), self).activated.connect(
            lambda: None if self._is_text_input_focused() else self.toggle_queue_panel()
        )
        QShortcut(QKeySequence("E"), self).activated.connect(
            lambda: None if self._is_text_input_focused() else self.toggle_equalizer_view()
        )
        QShortcut(QKeySequence("M"), self).activated.connect(
            lambda: None if self._is_text_input_focused() else self._controller.toggle_mute()
        )
        QShortcut(QKeySequence("S"), self).activated.connect(
            lambda: None if self._is_text_input_focused() else self._controller.toggle_shuffle()
        )
        QShortcut(QKeySequence("R"), self).activated.connect(
            lambda: None if self._is_text_input_focused() else self._controller.cycle_repeat()
        )
        QShortcut(QKeySequence("Ctrl+Right"), self).activated.connect(self._controller.next_track)
        QShortcut(QKeySequence("Ctrl+Left"), self).activated.connect(self._controller.previous_track)
        QShortcut(QKeySequence("Ctrl+Up"), self).activated.connect(
            lambda: self._controller.set_volume(self._controller.volume + 5, persist=True)
        )
        QShortcut(QKeySequence("Ctrl+Down"), self).activated.connect(
            lambda: self._controller.set_volume(self._controller.volume - 5, persist=True)
        )

    def _on_escape_pressed(self) -> None:
        if self._search_input.hasFocus():
            if self._search_input.text():
                self._search_input.clear()
            else:
                self._search_input.clearFocus()

    def _focus_search(self) -> None:
        self._search_input.setFocus()
        self._search_input.selectAll()

    def _on_seek_preview(self, pos_sec: float) -> None:
        self._is_scrubbing = True
        dur = self._controller.duration
        self._time_elapsed.setText(format_duration(pos_sec))
        self._time_total.update_time(pos_sec, dur)

    def _on_seek_preview_ended(self) -> None:
        self._is_scrubbing = False
        pos = self._controller.position
        dur = self._controller.duration
        self._time_elapsed.setText(format_duration(pos))
        self._time_total.update_time(pos, dur)

    # ── Navigation & Theme ───────────────────────────────────────────────────

    def navigate_to(self, key: str) -> None:
        if key not in self._view_indices:
            return
        if key != "playlist":
            self._pl_sidebar_list.clearSelection()
        if key in self._nav_buttons:
            self._nav_buttons[key].setChecked(True)
        self._stack.setCurrentIndex(self._view_indices[key])

        titles = {
            "library": "LIBRARY",
            "albums": "ALBUMS",
            "artists": "ARTISTS",
            "now_playing": "NOW PLAYING",
            "equalizer": "EQUALIZER",
            "playlist": "PLAYLIST",
            "settings": "SETTINGS",
        }
        self._view_title.setText(titles.get(key, key.upper()))
        self._search_input.setVisible(key in ("library", "albums", "artists"))
        if key in self._dirty_search_views:
            self._dirty_search_views.discard(key)
            if key == "library":
                self.library_view.set_search(self._applied_search)
            elif key == "albums":
                self.albums_view.set_search(self._applied_search)
            elif key == "artists":
                self.artists_view.set_search(self._applied_search)
        self._update_top_count(key)
        self._refresh_nav_icons()

    def set_dynamic_colors(self, enabled: bool, persist: bool = True) -> None:
        self._dynamic_colors = bool(enabled)
        if persist:
            self._db.set_setting("dynamic_artwork_colors", "1" if self._dynamic_colors else "0")
        self.apply_theme(self._theme_mode, persist=False)

    def apply_theme(self, name: str, persist: bool = True) -> None:
        mode = name.lower()
        if mode not in ("charcoal", "aluminum", "ambient"):
            mode = "charcoal"
        self._theme_mode = mode
        cur_track = self._controller.current_track
        art_hash = cur_track.artwork_hash if cur_track else None
        self._applied_art_hash = art_hash if (mode == "ambient" or self._dynamic_colors) else None
        p = build_dynamic_theme(
            mode,
            self._paths.art_cache_dir,
            art_hash,
            dynamic_colors=self._dynamic_colors,
        )
        self._palette = p
        if persist:
            self._db.set_setting("theme", mode)

        self.setWindowOpacity(p.window_opacity)
        self._ambient_canvas.set_backdrop(p, self._paths.art_cache_dir, art_hash if p.is_modern else None)

        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.setPalette(build_qt_palette(p))
            app.setStyleSheet(build_stylesheet(p))
        else:
            self.setPalette(build_qt_palette(p))
            self.setStyleSheet(build_stylesheet(p))

        self._deck_art.set_palette(p)
        self._seek_bar.set_palette(p)
        self._deck_spec.set_palette(p)
        self._vol_fader.set_palette(p)
        for btn in (
            self._btn_shuffle,
            self._btn_prev,
            self._btn_play,
            self._btn_next,
            self._btn_repeat,
            self._btn_eq,
            self._btn_queue,
        ):
            btn.set_palette(p)

        self.library_view.set_palette(p)
        self.albums_view.set_palette(p)
        self.artists_view.set_palette(p)
        self.now_playing_view.set_palette(p)
        self.equalizer_view.set_palette(p)
        self.playlist_view.set_palette(p)
        self.queue_panel.set_palette(p)
        self._refresh_playlists_sidebar()
        self._refresh_nav_icons()

    def _refresh_nav_icons(self) -> None:
        p = self._palette
        for btn in self._nav_buttons.values():
            icon_name = str(btn.property("icon_name") or "library")
            color = p.accent if btn.isChecked() else p.text_secondary
            btn.setIcon(render_icon(icon_name, color, 15))
        self._btn_new_pl.setIcon(render_icon("plus", p.text_secondary, 13))
        self._update_nav_badge.setIcon(render_icon("download", p.accent, 13))

    def toggle_equalizer_view(self) -> None:
        if self._stack.currentIndex() == self._view_indices["equalizer"]:
            self.navigate_to("library")
        else:
            self.navigate_to("equalizer")

    def toggle_queue_panel(self) -> None:
        visible = not self.queue_panel.isVisible()
        self.queue_panel.setVisible(visible)
        self._btn_queue.set_led_active(visible)
        if visible:
            self.queue_panel.refresh()

    # ── Library & Playlists ──────────────────────────────────────────────────

    def _refresh_all_views(self) -> None:
        self.library_view.refresh()
        self.albums_view.refresh()
        self.artists_view.refresh()
        self.playlist_view.refresh()
        self._update_top_count()

    def _active_view_key(self) -> str:
        idx = self._stack.currentIndex()
        for key, view_idx in self._view_indices.items():
            if view_idx == idx:
                return key
        return "library"

    def _update_top_count(self, key: str | None = None) -> None:
        stats = self._db.get_library_stats()
        resolved_key = key or self._active_view_key()
        has_search = bool(self._applied_search.strip())
        if resolved_key == "albums":
            if has_search:
                shown = len(self.albums_view._albums)
                self._view_count.setText(f"{shown} / {stats.album_count} ALBUMS")
            else:
                self._view_count.setText(f"{stats.album_count} ALBUMS")
        elif resolved_key == "artists":
            if has_search:
                shown = len(self.artists_view._artists)
                self._view_count.setText(f"{shown} / {stats.artist_count} ARTISTS")
            else:
                self._view_count.setText(f"{stats.artist_count} ARTISTS")
        elif resolved_key == "equalizer":
            if not self._controller.eq_enabled:
                self._view_count.setText("10-BAND  •  BYPASSED")
            else:
                self._view_count.setText(f"10-BAND  •  {self._controller.eq_preset.upper()}")
        elif resolved_key in ("settings", "now_playing", "playlist"):
            self._view_count.setText("")
        else:
            if has_search:
                shown = len(self.library_view.current_tracks())
                self._view_count.setText(f"{shown} / {stats.track_count} TRACKS")
            else:
                hires = f"  •  {stats.hires_count} HI-RES" if stats.hires_count else ""
                self._view_count.setText(f"{stats.track_count} TRACKS{hires}")

    def _on_search_edited(self, text: str) -> None:
        self._last_edited_text = text
        self._pending_search_text = text
        self._search_timer.start()

    def _on_search_changed(self, text: str) -> None:
        # User typing is debounced via textEdited; programmatic setText() and Clear apply immediately.
        if text == self._last_edited_text:
            self._last_edited_text = None
            return
        self._search_timer.stop()
        self._pending_search_text = None
        self._apply_search(text)

    def _flush_pending_search(self) -> None:
        if self._pending_search_text is None:
            return
        text = self._pending_search_text
        self._pending_search_text = None
        self._apply_search(text)

    def _apply_search(self, text: str) -> None:
        self._applied_search = text
        active_key = self._active_view_key()
        searchable = ("library", "albums", "artists")
        if active_key == "library":
            self.library_view.set_search(text)
        elif active_key == "albums":
            self.albums_view.set_search(text)
        elif active_key == "artists":
            self.artists_view.set_search(text)
        else:
            self.library_view.set_search(text)
        self._dirty_search_views = {k for k in searchable if k != active_key and not (active_key not in searchable and k == "library")}
        self._update_top_count(active_key)

    def _refresh_playlists_sidebar(self) -> None:
        self._pl_sidebar_list.clear()
        for pl in self._db.list_playlists():
            item = QListWidgetItem(f"{pl.name}  ({pl.track_count})")
            item.setData(Qt.ItemDataRole.UserRole, pl.id)
            item.setIcon(render_icon("playlist", self._palette.text_secondary, 13))
            self._pl_sidebar_list.addItem(item)

    def _create_playlist(self) -> None:
        name, ok = QInputDialog.getText(self, "New Playlist", "Playlist name:")
        if ok and name.strip():
            try:
                pl = self._db.create_playlist(name.strip())
                self._refresh_playlists_sidebar()
                self.playlist_view.load_playlist(pl.id)
                self.navigate_to("playlist")
            except Exception as exc:  # noqa: BLE001
                QMessageBox.warning(self, "Playlist Error", str(exc))

    def _on_sidebar_playlist_clicked(self, item: QListWidgetItem) -> None:
        pid = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(pid, int):
            self._nav_group.setExclusive(False)
            for b in self._nav_buttons.values():
                b.setChecked(False)
            self._nav_group.setExclusive(True)
            self._refresh_nav_icons()
            self.playlist_view.load_playlist(pid)
            self._stack.setCurrentIndex(self._view_indices["playlist"])
            self._view_title.setText("PLAYLIST")
            self._search_input.setVisible(False)
            self._view_count.setText("")

    def _add_to_playlist(self, playlist_id: int, track_ids: list[int]) -> None:
        self._db.add_tracks_to_playlist(playlist_id, track_ids)
        self._refresh_playlists_sidebar()
        self.playlist_view.refresh()

    def _cleanup_worker(self, worker: QThread) -> None:
        """Wait for a finished QThread to exit completely before releasing references."""
        worker.wait()
        self._active_workers.discard(worker)
        if self._scan_worker is worker:
            self._scan_worker = None
        if self._update_worker is worker:
            self._update_worker = None
        worker.deleteLater()

    def start_library_scan(self) -> None:
        if self._scan_worker is not None:
            return
        self.settings_view.set_scan_running(True)
        worker = ScanWorker(self._db, self._paths.art_cache_dir, parent=self)
        worker.progress.connect(self._on_scan_progress)
        worker.finished_scan.connect(self._on_scan_finished)
        worker.error.connect(self._on_scan_error)
        worker.finished.connect(lambda w=worker: self._cleanup_worker(w))
        self._active_workers.add(worker)
        self._scan_worker = worker
        worker.start()

    def _on_scan_progress(self, prog: ScanProgress) -> None:
        self.settings_view.update_scan_progress(prog)

    def _on_scan_finished(self, res: ScanResult) -> None:
        self.settings_view.update_scan_result(res)
        self._refresh_all_views()

    def _on_scan_error(self, msg: str) -> None:
        self.settings_view.set_scan_running(False)
        QMessageBox.warning(self, "Scan Error", msg)

    # ── Controller Sync ──────────────────────────────────────────────────────

    def _sync_transport_from_controller(self) -> None:
        self._vol_fader.set_state(self._controller.volume, self._controller.muted)
        self._on_modes_changed(
            self._controller.queue.shuffle,
            self._controller.queue.repeat_mode,
        )
        self._btn_eq.set_led_active(self._controller.eq_is_active)
        self._on_track_changed(self._controller.current_track)
        self._on_state_changed(self._controller.state)

    def _sync_now_playing_queue(self) -> None:
        entries, active_row = self._controller.queue.ordered_queue()
        self.now_playing_view.set_queue(
            entries,
            active_row,
            shuffle=self._controller.queue.shuffle,
            repeat_mode=self._controller.queue.repeat_mode,
        )

    def _on_track_changed(self, track: Track | None) -> None:
        art_hash = track.artwork_hash if track else None
        if (self._theme_mode == "ambient" or self._dynamic_colors) and art_hash != self._applied_art_hash:
            self.apply_theme(self._theme_mode, persist=False)

        self._deck_art.set_artwork(art_hash)
        self._deck_spec.set_track(track)
        self.library_view.set_active_track(track)
        self.now_playing_view.set_track(track)
        self.now_playing_view.set_playback_state(
            self._controller.state,
            self._controller.get_output_specs(),
        )
        self._sync_now_playing_queue()

        if track is None:
            self._deck_title.set_full_text("No track loaded")
            self._deck_artist.set_full_text(f"{APP_NAME} {APP_MODEL}")
            self._time_elapsed.setText("00:00")
            self._time_total.update_time(0.0, 0.0)
            self._seek_bar.set_progress(0.0, 0.0)
        else:
            self._deck_title.set_full_text(track.title)
            self._deck_artist.set_full_text(track.artist)
            self._time_total.update_time(0.0, track.duration)
            self._seek_bar.set_progress(0.0, track.duration)

        if self.queue_panel.isVisible():
            self.queue_panel.refresh()

    def _on_state_changed(self, state: PlaybackState) -> None:
        icon_name = "pause" if state == PlaybackState.PLAYING else "play"
        self._btn_play.set_icon_name(icon_name)
        self.now_playing_view.set_playback_state(
            state,
            self._controller.get_output_specs(),
        )

    def _on_position_changed(self, pos: float, dur: float) -> None:
        if not self._is_scrubbing:
            self._time_elapsed.setText(format_duration(pos))
            self._time_total.update_time(pos, dur)
        self._seek_bar.set_progress(pos, dur)

    def _on_queue_changed(self) -> None:
        self.now_playing_view.set_track(self._controller.current_track)
        self._sync_now_playing_queue()
        if self.queue_panel.isVisible():
            self.queue_panel.refresh()

    def _on_modes_changed(self, shuffle: bool, repeat: RepeatMode) -> None:
        self._btn_shuffle.set_led_active(shuffle)
        if repeat == RepeatMode.ONE:
            self._btn_repeat.set_icon_name("repeat_one")
            self._btn_repeat.set_led_active(True)
        elif repeat == RepeatMode.ALL:
            self._btn_repeat.set_icon_name("repeat")
            self._btn_repeat.set_led_active(True)
        else:
            self._btn_repeat.set_icon_name("repeat")
            self._btn_repeat.set_led_active(False)
        self._sync_now_playing_queue()

    def _on_equalizer_changed(self, _enabled: bool, _preset: str, _bands: list[float]) -> None:
        self._btn_eq.set_led_active(self._controller.eq_is_active)
        if self._stack.currentIndex() == self._view_indices["equalizer"]:
            self._update_top_count("equalizer")

    def _on_playback_error(self, message: str) -> None:
        logger.warning("Playback error: %s", message)
        self._view_count.setText(f"ERR: {message[:48]}")
        self._view_count.setToolTip(message)

    # ── GitHub Auto-Updater ──────────────────────────────────────────────────

    def _on_github_repo_changed(self, slug: str) -> None:
        clean = slug.strip() or get_default_github_repo()
        self._db.set_setting("github_repo", clean)
        self._updater.repo_slug = clean

    def trigger_update_check(self, silent: bool = False) -> None:
        if self._update_worker is not None:
            return
        worker = UpdateCheckWorker(self._updater, silent=silent, parent=self)
        worker.checked.connect(self._on_update_checked)
        worker.finished.connect(lambda w=worker: self._cleanup_worker(w))
        self._active_workers.add(worker)
        self._update_worker = worker
        worker.start()

    def _on_update_checked(self, result: UpdateCheckResult) -> None:
        self.apply_update_result(result)

    def apply_update_result(self, result: UpdateCheckResult) -> None:
        """Apply a completed update check result to banner, sidebar badge, and Settings."""
        self.settings_view.set_update_result(result)
        if result.update_available and result.release is not None:
            self._latest_update = result
            self._update_banner.show_update(result)
            self._update_nav_badge.setText(f"  UPDATE v{result.release.version}")
            self._update_nav_badge.show()
        elif result.status == "up_to_date":
            self._latest_update = None
            self._update_banner.hide()
            self._update_nav_badge.hide()

    def open_update_dialog(self) -> None:
        if self._latest_update is None or not self._latest_update.update_available:
            return
        dlg = UpdateDialog(self._updater, self._latest_update, self._paths.updates_dir, self)
        dlg.quit_requested.connect(self.close)
        dlg.exec()

    # ── Shutdown ─────────────────────────────────────────────────────────────

    def closeEvent(self, event: QCloseEvent | None) -> None:
        if self._scan_worker is not None:
            self._scan_worker.cancel()
        for worker in list(self._active_workers):
            worker.wait(2000)
        self._controller.shutdown()
        self._db.close()
        super().closeEvent(event)
