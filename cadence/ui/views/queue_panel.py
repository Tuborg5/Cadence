"""QueuePanel — collapsible right drawer displaying Now Playing and reorderable Up Next."""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from cadence.core.controller import PlaybackController
from cadence.core.models import format_duration
from cadence.library.database import LibraryDatabase
from cadence.ui.icons import render_icon
from cadence.ui.theme import CHARCOAL, ThemePalette, mono_font_family


class QueuePanel(QFrame):
    """Collapsible playback queue pane with reorder, remove, clear, and save-as-playlist."""

    playlists_changed = pyqtSignal()

    def __init__(
        self,
        controller: PlaybackController,
        db: LibraryDatabase,
        palette: ThemePalette = CHARCOAL,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._controller = controller
        self._db = db
        self._palette = palette
        self.setObjectName("QueuePanel")
        self.setFixedWidth(292)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Header
        hdr = QFrame()
        hdr.setFixedHeight(44)
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(14, 0, 10, 0)
        hl.setSpacing(6)
        title = QLabel("QUEUE")
        title.setObjectName("SectionLegend")
        self._count_label = QLabel("0")
        self._count_label.setObjectName("MonoReadout")
        hl.addWidget(title)
        hl.addWidget(self._count_label)
        hl.addStretch(1)

        btn_save = QPushButton("SAVE")
        btn_save.setObjectName("GhostButton")
        btn_save.setToolTip("Save queue as playlist")
        btn_save.clicked.connect(self._save_as_playlist)

        btn_clear = QPushButton("CLEAR")
        btn_clear.setObjectName("GhostButton")
        btn_clear.setToolTip("Clear playback queue")
        btn_clear.clicked.connect(self._controller.clear_queue)

        hl.addWidget(btn_save)
        hl.addWidget(btn_clear)
        layout.addWidget(hdr)

        line = QFrame()
        line.setObjectName("HairlineH")
        layout.addWidget(line)

        # Now Playing block
        now_box = QWidget()
        nl = QVBoxLayout(now_box)
        nl.setContentsMargins(14, 10, 14, 10)
        nl.setSpacing(2)
        np_legend = QLabel("NOW PLAYING")
        np_legend.setObjectName("SectionLegend")
        self._np_title = QLabel("—")
        self._np_title.setStyleSheet("font-size: 12px; font-weight: 600;")
        self._np_artist = QLabel("")
        self._np_artist.setObjectName("SecondaryText")
        nl.addWidget(np_legend)
        nl.addWidget(self._np_title)
        nl.addWidget(self._np_artist)
        layout.addWidget(now_box)

        line2 = QFrame()
        line2.setObjectName("HairlineH")
        layout.addWidget(line2)

        # Up Next controls
        ctrl_row = QHBoxLayout()
        ctrl_row.setContentsMargins(14, 6, 10, 4)
        ctrl_row.setSpacing(4)
        up_lbl = QLabel("TRACK ORDER")
        up_lbl.setObjectName("SectionLegend")
        ctrl_row.addWidget(up_lbl)
        ctrl_row.addStretch(1)

        self._btn_up = QPushButton()
        self._btn_up.setObjectName("GhostButton")
        self._btn_up.setFixedSize(22, 22)
        self._btn_up.setToolTip("Move selected up")
        self._btn_up.clicked.connect(self._move_up)

        self._btn_down = QPushButton()
        self._btn_down.setObjectName("GhostButton")
        self._btn_down.setFixedSize(22, 22)
        self._btn_down.setToolTip("Move selected down")
        self._btn_down.clicked.connect(self._move_down)

        self._btn_remove = QPushButton()
        self._btn_remove.setObjectName("GhostButton")
        self._btn_remove.setFixedSize(22, 22)
        self._btn_remove.setToolTip("Remove selected")
        self._btn_remove.clicked.connect(self._remove_selected)

        ctrl_row.addWidget(self._btn_up)
        ctrl_row.addWidget(self._btn_down)
        ctrl_row.addWidget(self._btn_remove)
        layout.addLayout(ctrl_row)

        self._list = QListWidget()
        self._list.setObjectName("QueueList")
        self._list.itemDoubleClicked.connect(
            lambda _it: self._controller.play_queue_index(self._list.currentRow())
        )
        layout.addWidget(self._list, 1)

        self._apply_icons()
        self.refresh()

    def _apply_icons(self) -> None:
        c = self._palette.text_secondary
        self._btn_up.setIcon(render_icon("up", c, 12))
        self._btn_down.setIcon(render_icon("down", c, 12))
        self._btn_remove.setIcon(render_icon("close", c, 11))

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._apply_icons()
        self.refresh()

    def refresh(self) -> None:
        tracks = self._controller.queue.tracks
        cur_idx = self._controller.queue.current_index
        cur = self._controller.queue.current_track()

        self._count_label.setText(str(len(tracks)))
        if cur is not None:
            self._np_title.setText(cur.title)
            self._np_artist.setText(f"{cur.artist}  •  {cur.spec_short_text}")
        else:
            self._np_title.setText("—")
            self._np_artist.setText("Queue empty")

        selected = self._list.currentRow()
        mono = QFont(mono_font_family(), 10)
        p = self._palette
        self._list.clear()
        for idx, trk in enumerate(tracks):
            prefix = "▶ " if idx == cur_idx else f"{idx + 1:02d} "
            item = QListWidgetItem(f"{prefix}{trk.title}   {format_duration(trk.duration)}")
            item.setFont(mono)
            item.setToolTip(f"{trk.artist} — {trk.album}")
            if idx == cur_idx:
                item.setForeground(QColor(p.accent))
            elif idx < cur_idx:
                item.setForeground(QColor(p.text_muted))
            else:
                item.setForeground(QColor(p.text_primary))
            self._list.addItem(item)
        if 0 <= selected < self._list.count():
            self._list.setCurrentRow(selected)

    def _move_up(self) -> None:
        row = self._list.currentRow()
        if row > 0:
            self._controller.move_queue_item(row, row - 1)
            self._list.setCurrentRow(row - 1)

    def _move_down(self) -> None:
        row = self._list.currentRow()
        if 0 <= row < self._list.count() - 1:
            self._controller.move_queue_item(row, row + 1)
            self._list.setCurrentRow(row + 1)

    def _remove_selected(self) -> None:
        row = self._list.currentRow()
        if 0 <= row < self._list.count():
            self._controller.remove_from_queue(row)

    def _save_as_playlist(self) -> None:
        ids = [t.id for t in self._controller.queue.tracks if t.id is not None]
        if not ids:
            return
        name, ok = QInputDialog.getText(self, "Save Queue as Playlist", "Playlist name:")
        if ok and name.strip():
            pl = self._db.create_playlist(name.strip())
            self._db.add_tracks_to_playlist(pl.id, ids)
            self.playlists_changed.emit()
