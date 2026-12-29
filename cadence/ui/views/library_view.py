"""LibraryView — crisp sortable track table with monospace technical specs."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QEvent, QObject, QPoint, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QDesktopServices, QFont, QKeyEvent
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QLabel,
    QMenu,
    QPushButton,
    QStackedLayout,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cadence.core.models import Track, format_duration
from cadence.library.database import LibraryDatabase
from cadence.ui.theme import CHARCOAL, ThemePalette, mono_font_family

_COLUMNS = ("#", "TITLE", "ARTIST", "ALBUM", "FORMAT", "TIME")
_SORT_KEYS = ("track_number", "title", "artist", "album", "codec", "duration")


class LibraryView(QWidget):
    """Sortable, searchable track table with hardware-crisp typography."""

    play_requested = pyqtSignal(list, int)  # (tracks, start_index)
    enqueue_next_requested = pyqtSignal(object)  # Track
    enqueue_end_requested = pyqtSignal(object)  # Track
    add_to_playlist_requested = pyqtSignal(int, list)  # (playlist_id, track_ids)
    open_settings_requested = pyqtSignal()
    clear_search_requested = pyqtSignal()

    def __init__(
        self,
        db: LibraryDatabase,
        palette: ThemePalette = CHARCOAL,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._db = db
        self._palette = palette
        self._tracks: list[Track] = []
        self._search = ""
        self._sort_col = 2  # artist
        self._sort_desc = False
        self._active_track_id: int | None = None

        self._stack = QStackedLayout(self)
        self._stack.setContentsMargins(0, 0, 0, 0)

        # Table page
        self._table = QTableWidget(0, len(_COLUMNS))
        self._table.setHorizontalHeaderLabels(_COLUMNS)
        self._table.setAlternatingRowColors(True)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setShowGrid(False)
        v_header = self._table.verticalHeader()
        assert v_header is not None
        v_header.setVisible(False)
        v_header.setDefaultSectionSize(34)
        self._table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._table.customContextMenuRequested.connect(self._show_context_menu)
        self._table.cellDoubleClicked.connect(self._on_double_click)
        self._table.installEventFilter(self)

        header = self._table.horizontalHeader()
        assert header is not None
        header.setHighlightSections(False)
        header.setSectionsClickable(True)
        header.sectionClicked.connect(self._on_header_clicked)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(0, 46)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self._table.setColumnWidth(2, 144)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        self._table.setColumnWidth(3, 148)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(4, 126)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(5, 72)
        header.setSortIndicatorShown(True)
        header.setSortIndicator(self._sort_col, Qt.SortOrder.AscendingOrder)

        # Empty state page
        empty = QWidget()
        empty_layout = QVBoxLayout(empty)
        empty_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.setSpacing(8)
        self._empty_title = QLabel("LIBRARY EMPTY")
        self._empty_title.setObjectName("SectionLegend")
        self._empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_sub = QLabel(
            "Add a music folder in Settings to index FLAC, WAV, ALAC, MP3, OGG, and Opus files."
        )
        self._empty_sub.setObjectName("SecondaryText")
        self._empty_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._btn_add_folder = QPushButton("+ ADD MUSIC FOLDER")
        self._btn_add_folder.setObjectName("AccentButton")
        self._btn_add_folder.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_add_folder.clicked.connect(self.open_settings_requested.emit)
        self._btn_clear_filter = QPushButton("CLEAR FILTER")
        self._btn_clear_filter.setObjectName("GhostButton")
        self._btn_clear_filter.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_clear_filter.clicked.connect(self.clear_search_requested.emit)
        self._btn_clear_filter.hide()
        empty_layout.addWidget(self._empty_title)
        empty_layout.addWidget(self._empty_sub)
        empty_layout.addSpacing(8)
        empty_layout.addWidget(self._btn_add_folder, 0, Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(self._btn_clear_filter, 0, Qt.AlignmentFlag.AlignCenter)

        self._stack.addWidget(self._table)
        self._stack.addWidget(empty)

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._render_rows()

    def set_search(self, query: str) -> None:
        self._search = query
        self.refresh()

    def set_active_track(self, track: Track | None) -> None:
        self._active_track_id = track.id if track else None
        self._update_active_highlights()

    def current_tracks(self) -> list[Track]:
        return list(self._tracks)

    def refresh(self) -> None:
        sort_key = _SORT_KEYS[self._sort_col]
        self._tracks = self._db.get_tracks(
            search=self._search,
            sort_by=sort_key,
            sort_desc=self._sort_desc,
        )
        if not self._tracks:
            if self._search.strip():
                self._empty_title.setText("NO MATCHING TRACKS")
                self._empty_sub.setText(f'No tracks matched "{self._search.strip()}".')
                self._btn_add_folder.hide()
                self._btn_clear_filter.show()
            else:
                self._empty_title.setText("LIBRARY EMPTY")
                self._empty_sub.setText(
                    "Add a music folder in Settings to index FLAC, WAV, ALAC, MP3, OGG, and Opus files."
                )
                self._btn_clear_filter.hide()
                self._btn_add_folder.show()
            self._stack.setCurrentIndex(1)
            return
        self._stack.setCurrentIndex(0)
        self._render_rows()

    def _render_rows(self) -> None:
        mono = QFont(mono_font_family(), 10)
        mono_bold = QFont(mono_font_family(), 10)
        mono_bold.setWeight(QFont.Weight.DemiBold)
        p = self._palette

        self._table.setRowCount(len(self._tracks))
        for row, track in enumerate(self._tracks):
            is_active = self._active_track_id is not None and track.id == self._active_track_id
            num_text = "▶" if is_active else (f"{track.track_number:02d}" if track.track_number else "—")

            it_num = QTableWidgetItem(num_text)
            it_num.setFont(mono_bold if is_active else mono)
            it_num.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            it_title = QTableWidgetItem(track.title)
            it_artist = QTableWidgetItem(track.artist)
            it_album = QTableWidgetItem(track.album)

            it_fmt = QTableWidgetItem(track.spec_short_text)
            it_fmt.setFont(mono_bold if track.is_hires else mono)
            it_fmt.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

            it_dur = QTableWidgetItem(format_duration(track.duration))
            it_dur.setFont(mono)
            it_dur.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

            if is_active:
                accent_c = QColor(p.accent)
                it_num.setForeground(accent_c)
                it_title.setForeground(accent_c)
            else:
                it_num.setForeground(QColor(p.text_muted))
                it_artist.setForeground(QColor(p.text_secondary))
                it_album.setForeground(QColor(p.text_secondary))
                it_dur.setForeground(QColor(p.text_secondary))

            it_fmt.setForeground(QColor(p.accent if track.is_hires else p.text_muted))

            self._table.setItem(row, 0, it_num)
            self._table.setItem(row, 1, it_title)
            self._table.setItem(row, 2, it_artist)
            self._table.setItem(row, 3, it_album)
            self._table.setItem(row, 4, it_fmt)
            self._table.setItem(row, 5, it_dur)

    def _update_active_highlights(self) -> None:
        if not self._tracks:
            return
        p = self._palette
        mono = QFont(mono_font_family(), 10)
        mono_bold = QFont(mono_font_family(), 10)
        mono_bold.setWeight(QFont.Weight.DemiBold)
        for row, track in enumerate(self._tracks):
            is_active = self._active_track_id is not None and track.id == self._active_track_id
            it_num = self._table.item(row, 0)
            it_title = self._table.item(row, 1)
            if it_num:
                it_num.setText("▶" if is_active else (f"{track.track_number:02d}" if track.track_number else "—"))
                it_num.setFont(mono_bold if is_active else mono)
                it_num.setForeground(QColor(p.accent if is_active else p.text_muted))
            if it_title:
                it_title.setForeground(QColor(p.accent if is_active else p.text_primary))

    def _on_header_clicked(self, col: int) -> None:
        if col == self._sort_col:
            self._sort_desc = not self._sort_desc
        else:
            self._sort_col = col
            self._sort_desc = False
        order = Qt.SortOrder.DescendingOrder if self._sort_desc else Qt.SortOrder.AscendingOrder
        h_header = self._table.horizontalHeader()
        if h_header is not None:
            h_header.setSortIndicator(self._sort_col, order)
        self.refresh()

    def _on_double_click(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._tracks):
            self.play_requested.emit(list(self._tracks), row)

    def eventFilter(self, obj: QObject | None, event: QEvent | None) -> bool:
        if obj is self._table and event is not None and event.type() == QEvent.Type.KeyPress:
            if isinstance(event, QKeyEvent) and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                row = self._table.currentRow()
                if 0 <= row < len(self._tracks):
                    self.play_requested.emit(list(self._tracks), row)
                    return True
        return super().eventFilter(obj, event)

    def _show_context_menu(self, pos: QPoint) -> None:
        row = self._table.rowAt(pos.y())
        if not (0 <= row < len(self._tracks)):
            return
        track = self._tracks[row]
        menu = QMenu(self)
        act_play = menu.addAction("Play Now")
        act_next = menu.addAction("Play Next")
        act_end = menu.addAction("Add to Queue")
        menu.addSeparator()

        playlists = self._db.list_playlists()
        pl_menu = menu.addMenu("Add to Playlist")
        pl_actions: dict[object, int] = {}
        if pl_menu is not None:
            if playlists and track.id is not None:
                for pl in playlists:
                    act = pl_menu.addAction(pl.name)
                    pl_actions[act] = pl.id
            else:
                disabled = pl_menu.addAction("(No playlists)")
                if disabled is not None:
                    disabled.setEnabled(False)

        menu.addSeparator()
        act_reveal = menu.addAction("Open File Location")

        viewport = self._table.viewport()
        if viewport is None:
            return
        chosen = menu.exec(viewport.mapToGlobal(pos))
        if chosen is None:
            return
        if chosen == act_play:
            self.play_requested.emit(list(self._tracks), row)
        elif chosen == act_next:
            self.enqueue_next_requested.emit(track)
        elif chosen == act_end:
            self.enqueue_end_requested.emit(track)
        elif chosen == act_reveal:
            parent_dir = str(Path(track.file_path).parent)
            QDesktopServices.openUrl(QUrl.fromLocalFile(parent_dir))
        elif chosen in pl_actions and track.id is not None:
            self.add_to_playlist_requested.emit(pl_actions[chosen], [track.id])
