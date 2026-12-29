"""ArtistsView — two-pane master-detail artist index with album grid and drill-down."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QPoint, Qt, pyqtSignal
from PyQt6.QtGui import QResizeEvent, QShowEvent
from PyQt6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from cadence.core.models import Album, Artist, Track, format_duration
from cadence.library.database import LibraryDatabase
from cadence.ui.theme import CHARCOAL, ThemePalette
from cadence.ui.views.albums_view import AlbumCard, AlbumDetailPane, _show_album_context_menu


class ArtistsView(QWidget):
    """Master-detail artist directory showing each artist's albums with drill-down."""

    play_requested = pyqtSignal(list, int, bool)  # (tracks, start_idx, shuffle)
    enqueue_next_requested = pyqtSignal(object)  # Track
    enqueue_end_requested = pyqtSignal(object)  # Track
    add_to_playlist_requested = pyqtSignal(int, list)  # (playlist_id, track_ids)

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
        self._artists: list[Artist] = []
        self._tracks: list[Track] = []
        self._albums: list[Album] = []
        self._selected_artist_name: str | None = None
        self._active_album: Album | None = None
        self._last_cols = -1

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self._splitter = QSplitter(Qt.Orientation.Horizontal)
        self._splitter.splitterMoved.connect(lambda _pos, _idx: self._relayout_grid_if_needed())
        layout.addWidget(self._splitter)

        self._artist_list = QListWidget()
        self._artist_list.setObjectName("ArtistList")
        self._artist_list.setMinimumWidth(220)
        self._artist_list.setMaximumWidth(320)
        self._artist_list.currentRowChanged.connect(self._on_artist_selected)
        self._splitter.addWidget(self._artist_list)

        self._right_stack = QStackedWidget()

        # Page 0: Artist Overview & Albums Grid
        overview = QWidget()
        ol = QVBoxLayout(overview)
        ol.setContentsMargins(0, 0, 0, 0)
        ol.setSpacing(0)

        hdr_wrap = QWidget()
        hdr = QHBoxLayout(hdr_wrap)
        hdr.setContentsMargins(20, 16, 20, 12)
        hdr.setSpacing(12)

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
        self._btn_play.setEnabled(False)
        self._btn_play.clicked.connect(lambda: self._emit_play(0, False))
        self._btn_shuffle = QPushButton("SHUFFLE")
        self._btn_shuffle.setEnabled(False)
        self._btn_shuffle.clicked.connect(lambda: self._emit_play(0, True))
        hdr.addWidget(self._btn_play)
        hdr.addWidget(self._btn_shuffle)
        ol.addWidget(hdr_wrap)

        divider = QFrame()
        divider.setObjectName("HairlineH")
        ol.addWidget(divider)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._grid_host = QWidget()
        self._grid_host.setObjectName("StageCanvas")
        self._grid = QGridLayout(self._grid_host)
        self._grid.setContentsMargins(20, 16, 20, 20)
        self._grid.setSpacing(16)
        self._grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self._scroll.setWidget(self._grid_host)
        ol.addWidget(self._scroll, 1)

        self._right_stack.addWidget(overview)

        # Page 1: Album Detail
        self._detail_pane = AlbumDetailPane(
            db,
            art_cache_dir,
            palette,
            back_label="BACK TO ALBUMS",
        )
        self._detail_pane.back_requested.connect(self._show_artist_albums)
        self._detail_pane.play_requested.connect(self.play_requested.emit)
        self._detail_pane.enqueue_next_requested.connect(self.enqueue_next_requested.emit)
        self._detail_pane.enqueue_end_requested.connect(self.enqueue_end_requested.emit)
        self._detail_pane.add_to_playlist_requested.connect(self.add_to_playlist_requested.emit)
        self._right_stack.addWidget(self._detail_pane)

        self._splitter.addWidget(self._right_stack)
        self._splitter.setStretchFactor(1, 1)

    def albums(self) -> list[Album]:
        return list(self._albums)

    def is_detail_open(self) -> bool:
        return self._right_stack.currentIndex() == 1

    def open_album(self, album: Album) -> None:
        self._active_album = album
        self._detail_pane.set_album(album)
        self._right_stack.setCurrentIndex(1)

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._detail_pane.set_palette(palette)
        self._rebuild_grid()

    def set_search(self, query: str) -> None:
        self._search = query
        self.refresh()

    def refresh(self) -> None:
        prev_name = (
            self._artists[self._artist_list.currentRow()].name
            if (0 <= self._artist_list.currentRow() < len(self._artists))
            else None
        )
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
            self._albums = []
            self._active_album = None
            self._selected_artist_name = None
            self._right_stack.setCurrentIndex(0)
            self._artist_title.setText("NO ARTISTS" if not self._search else "NO MATCHES")
            self._artist_meta.setText("")
            self._btn_play.setEnabled(False)
            self._btn_shuffle.setEnabled(False)
            self._rebuild_grid()

    def _on_artist_selected(self, row: int) -> None:
        if not (0 <= row < len(self._artists)):
            return
        artist = self._artists[row]
        if self._selected_artist_name is None or artist.name.lower() != self._selected_artist_name.lower():
            self._active_album = None
            self._right_stack.setCurrentIndex(0)
        self._selected_artist_name = artist.name

        self._tracks = self._db.get_tracks(artist=artist.name, sort_by="album")
        self._albums = self._db.get_albums(artist=artist.name)

        self._artist_title.setText(artist.name)
        total_dur = sum(t.duration for t in self._tracks)
        alb_count = len(self._albums)
        alb_word = "ALBUM" if alb_count == 1 else "ALBUMS"
        trk_word = "TRACK" if len(self._tracks) == 1 else "TRACKS"
        self._artist_meta.setText(
            f"{alb_count} {alb_word}  •  {len(self._tracks)} {trk_word}  •  {format_duration(total_dur)}"
        )
        has_tracks = bool(self._tracks)
        self._btn_play.setEnabled(has_tracks)
        self._btn_shuffle.setEnabled(has_tracks)

        self._rebuild_grid()

        if self._right_stack.currentIndex() == 1 and self._active_album is not None:
            target_alb = self._active_album.album.lower()
            target_art = self._active_album.artist.lower()
            matched = next(
                (a for a in self._albums if a.album.lower() == target_alb and a.artist.lower() == target_art),
                None,
            )
            if matched is not None:
                self._active_album = matched
                self._detail_pane.set_album(matched)
            else:
                self._active_album = None
                self._right_stack.setCurrentIndex(0)

    def _show_artist_albums(self) -> None:
        self._active_album = None
        self._right_stack.setCurrentIndex(0)
        self._relayout_grid_if_needed()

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
        vp = self._scroll.viewport()
        avail_w = vp.width() if (vp is not None and vp.width() > 0) else self._right_stack.width()
        return max(1, (avail_w - 24) // 204)

    def _relayout_grid_if_needed(self) -> None:
        if self._albums and self._right_stack.currentIndex() == 0:
            if self._compute_cols() != self._last_cols:
                self._rebuild_grid()

    def _rebuild_grid(self) -> None:
        self._clear_grid()
        if not self._albums:
            if not self._artists:
                msg = "No artists indexed yet." if not self._search else "No matching artists."
            else:
                msg = "No albums found for this artist."
            empty = QLabel(msg)
            empty.setObjectName("SecondaryText")
            self._grid.addWidget(empty, 0, 0)
            self._last_cols = -1
            return
        cols = self._compute_cols()
        self._last_cols = cols
        for idx, album in enumerate(self._albums):
            card = AlbumCard(album, self._art_cache_dir, self._palette)
            card.clicked.connect(self.open_album)
            card.context_menu_requested.connect(self._on_card_context_menu)
            self._grid.addWidget(card, idx // cols, idx % cols)

    def _on_card_context_menu(self, album: Album, global_pos: QPoint) -> None:
        _show_album_context_menu(
            self,
            self._db,
            album,
            global_pos,
            self.play_requested,
            self.enqueue_end_requested,
            self.add_to_playlist_requested,
        )

    def showEvent(self, event: QShowEvent | None) -> None:
        super().showEvent(event)
        self._relayout_grid_if_needed()

    def resizeEvent(self, event: QResizeEvent | None) -> None:
        super().resizeEvent(event)
        self._relayout_grid_if_needed()

    def _emit_play(self, row: int, shuffle: bool) -> None:
        if self._tracks and 0 <= row < len(self._tracks):
            self.play_requested.emit(list(self._tracks), row, shuffle)
