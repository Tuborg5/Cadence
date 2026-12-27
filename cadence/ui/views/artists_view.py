"""ArtistsView — two-pane master-detail artist index and track browser."""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cadence.core.models import Artist, Track, format_duration
from cadence.library.database import LibraryDatabase
from cadence.ui.theme import CHARCOAL, ThemePalette, mono_font_family


class ArtistsView(QWidget):
    """Master-detail artist directory with instant track playback."""

    play_requested = pyqtSignal(list, int, bool)  # (tracks, start_idx, shuffle)

    def __init__(
        self,
        db: LibraryDatabase,
        palette: ThemePalette = CHARCOAL,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._db = db
        self._palette = palette
        self._search = ""
        self._artists: list[Artist] = []
        self._tracks: list[Track] = []

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        layout.addWidget(splitter)

        self._artist_list = QListWidget()
        self._artist_list.setObjectName("ArtistList")
        self._artist_list.setMinimumWidth(220)
        self._artist_list.setMaximumWidth(320)
        self._artist_list.currentRowChanged.connect(self._on_artist_selected)
        splitter.addWidget(self._artist_list)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(20, 16, 20, 12)
        rl.setSpacing(12)

        hdr = QHBoxLayout()
        info = QVBoxLayout()
        info.setSpacing(2)
        self._artist_title = QLabel("SELECT AN ARTIST")
        self._artist_title.setStyleSheet("font-size: 20px; font-weight: 700;")
        self._artist_meta = QLabel("")
        self._artist_meta.setObjectName("MonoReadout")
        info.addWidget(self._artist_title)
        info.addWidget(self._artist_meta)
        hdr.addLayout(info, 1)

        self._btn_play = QPushButton("PLAY ALL")
        self._btn_play.setObjectName("AccentButton")
        self._btn_play.clicked.connect(lambda: self._emit_play(0, False))
        self._btn_shuffle = QPushButton("SHUFFLE")
        self._btn_shuffle.clicked.connect(lambda: self._emit_play(0, True))
        hdr.addWidget(self._btn_play)
        hdr.addWidget(self._btn_shuffle)
        rl.addLayout(hdr)

        self._table = QTableWidget(0, 5)
        self._table.setHorizontalHeaderLabels(("#", "TITLE", "ALBUM", "FORMAT", "TIME"))
        self._table.setAlternatingRowColors(True)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setShowGrid(False)
        v_header = self._table.verticalHeader()
        assert v_header is not None
        v_header.setVisible(False)
        v_header.setDefaultSectionSize(34)
        self._table.cellDoubleClicked.connect(lambda r, _c: self._emit_play(r, False))
        hh = self._table.horizontalHeader()
        assert hh is not None
        hh.setHighlightSections(False)
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(0, 46)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self._table.setColumnWidth(2, 178)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(3, 126)
        hh.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(4, 72)
        rl.addWidget(self._table, 1)

        splitter.addWidget(right)
        splitter.setStretchFactor(1, 1)

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._render_tracks()

    def set_search(self, query: str) -> None:
        self._search = query
        self.refresh()

    def refresh(self) -> None:
        prev_name = self._artists[self._artist_list.currentRow()].name if (
            0 <= self._artist_list.currentRow() < len(self._artists)
        ) else None
        self._artists = self._db.get_artists(search=self._search)
        self._artist_list.blockSignals(True)
        self._artist_list.clear()
        select_idx = 0 if self._artists else -1
        for i, artist in enumerate(self._artists):
            item = QListWidgetItem(f"{artist.name}\n{artist.album_count} alb • {artist.track_count} trk")
            self._artist_list.addItem(item)
            if prev_name and artist.name == prev_name:
                select_idx = i
        self._artist_list.blockSignals(False)
        if select_idx >= 0:
            self._artist_list.setCurrentRow(select_idx)
            self._on_artist_selected(select_idx)
        else:
            self._tracks = []
            self._artist_title.setText("NO ARTISTS" if not self._search else "NO MATCHES")
            self._artist_meta.setText("")
            self._table.setRowCount(0)

    def _on_artist_selected(self, row: int) -> None:
        if not (0 <= row < len(self._artists)):
            return
        artist = self._artists[row]
        self._tracks = self._db.get_tracks(artist=artist.name, sort_by="album")
        self._artist_title.setText(artist.name)
        total_dur = sum(t.duration for t in self._tracks)
        self._artist_meta.setText(
            f"{artist.album_count} ALBUMS  •  {artist.track_count} TRACKS  •  {format_duration(total_dur)}"
        )
        self._render_tracks()

    def _render_tracks(self) -> None:
        mono = QFont(mono_font_family(), 10)
        p = self._palette
        self._table.setRowCount(len(self._tracks))
        for row, track in enumerate(self._tracks):
            num = QTableWidgetItem(f"{track.track_number:02d}" if track.track_number else "—")
            num.setFont(mono)
            num.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            num.setForeground(QColor(p.text_muted))

            title = QTableWidgetItem(track.title)
            album = QTableWidgetItem(track.album)
            album.setForeground(QColor(p.text_secondary))

            fmt = QTableWidgetItem(track.spec_short_text)
            fmt.setFont(mono)
            fmt.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            fmt.setForeground(QColor(p.accent if track.is_hires else p.text_muted))

            dur = QTableWidgetItem(format_duration(track.duration))
            dur.setFont(mono)
            dur.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            dur.setForeground(QColor(p.text_secondary))

            self._table.setItem(row, 0, num)
            self._table.setItem(row, 1, title)
            self._table.setItem(row, 2, album)
            self._table.setItem(row, 3, fmt)
            self._table.setItem(row, 4, dur)

    def _emit_play(self, row: int, shuffle: bool) -> None:
        if self._tracks and 0 <= row < len(self._tracks):
            self.play_requested.emit(list(self._tracks), row, shuffle)
