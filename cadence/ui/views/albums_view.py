"""AlbumsView — crisp square album grid with drill-down AlbumDetailPane."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QMouseEvent, QResizeEvent, QShowEvent
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cadence.core.models import Album, Track, format_duration
from cadence.library.database import LibraryDatabase
from cadence.ui.icons import render_icon
from cadence.ui.theme import CHARCOAL, ThemePalette, mono_font_family
from cadence.ui.widgets.album_art import AlbumArtFrame


class AlbumCard(QFrame):
    """Clickable square album card showing artwork, title, artist, year, and codec."""

    clicked = pyqtSignal(object)  # Album

    def __init__(
        self,
        album: Album,
        art_cache_dir: Path,
        palette: ThemePalette,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._album = album
        self.setObjectName("AlbumCard")
        self.setFixedWidth(188)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)

        art = AlbumArtFrame(art_cache_dir, size=166, palette=palette, parent=self)
        art.set_artwork(album.artwork_hash)
        layout.addWidget(art, 0, Qt.AlignmentFlag.AlignCenter)

        title = QLabel(album.album)
        title.setStyleSheet(f"font-size: 12px; font-weight: 600; color: {palette.text_primary}; border: none;")
        title.setToolTip(album.album)
        title.setMaximumWidth(166)
        layout.addWidget(title)

        artist = QLabel(album.artist)
        artist.setStyleSheet(f"font-size: 11px; color: {palette.text_secondary}; border: none;")
        artist.setMaximumWidth(166)
        layout.addWidget(artist)

        meta_row = QHBoxLayout()
        meta_row.setContentsMargins(0, 2, 0, 0)
        meta_row.setSpacing(4)
        year_text = str(album.year) if album.year else "—"
        yr = QLabel(year_text)
        yr.setStyleSheet(
            f"font-family: '{mono_font_family()}'; font-size: 10px; color: {palette.text_muted}; border: none;"
        )
        fmt = QLabel(album.codec_summary)
        fmt_color = palette.accent if album.is_hires else palette.text_muted
        fmt.setStyleSheet(
            f"font-family: '{mono_font_family()}'; font-size: 9px; font-weight: 600; color: {fmt_color}; border: none;"
        )
        meta_row.addWidget(yr)
        meta_row.addStretch(1)
        meta_row.addWidget(fmt)
        layout.addLayout(meta_row)

    def mouseReleaseEvent(self, event: QMouseEvent | None) -> None:
        if event and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self._album)
            event.accept()
            return
        super().mouseReleaseEvent(event)


class AlbumDetailPane(QWidget):
    """Reusable album hero header and tracklist pane."""

    back_requested = pyqtSignal()
    play_requested = pyqtSignal(list, int, bool)  # (tracks, start_index, shuffle)

    def __init__(
        self,
        db: LibraryDatabase,
        art_cache_dir: Path,
        palette: ThemePalette = CHARCOAL,
        back_label: str = "BACK TO ALBUMS",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._db = db
        self._palette = palette
        self._album: Album | None = None
        self._tracks: list[Track] = []

        dl = QVBoxLayout(self)
        dl.setContentsMargins(20, 16, 20, 12)
        dl.setSpacing(14)

        self._btn_back = QPushButton(back_label)
        self._btn_back.setObjectName("GhostButton")
        self._btn_back.setIcon(render_icon("back", palette.text_secondary, 13))
        self._btn_back.clicked.connect(self.back_requested.emit)
        back_row = QHBoxLayout()
        back_row.addWidget(self._btn_back)
        back_row.addStretch(1)
        dl.addLayout(back_row)

        hero = QHBoxLayout()
        hero.setSpacing(20)
        self._detail_art = AlbumArtFrame(art_cache_dir, size=168, palette=palette)
        hero.addWidget(self._detail_art)

        info_col = QVBoxLayout()
        info_col.setSpacing(5)
        self._detail_legend = QLabel("ALBUM")
        self._detail_legend.setObjectName("SectionLegend")
        self._detail_title = QLabel("")
        self._detail_title.setStyleSheet("font-size: 22px; font-weight: 700;")
        self._detail_artist = QLabel("")
        self._detail_artist.setObjectName("SecondaryText")
        self._detail_meta = QLabel("")
        self._detail_meta.setObjectName("MonoReadout")

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self._btn_play_album = QPushButton("PLAY ALBUM")
        self._btn_play_album.setObjectName("AccentButton")
        self._btn_play_album.clicked.connect(self._play_album)
        self._btn_shuffle_album = QPushButton("SHUFFLE")
        self._btn_shuffle_album.clicked.connect(self._shuffle_album)
        btn_row.addWidget(self._btn_play_album)
        btn_row.addWidget(self._btn_shuffle_album)
        btn_row.addStretch(1)

        info_col.addStretch(1)
        info_col.addWidget(self._detail_legend)
        info_col.addWidget(self._detail_title)
        info_col.addWidget(self._detail_artist)
        info_col.addWidget(self._detail_meta)
        info_col.addSpacing(8)
        info_col.addLayout(btn_row)
        hero.addLayout(info_col, 1)
        dl.addLayout(hero)

        self._detail_table = QTableWidget(0, 4)
        self._detail_table.setHorizontalHeaderLabels(("#", "TITLE", "FORMAT", "TIME"))
        self._detail_table.setAlternatingRowColors(True)
        self._detail_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._detail_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._detail_table.setShowGrid(False)
        dv = self._detail_table.verticalHeader()
        assert dv is not None
        dv.setVisible(False)
        dv.setDefaultSectionSize(34)
        self._detail_table.cellDoubleClicked.connect(self._on_detail_double_click)
        dh = self._detail_table.horizontalHeader()
        assert dh is not None
        dh.setHighlightSections(False)
        dh.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self._detail_table.setColumnWidth(0, 46)
        dh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        dh.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self._detail_table.setColumnWidth(2, 126)
        dh.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self._detail_table.setColumnWidth(3, 72)
        dl.addWidget(self._detail_table, 1)

    def active_album(self) -> Album | None:
        return self._album

    def tracks(self) -> list[Track]:
        return list(self._tracks)

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._btn_back.setIcon(render_icon("back", palette.text_secondary, 13))
        self._detail_art.set_palette(palette)
        if self._album is not None:
            self._populate(self._album)

    def set_album(self, album: Album) -> None:
        self._album = album
        self._populate(album)

    def refresh(self) -> None:
        if self._album is not None:
            self._populate(self._album)

    def _populate(self, album: Album) -> None:
        self._detail_art.set_artwork(album.artwork_hash)
        self._detail_title.setText(album.album)
        self._detail_artist.setText(album.artist)
        yr = f"{album.year}  •  " if album.year else ""
        self._tracks = self._db.get_tracks(
            album=album.album,
            artist=album.artist,
            sort_by="track_number",
        )
        total_dur = sum(t.duration for t in self._tracks) if self._tracks else album.total_duration
        self._detail_meta.setText(
            f"{yr}{len(self._tracks)} TRACKS  •  {format_duration(total_dur)}  •  {album.codec_summary}"
        )
        mono = QFont(mono_font_family(), 10)
        self._detail_table.setRowCount(len(self._tracks))
        for row, track in enumerate(self._tracks):
            num = QTableWidgetItem(f"{track.track_number:02d}" if track.track_number else "—")
            num.setFont(mono)
            num.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            num.setForeground(QColor(self._palette.text_muted))

            title = QTableWidgetItem(track.title)

            fmt = QTableWidgetItem(track.spec_short_text)
            fmt.setFont(mono)
            fmt.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            fmt.setForeground(QColor(self._palette.accent if track.is_hires else self._palette.text_muted))

            dur = QTableWidgetItem(format_duration(track.duration))
            dur.setFont(mono)
            dur.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            dur.setForeground(QColor(self._palette.text_secondary))

            self._detail_table.setItem(row, 0, num)
            self._detail_table.setItem(row, 1, title)
            self._detail_table.setItem(row, 2, fmt)
            self._detail_table.setItem(row, 3, dur)

    def _on_detail_double_click(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._tracks):
            self.play_requested.emit(list(self._tracks), row, False)

    def _play_album(self) -> None:
        if self._tracks:
            self.play_requested.emit(list(self._tracks), 0, False)

    def _shuffle_album(self) -> None:
        if self._tracks:
            self.play_requested.emit(list(self._tracks), 0, True)


class AlbumsView(QWidget):
    """Switchable album grid and detailed album tracklist view."""

    play_requested = pyqtSignal(list, int, bool)  # (tracks, start_index, shuffle)

    def __init__(
        self,
        db: LibraryDatabase,
        art_cache_dir: Path,
        palette: ThemePalette = CHARCOAL,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._db = db
        self._art_cache_dir = art_cache_dir
        self._palette = palette
        self._search = ""
        self._albums: list[Album] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self._stack = QStackedWidget()
        outer.addWidget(self._stack)

        self._last_cols = -1
        # Page 0: Grid
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._grid_host = QWidget()
        self._grid_host.setObjectName("StageCanvas")
        self._grid = QGridLayout(self._grid_host)
        self._grid.setContentsMargins(20, 18, 20, 20)
        self._grid.setSpacing(16)
        self._grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self._scroll.setWidget(self._grid_host)
        self._stack.addWidget(self._scroll)

        # Page 1: Detail
        self._detail_pane = AlbumDetailPane(db, art_cache_dir, palette, back_label="BACK TO ALBUMS")
        self._detail_pane.back_requested.connect(self._show_grid)
        self._detail_pane.play_requested.connect(self.play_requested.emit)
        self._stack.addWidget(self._detail_pane)

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._rebuild_grid()
        self._detail_pane.set_palette(palette)

    def set_search(self, query: str) -> None:
        self._search = query
        self.refresh()

    def refresh(self) -> None:
        self._albums = self._db.get_albums(search=self._search)
        self._rebuild_grid()
        if self._stack.currentIndex() == 1:
            self._detail_pane.refresh()

    def _show_grid(self) -> None:
        self._stack.setCurrentIndex(0)
        if self._albums and self._compute_cols() != self._last_cols:
            self._rebuild_grid()

    def _clear_grid(self) -> None:
        while self._grid.count():
            item = self._grid.takeAt(0)
            if item is None:
                continue
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

    def _compute_cols(self) -> int:
        avail = max(380, self.width() - 40)
        return max(2, avail // 206)

    def _rebuild_grid(self) -> None:
        self._clear_grid()
        if not self._albums:
            empty = QLabel("No albums indexed yet." if not self._search else "No matching albums.")
            empty.setObjectName("SecondaryText")
            self._grid.addWidget(empty, 0, 0)
            return
        cols = self._compute_cols()
        self._last_cols = cols
        for idx, album in enumerate(self._albums):
            card = AlbumCard(album, self._art_cache_dir, self._palette)
            card.clicked.connect(self._open_album)
            self._grid.addWidget(card, idx // cols, idx % cols)

    def showEvent(self, event: QShowEvent | None) -> None:
        super().showEvent(event)
        if self._albums and self._stack.currentIndex() == 0:
            if self._compute_cols() != self._last_cols:
                self._rebuild_grid()

    def resizeEvent(self, event: QResizeEvent | None) -> None:
        super().resizeEvent(event)
        if self._albums and self._stack.currentIndex() == 0:
            if self._compute_cols() != self._last_cols:
                self._rebuild_grid()

    def _open_album(self, album: Album) -> None:
        self._detail_pane.set_album(album)
        self._stack.setCurrentIndex(1)
