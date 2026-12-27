"""SpecBadge — recessed codec/sample-rate telemetry plate with Hi-Res status LED."""

from __future__ import annotations

from PyQt6.QtCore import QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PyQt6.QtWidgets import QWidget

from cadence.core.models import Track
from cadence.ui.theme import CHARCOAL, ThemePalette, mono_font_family


class SpecBadge(QWidget):
    """Displays crisp codec telemetry (e.g., ``FLAC • 24-BIT / 96 kHz``) and Hi-Res LED."""

    def __init__(self, palette: ThemePalette = CHARCOAL, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self._text = "NO SIGNAL"
        self._is_hires = False
        self.setFixedHeight(26)
        self.setMinimumWidth(148)

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def set_track(self, track: Track | None) -> None:
        if track is None:
            self._text = "NO SIGNAL"
            self._is_hires = False
        else:
            self._text = track.spec_badge_text
            self._is_hires = track.is_hires
        self.updateGeometry()
        self.update()

    def sizeHint(self) -> QSize:
        font = QFont(mono_font_family(), 9)
        font.setWeight(QFont.Weight.DemiBold)
        fm = QFontMetrics(font)
        width = max(148, fm.horizontalAdvance(self._text) + 34)
        return QSize(width, 26)

    def paintEvent(self, _event: object) -> None:
        painter = QPainter(self)
        p = self._palette
        w = float(self.width())
        h = float(self.height())

        bg = QColor(p.accent_tint if self._is_hires else p.bg_recessed)
        border = QColor(p.accent if self._is_hires else p.border)
        painter.fillRect(QRectF(0, 0, w, h), bg)
        painter.setPen(QPen(border, 1))
        painter.drawRect(QRectF(0.5, 0.5, w - 1, h - 1))

        # Physical rectangular LED pip
        led_color = QColor(p.accent if self._is_hires else p.led_off)
        painter.fillRect(QRectF(9, (h - 6) / 2, 6, 6), led_color)

        font = QFont(mono_font_family(), 9)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(QColor(p.accent if self._is_hires else p.text_secondary))
        painter.drawText(
            QRectF(21, 0, w - 28, h),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            self._text,
        )
        painter.end()
