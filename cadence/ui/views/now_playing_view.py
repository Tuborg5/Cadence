"""NowPlayingView — dedicated DAP audiophile stage with telemetry and full playback queue."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from PyQt6.QtCore import QEvent, QObject, QPoint, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QKeyEvent
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cadence.core.models import (
    AudioOutputStats,
    PlaybackState,
    RepeatMode,
    Track,
    format_bitrate,
    format_duration,
    format_sample_rate,
)
from cadence.ui.theme import CHARCOAL, ThemePalette, mono_font_family
from cadence.ui.widgets.album_art import AlbumArtFrame
from cadence.ui.widgets.spec_badge import SpecBadge


class _TelemetryCell(QFrame):
    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TelemetryCell")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(3)
        self._label = QLabel(label)
        self._label.setObjectName("SectionLegend")
        self._value = QLabel("—")
        self._value.setObjectName("MonoValueLarge")
        layout.addWidget(self._label)
        layout.addWidget(self._value)

    def set_value(self, text: str) -> None:
        self._value.setText(text)


class NowPlayingView(QWidget):
    """Focused hardware DAP deck showing cover art, telemetry specs, and full queue."""

    queue_track_activated = pyqtSignal(int)  # real queue_index
    queue_remove_requested = pyqtSignal(int)  # real queue_index
    queue_clear_requested = pyqtSignal()

    def __init__(
        self,
        art_cache_dir: Path,
        backend_name: str,
        palette: ThemePalette = CHARCOAL,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._palette = palette
        self._backend_name = backend_name
        self._queue_entries: list[tuple[int, Track]] = []
        self._active_row: int = -1
        self._shuffle: bool = False
        self._repeat_mode: RepeatMode = RepeatMode.OFF

        self.setObjectName("StageCanvas")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(32, 20, 32, 18)
        outer.setSpacing(18)

        top_row = QHBoxLayout()
        top_row.setSpacing(28)

        self._art = AlbumArtFrame(art_cache_dir, size=248, palette=palette)
        top_row.addWidget(self._art, 0, Qt.AlignmentFlag.AlignTop)

        meta_col = QVBoxLayout()
        meta_col.setSpacing(7)
        meta_col.setAlignment(Qt.AlignmentFlag.AlignTop)

        legend_row = QHBoxLayout()
        legend_row.setSpacing(10)
        legend = QLabel("NOW PLAYING  //  SIGNAL MONITOR")
        legend.setObjectName("SectionLegend")
        self._status_pill = QLabel("STOPPED")
        self._status_pill.setObjectName("StatusPill")
        self._status_pill.setProperty("state", "stopped")
        legend_row.addWidget(legend)
        legend_row.addWidget(self._status_pill)
        legend_row.addStretch(1)
        meta_col.addLayout(legend_row)

        self._title = QLabel("NO TRACK LOADED")
        self._title.setStyleSheet("font-size: 26px; font-weight: 700;")
        self._title.setWordWrap(True)
        meta_col.addWidget(self._title)

        self._artist = QLabel("Select a track from Library, Albums, Artists, or Playlists")
        self._artist.setStyleSheet("font-size: 15px; font-weight: 500;")
        self._artist.setObjectName("SecondaryText")
        meta_col.addWidget(self._artist)

        self._album = QLabel("")
        self._album.setObjectName("MutedText")
        meta_col.addWidget(self._album)

        meta_col.addSpacing(6)
        self._spec_badge = SpecBadge(palette)
        badge_row = QHBoxLayout()
        badge_row.addWidget(self._spec_badge)
        badge_row.addStretch(1)
        meta_col.addLayout(badge_row)

        meta_col.addSpacing(10)

        # Recessed 2x3 telemetry matrix
        grid = QGridLayout()
        grid.setSpacing(8)
        self._cell_codec = _TelemetryCell("CODEC")
        self._cell_sr = _TelemetryCell("SAMPLE RATE")
        self._cell_bd = _TelemetryCell("BIT DEPTH")
        self._cell_br = _TelemetryCell("BITRATE")
        self._cell_ch = _TelemetryCell("CHANNELS")
        self._cell_eng = _TelemetryCell("ENGINE")
        self._cell_eng.set_value(backend_name)
        grid.addWidget(self._cell_codec, 0, 0)
        grid.addWidget(self._cell_sr, 0, 1)
        grid.addWidget(self._cell_bd, 0, 2)
        grid.addWidget(self._cell_br, 1, 0)
        grid.addWidget(self._cell_ch, 1, 1)
        grid.addWidget(self._cell_eng, 1, 2)
        meta_col.addLayout(grid)

        top_row.addLayout(meta_col, 1)
        outer.addLayout(top_row)

        # Full playback queue plate
        queue_plate = QFrame()
        queue_plate.setObjectName("RecessedPlate")
        ql = QVBoxLayout(queue_plate)
        ql.setContentsMargins(0, 0, 0, 0)
        ql.setSpacing(0)

        hdr = QHBoxLayout()
        hdr.setContentsMargins(14, 8, 12, 8)
        hdr.setSpacing(10)
        q_legend = QLabel("QUEUE")
        q_legend.setObjectName("SectionLegend")
        self._queue_summary = QLabel("EMPTY")
        self._queue_summary.setObjectName("MonoReadout")
        self._btn_clear_queue = QPushButton("CLEAR")
        self._btn_clear_queue.setObjectName("GhostButton")
        self._btn_clear_queue.setToolTip("Clear playback queue")
        self._btn_clear_queue.setEnabled(False)
        self._btn_clear_queue.clicked.connect(self.queue_clear_requested.emit)
        hdr.addWidget(q_legend)
        hdr.addWidget(self._queue_summary)
        hdr.addStretch(1)
        hdr.addWidget(self._btn_clear_queue)
        ql.addLayout(hdr)

        divider = QFrame()
        divider.setObjectName("HairlineH")
        ql.addWidget(divider)

        self._queue_stack = QStackedWidget()

        # Page 0: Full queue table
        self._queue_table = QTableWidget(0, 6)
        self._queue_table.setHorizontalHeaderLabels(("#", "TITLE", "ARTIST", "ALBUM", "FORMAT", "TIME"))
        self._queue_table.setAlternatingRowColors(True)
        self._queue_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._queue_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._queue_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._queue_table.setShowGrid(False)
        self._queue_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._queue_table.customContextMenuRequested.connect(self._show_queue_context_menu)
        self._queue_table.cellDoubleClicked.connect(self._on_queue_double_click)
        self._queue_table.installEventFilter(self)
        vh = self._queue_table.verticalHeader()
        assert vh is not None
        vh.setVisible(False)
        vh.setDefaultSectionSize(32)
        hh = self._queue_table.horizontalHeader()
        assert hh is not None
        hh.setHighlightSections(False)
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self._queue_table.setColumnWidth(0, 46)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self._queue_table.setColumnWidth(2, 170)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        self._queue_table.setColumnWidth(3, 170)
        hh.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self._queue_table.setColumnWidth(4, 120)
        hh.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self._queue_table.setColumnWidth(5, 72)
        self._queue_stack.addWidget(self._queue_table)

        # Page 1: Empty queue state
        empty_box = QWidget()
        el = QVBoxLayout(empty_box)
        el.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_lbl = QLabel("Queue is empty — select a track from Library, Albums, Artists, or Playlists.")
        empty_lbl.setObjectName("SecondaryText")
        empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        el.addWidget(empty_lbl)
        self._queue_stack.addWidget(empty_box)
        self._queue_stack.setCurrentIndex(1)

        ql.addWidget(self._queue_stack, 1)
        outer.addWidget(queue_plate, 1)

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._art.set_palette(palette)
        self._spec_badge.set_palette(palette)
        self._render_queue()

    def set_track(self, track: Track | None, next_track: Track | None = None) -> None:
        _ = next_track  # kept for backwards compatibility
        self._art.set_artwork(track.artwork_hash if track else None)
        self._spec_badge.set_track(track)
        if track is None:
            self._title.setText("NO TRACK LOADED")
            self._artist.setText("Select a track from Library, Albums, Artists, or Playlists")
            self._album.setText("")
            self._cell_codec.set_value("—")
            self._cell_sr.set_value("—")
            self._cell_bd.set_value("—")
            self._cell_br.set_value("—")
            self._cell_ch.set_value("—")
        else:
            self._title.setText(track.title)
            self._artist.setText(track.artist)
            year_part = f" ({track.year})" if track.year else ""
            genre_part = f"  •  {track.genre}" if track.genre else ""
            self._album.setText(f"{track.album}{year_part}{genre_part}")
            self._cell_codec.set_value(track.codec)
            self._cell_sr.set_value(format_sample_rate(track.sample_rate))
            self._cell_bd.set_value(f"{track.bit_depth}-bit" if track.bit_depth else "Lossy")
            self._cell_br.set_value(format_bitrate(track.bitrate))
            ch = track.channels
            ch_str = "Stereo (2.0)" if ch == 2 else ("Mono (1.0)" if ch == 1 else (f"{ch} ch" if ch else "—"))
            self._cell_ch.set_value(ch_str)

    def set_queue(
        self,
        entries: Sequence[tuple[int, Track]],
        active_row: int,
        shuffle: bool = False,
        repeat_mode: RepeatMode = RepeatMode.OFF,
    ) -> None:
        self._queue_entries = list(entries)
        self._active_row = active_row
        self._shuffle = shuffle
        self._repeat_mode = repeat_mode
        self._render_queue()

    def _render_queue(self) -> None:
        has_items = bool(self._queue_entries)
        self._btn_clear_queue.setEnabled(has_items)

        if not has_items:
            self._queue_summary.setText("EMPTY")
            self._queue_table.setRowCount(0)
            self._queue_stack.setCurrentIndex(1)
            return

        total_dur = sum(t.duration for _qi, t in self._queue_entries)
        count = len(self._queue_entries)
        summary_parts = [f"{count} {'TRACK' if count == 1 else 'TRACKS'}", format_duration(total_dur)]
        if self._shuffle:
            summary_parts.append("SHUFFLE")
        if self._repeat_mode == RepeatMode.ALL:
            summary_parts.append("REPEAT ALL")
        elif self._repeat_mode == RepeatMode.ONE:
            summary_parts.append("REPEAT ONE")
        self._queue_summary.setText("  •  ".join(summary_parts))

        p = self._palette
        mono = QFont(mono_font_family(), 10)
        mono_bold = QFont(mono_font_family(), 10)
        mono_bold.setWeight(QFont.Weight.DemiBold)

        self._queue_stack.setCurrentIndex(0)
        self._queue_table.setRowCount(count)
        for row, (queue_idx, track) in enumerate(self._queue_entries):
            is_active = row == self._active_row
            is_played = self._active_row >= 0 and row < self._active_row

            num_text = "▶" if is_active else f"{row + 1:02d}"
            it_num = QTableWidgetItem(num_text)
            it_num.setData(Qt.ItemDataRole.UserRole, queue_idx)
            it_num.setFont(mono_bold if is_active else mono)
            it_num.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            it_title = QTableWidgetItem(track.title)
            it_artist = QTableWidgetItem(track.artist)
            it_album = QTableWidgetItem(track.album)

            it_fmt = QTableWidgetItem(track.spec_short_text)
            it_fmt.setFont(mono_bold if (track.is_hires and not is_played) else mono)
            it_fmt.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

            it_dur = QTableWidgetItem(format_duration(track.duration))
            it_dur.setFont(mono)
            it_dur.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

            if is_active:
                accent_c = QColor(p.accent)
                pri_c = QColor(p.text_primary)
                it_num.setForeground(accent_c)
                it_title.setForeground(accent_c)
                it_artist.setForeground(pri_c)
                it_album.setForeground(pri_c)
                it_fmt.setForeground(accent_c if track.is_hires else QColor(p.text_secondary))
                it_dur.setForeground(pri_c)
            elif is_played:
                muted_c = QColor(p.text_muted)
                it_num.setForeground(muted_c)
                it_title.setForeground(muted_c)
                it_artist.setForeground(muted_c)
                it_album.setForeground(muted_c)
                it_fmt.setForeground(muted_c)
                it_dur.setForeground(muted_c)
            else:
                sec_c = QColor(p.text_secondary)
                it_num.setForeground(QColor(p.text_muted))
                it_title.setForeground(QColor(p.text_primary))
                it_artist.setForeground(sec_c)
                it_album.setForeground(sec_c)
                it_fmt.setForeground(QColor(p.accent if track.is_hires else p.text_muted))
                it_dur.setForeground(sec_c)

            self._queue_table.setItem(row, 0, it_num)
            self._queue_table.setItem(row, 1, it_title)
            self._queue_table.setItem(row, 2, it_artist)
            self._queue_table.setItem(row, 3, it_album)
            self._queue_table.setItem(row, 4, it_fmt)
            self._queue_table.setItem(row, 5, it_dur)

        if 0 <= self._active_row < self._queue_table.rowCount():
            active_item = self._queue_table.item(self._active_row, 0)
            if active_item is not None:
                self._queue_table.scrollToItem(active_item, QAbstractItemView.ScrollHint.PositionAtCenter)

    def set_playback_state(
        self,
        state: PlaybackState,
        output_stats: AudioOutputStats | None = None,
    ) -> None:
        self._status_pill.setText(state.value.upper())
        state_prop = "playing" if state == PlaybackState.PLAYING else "idle"
        if self._status_pill.property("state") != state_prop:
            self._status_pill.setProperty("state", state_prop)
            style = self._status_pill.style()
            if style is not None:
                style.unpolish(self._status_pill)
                style.polish(self._status_pill)
        if output_stats is not None:
            parts = [output_stats.backend_name]
            if output_stats.sample_rate:
                parts.append(format_sample_rate(output_stats.sample_rate))
            self._cell_eng.set_value(" • ".join(parts))

    def _on_queue_double_click(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._queue_entries):
            queue_idx = self._queue_entries[row][0]
            self.queue_track_activated.emit(queue_idx)

    def eventFilter(self, obj: QObject | None, event: QEvent | None) -> bool:
        if obj is self._queue_table and event is not None and event.type() == QEvent.Type.KeyPress:
            if isinstance(event, QKeyEvent) and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                row = self._queue_table.currentRow()
                if 0 <= row < len(self._queue_entries):
                    self.queue_track_activated.emit(self._queue_entries[row][0])
                    return True
        return super().eventFilter(obj, event)

    def _show_queue_context_menu(self, pos: QPoint) -> None:
        row = self._queue_table.rowAt(pos.y())
        if not (0 <= row < len(self._queue_entries)):
            return
        queue_idx = self._queue_entries[row][0]
        menu = QMenu(self)
        act_play = menu.addAction("Play Now")
        act_remove = menu.addAction("Remove from Queue")
        viewport = self._queue_table.viewport()
        if viewport is None:
            return
        chosen = menu.exec(viewport.mapToGlobal(pos))
        if chosen == act_play:
            self.queue_track_activated.emit(queue_idx)
        elif chosen == act_remove:
            self.queue_remove_requested.emit(queue_idx)
