"""NowPlayingView — dedicated DAP audiophile stage with technical telemetry matrix."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from cadence.core.models import Track, format_bitrate, format_duration, format_sample_rate
from cadence.ui.theme import CHARCOAL, ThemePalette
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
    """Focused hardware DAP deck showing cover art, metadata, and audio signal specs."""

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
        self.setObjectName("StageCanvas")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(36, 28, 36, 24)
        outer.setSpacing(24)

        top_row = QHBoxLayout()
        top_row.setSpacing(32)

        self._art = AlbumArtFrame(art_cache_dir, size=292, palette=palette)
        top_row.addWidget(self._art, 0, Qt.AlignmentFlag.AlignTop)

        meta_col = QVBoxLayout()
        meta_col.setSpacing(8)
        meta_col.setAlignment(Qt.AlignmentFlag.AlignTop)

        legend = QLabel("NOW PLAYING  //  SIGNAL MONITOR")
        legend.setObjectName("SectionLegend")
        meta_col.addWidget(legend)

        self._title = QLabel("NO TRACK LOADED")
        self._title.setStyleSheet("font-size: 28px; font-weight: 700;")
        self._title.setWordWrap(True)
        meta_col.addWidget(self._title)

        self._artist = QLabel("Select a track from Library, Albums, or Playlists")
        self._artist.setStyleSheet("font-size: 16px; font-weight: 500;")
        self._artist.setObjectName("SecondaryText")
        meta_col.addWidget(self._artist)

        self._album = QLabel("")
        self._album.setObjectName("MutedText")
        meta_col.addWidget(self._album)

        meta_col.addSpacing(8)
        self._spec_badge = SpecBadge(palette)
        badge_row = QHBoxLayout()
        badge_row.addWidget(self._spec_badge)
        badge_row.addStretch(1)
        meta_col.addLayout(badge_row)

        meta_col.addSpacing(14)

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

        # Up Next strip
        up_plate = QFrame()
        up_plate.setObjectName("RecessedPlate")
        up_layout = QHBoxLayout(up_plate)
        up_layout.setContentsMargins(14, 10, 14, 10)
        up_layout.setSpacing(14)
        lbl = QLabel("NEXT IN QUEUE")
        lbl.setObjectName("SectionLegend")
        self._next_label = QLabel("—")
        self._next_label.setObjectName("MonoReadoutBright")
        self._next_dur = QLabel("")
        self._next_dur.setObjectName("MonoReadout")
        up_layout.addWidget(lbl)
        up_layout.addWidget(self._next_label, 1)
        up_layout.addWidget(self._next_dur)
        outer.addWidget(up_plate)

        outer.addStretch(1)

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._art.set_palette(palette)
        self._spec_badge.set_palette(palette)

    def set_track(self, track: Track | None, next_track: Track | None = None) -> None:
        self._art.set_artwork(track.artwork_hash if track else None)
        self._spec_badge.set_track(track)
        if track is None:
            self._title.setText("NO TRACK LOADED")
            self._artist.setText("Select a track from Library, Albums, or Playlists")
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

        if next_track is not None:
            self._next_label.setText(f"{next_track.artist} — {next_track.title}")
            self._next_dur.setText(f"{next_track.spec_short_text}  •  {format_duration(next_track.duration)}")
        else:
            self._next_label.setText("End of queue")
            self._next_dur.setText("")
