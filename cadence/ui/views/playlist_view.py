"""PlaylistView — custom playlist management with drag-drop and button reordering."""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor, QDropEvent, QFont
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from cadence.core.models import Playlist, Track, format_duration
from cadence.library.database import LibraryDatabase
from cadence.ui.icons import render_icon
from cadence.ui.theme import CHARCOAL, ThemePalette, mono_font_family


class _ReorderListWidget(QListWidget):
    """QListWidget emitting ``reordered`` after internal drag-drop moves."""

    reordered = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)

    def dropEvent(self, event: QDropEvent | None) -> None:
        super().dropEvent(event)
        self.reordered.emit()


class PlaylistView(QWidget):
    """Displays and edits a user-created playlist with persisted track ordering."""

    play_requested = pyqtSignal(list, int, bool)  # (tracks, start_idx, shuffle)
    playlists_changed = pyqtSignal()
    playlist_deleted = pyqtSignal(int)

    def __init__(
        self,
        db: LibraryDatabase,
        palette: ThemePalette = CHARCOAL,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._db = db
        self._palette = palette
        self._playlist: Playlist | None = None
        self._tracks: list[Track] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 12)
        layout.setSpacing(12)

        hdr = QHBoxLayout()
        info = QVBoxLayout()
        info.setSpacing(3)
        legend = QLabel("CUSTOM PLAYLIST")
        legend.setObjectName("SectionLegend")
        self._title = QLabel("—")
        self._title.setStyleSheet("font-size: 22px; font-weight: 700;")
        self._meta = QLabel("")
        self._meta.setObjectName("MonoReadout")
        info.addWidget(legend)
        info.addWidget(self._title)
        info.addWidget(self._meta)
        hdr.addLayout(info, 1)

        self._btn_play = QPushButton("PLAY")
        self._btn_play.setObjectName("AccentButton")
        self._btn_play.clicked.connect(lambda: self._play(0, False))
        self._btn_shuffle = QPushButton("SHUFFLE")
        self._btn_shuffle.clicked.connect(lambda: self._play(0, True))
        self._btn_rename = QPushButton("RENAME")
        self._btn_rename.clicked.connect(self._rename)
        self._btn_delete = QPushButton("DELETE")
        self._btn_delete.setObjectName("DangerButton")
        self._btn_delete.clicked.connect(self._delete)
        hdr.addWidget(self._btn_play)
        hdr.addWidget(self._btn_shuffle)
        hdr.addWidget(self._btn_rename)
        hdr.addWidget(self._btn_delete)
        layout.addLayout(hdr)

        # Track ordering toolbar
        order_bar = QHBoxLayout()
        order_bar.setSpacing(6)
        hint = QLabel("DRAG TO REORDER OR USE CONTROLS")
        hint.setObjectName("SectionLegend")
        order_bar.addWidget(hint)
        order_bar.addStretch(1)

        self._btn_up = QPushButton("UP")
        self._btn_up.setObjectName("GhostButton")
        self._btn_up.clicked.connect(self._move_up)
        self._btn_down = QPushButton("DOWN")
        self._btn_down.setObjectName("GhostButton")
        self._btn_down.clicked.connect(self._move_down)
        self._btn_remove = QPushButton("REMOVE")
        self._btn_remove.setObjectName("GhostButton")
        self._btn_remove.clicked.connect(self._remove_selected)
        order_bar.addWidget(self._btn_up)
        order_bar.addWidget(self._btn_down)
        order_bar.addWidget(self._btn_remove)
        layout.addLayout(order_bar)

        self._list = _ReorderListWidget()
        self._list.setObjectName("QueueList")
        self._list.reordered.connect(self._persist_list_order)
        self._list.itemDoubleClicked.connect(lambda _it: self._play(self._list.currentRow(), False))
        layout.addWidget(self._list, 1)

        self._apply_icons()

    def _apply_icons(self) -> None:
        c = self._palette.text_secondary
        self._btn_up.setIcon(render_icon("up", c, 12))
        self._btn_down.setIcon(render_icon("down", c, 12))
        self._btn_remove.setIcon(render_icon("close", c, 11))

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._apply_icons()
        self._render_tracks()

    def load_playlist(self, playlist_id: int) -> None:
        self._playlist = self._db.get_playlist(playlist_id)
        self.refresh()

    def refresh(self) -> None:
        if self._playlist is None:
            return
        updated = self._db.get_playlist(self._playlist.id)
        if updated is None:
            self._playlist = None
            self._tracks = []
            self._list.clear()
            return
        self._playlist = updated
        self._tracks = self._db.get_playlist_tracks(updated.id)
        self._title.setText(updated.name)
        total = sum(t.duration for t in self._tracks)
        self._meta.setText(f"{len(self._tracks)} TRACKS  •  {format_duration(total)}")
        self._render_tracks()

    def _render_tracks(self) -> None:
        mono = QFont(mono_font_family(), 10)
        self._list.clear()
        for idx, track in enumerate(self._tracks, start=1):
            text = f"{idx:02d}   {track.title}   —   {track.artist}   [{track.spec_short_text}]   {format_duration(track.duration)}"
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, track.id)
            item.setFont(mono)
            item.setForeground(QColor(self._palette.text_primary))
            self._list.addItem(item)

    def _persist_list_order(self) -> None:
        if self._playlist is None:
            return
        new_ids: list[int] = []
        for i in range(self._list.count()):
            it = self._list.item(i)
            if it is None:
                continue
            tid = it.data(Qt.ItemDataRole.UserRole)
            if isinstance(tid, int):
                new_ids.append(tid)
        self._db.reorder_playlist(self._playlist.id, new_ids)
        self.refresh()
        self.playlists_changed.emit()

    def _move_up(self) -> None:
        row = self._list.currentRow()
        if self._playlist is None or row <= 0:
            return
        item = self._list.takeItem(row)
        self._list.insertItem(row - 1, item)
        self._list.setCurrentRow(row - 1)
        self._persist_list_order()
        self._list.setCurrentRow(row - 1)

    def _move_down(self) -> None:
        row = self._list.currentRow()
        if self._playlist is None or row < 0 or row >= self._list.count() - 1:
            return
        item = self._list.takeItem(row)
        self._list.insertItem(row + 1, item)
        self._list.setCurrentRow(row + 1)
        self._persist_list_order()
        self._list.setCurrentRow(row + 1)

    def _remove_selected(self) -> None:
        row = self._list.currentRow()
        if self._playlist is None or not (0 <= row < len(self._tracks)):
            return
        self._db.remove_playlist_track_at(self._playlist.id, row)
        self.refresh()
        self.playlists_changed.emit()

    def _rename(self) -> None:
        if self._playlist is None:
            return
        new_name, ok = QInputDialog.getText(
            self,
            "Rename Playlist",
            "New playlist name:",
            text=self._playlist.name,
        )
        if ok and new_name.strip():
            try:
                self._db.rename_playlist(self._playlist.id, new_name.strip())
                self.refresh()
                self.playlists_changed.emit()
            except Exception as exc:  # noqa: BLE001
                QMessageBox.warning(self, "Rename Failed", str(exc))

    def _delete(self) -> None:
        if self._playlist is None:
            return
        reply = QMessageBox.question(
            self,
            "Delete Playlist",
            f'Delete playlist "{self._playlist.name}"? Your audio files will not be deleted.',
        )
        if reply == QMessageBox.StandardButton.Yes:
            pid = self._playlist.id
            self._db.delete_playlist(pid)
            self._playlist = None
            self.playlists_changed.emit()
            self.playlist_deleted.emit(pid)

    def _play(self, row: int, shuffle: bool) -> None:
        if self._tracks and 0 <= row < len(self._tracks):
            self.play_requested.emit(list(self._tracks), row, shuffle)
