"""PrecisionSeekBar — recessed hardware scrubber with tick ruler and needle playhead."""

from __future__ import annotations

from PyQt6.QtCore import QPoint, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QMouseEvent, QPainter, QPen
from PyQt6.QtWidgets import QToolTip, QWidget

from cadence.core.models import format_duration
from cadence.ui.theme import CHARCOAL, ThemePalette


class PrecisionSeekBar(QWidget):
    """Tactile recessed progress rail with hairline scale ticks and vertical needle."""

    seek_requested = pyqtSignal(float)  # seconds
    preview_changed = pyqtSignal(float)  # seconds while dragging
    preview_ended = pyqtSignal()

    def __init__(self, palette: ThemePalette = CHARCOAL, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self._position = 0.0
        self._duration = 0.0
        self._dragging = False
        self._hover_ratio: float | None = None
        self.setFixedHeight(22)
        self.setMinimumWidth(120)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def set_progress(self, position_sec: float, duration_sec: float) -> None:
        self._duration = max(0.0, duration_sec)
        if not self._dragging:
            self._position = max(0.0, min(position_sec, self._duration if self._duration > 0 else position_sec))
        self.update()

    def _ratio_from_x(self, x: float) -> float:
        pad = 4.0
        usable = max(1.0, self.width() - pad * 2)
        return max(0.0, min(1.0, (x - pad) / usable))

    def _emit_or_preview(self, x: float) -> None:
        ratio = self._ratio_from_x(x)
        if self._duration > 0:
            self._position = ratio * self._duration
            self.preview_changed.emit(self._position)
        self.update()

    def mousePressEvent(self, event: QMouseEvent | None) -> None:
        if event and event.button() == Qt.MouseButton.LeftButton and self._duration > 0:
            self._dragging = True
            self._emit_or_preview(event.position().x())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent | None) -> None:
        if not event:
            return
        x = event.position().x()
        ratio = self._ratio_from_x(x)
        self._hover_ratio = ratio
        if self._dragging and self._duration > 0:
            self._emit_or_preview(x)
        if self._duration > 0:
            preview_sec = ratio * self._duration
            QToolTip.showText(
                self.mapToGlobal(QPoint(int(x), -10)),
                format_duration(preview_sec),
                self,
            )
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent | None) -> None:
        if event and event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            if self._duration > 0:
                target = self._ratio_from_x(event.position().x()) * self._duration
                self._position = target
                self.seek_requested.emit(target)
            self.preview_ended.emit()
            self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event: object) -> None:
        self._hover_ratio = None
        self.update()

    def paintEvent(self, _event: object) -> None:
        painter = QPainter(self)
        p = self._palette

        pad = 4.0
        w = float(self.width())
        track_w = max(1.0, w - pad * 2)

        if p.is_modern:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            track_h = 5.0
            track_y = (float(self.height()) - track_h) / 2.0
            trough = QRectF(pad, track_y, track_w, track_h)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 36))
            painter.drawRoundedRect(trough, 2.5, 2.5)

            if self._hover_ratio is not None and self._duration > 0 and not self._dragging:
                hx = pad + track_w * self._hover_ratio
                painter.setBrush(QColor(255, 255, 255, 26))
                painter.drawRoundedRect(QRectF(pad, track_y, max(1.0, hx - pad), track_h), 2.5, 2.5)

            ratio = 0.0
            if self._duration > 0:
                ratio = max(0.0, min(1.0, self._position / self._duration))
            if ratio > 0:
                fill_w = max(track_h, track_w * ratio)
                painter.setBrush(QColor(p.accent))
                painter.drawRoundedRect(QRectF(pad, track_y, fill_w, track_h), 2.5, 2.5)
                if self._dragging or self._hover_ratio is not None:
                    kx = pad + track_w * ratio
                    ky = track_y + track_h / 2.0
                    glow = QColor(p.accent)
                    glow.setAlpha(75)
                    painter.setBrush(glow)
                    painter.drawEllipse(QRectF(kx - 7.5, ky - 7.5, 15.0, 15.0))
                    painter.setBrush(QColor(p.text_primary if self._dragging else p.accent_hover))
                    painter.setPen(QPen(QColor(p.bg_recessed), 1.5))
                    painter.drawEllipse(QRectF(kx - 5.0, ky - 5.0, 10.0, 10.0))
            painter.end()
            return

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        track_y = 6.0
        track_h = 6.0

        # Recessed rail trough
        trough = QRectF(pad, track_y, track_w, track_h)
        painter.fillRect(trough, QColor(p.bg_recessed))
        painter.setPen(QPen(QColor(p.border_strong), 1))
        painter.drawRect(QRectF(pad, track_y, track_w - 1, track_h - 1))

        # Hairline calibration tick marks underneath rail
        tick_y0 = track_y + track_h + 2.0
        num_ticks = 24
        for i in range(num_ticks + 1):
            tx = pad + (track_w - 1) * (i / num_ticks)
            major = (i % 6) == 0
            tick_len = 5.0 if major else 2.5
            painter.setPen(QPen(QColor(p.border_strong if major else p.border), 1))
            painter.drawLine(int(tx), int(tick_y0), int(tx), int(tick_y0 + tick_len))

        # Hover preview hairline
        if self._hover_ratio is not None and self._duration > 0 and not self._dragging:
            hx = pad + track_w * self._hover_ratio
            painter.setPen(QPen(QColor(p.text_muted), 1))
            painter.drawLine(int(hx), int(track_y - 2), int(hx), int(track_y + track_h + 2))

        # Active fill + vertical playhead needle
        ratio = 0.0
        if self._duration > 0:
            ratio = max(0.0, min(1.0, self._position / self._duration))
        if ratio > 0:
            fill_w = max(1.0, (track_w - 2) * ratio)
            painter.fillRect(
                QRectF(pad + 1, track_y + 1, fill_w, track_h - 2),
                QColor(p.accent),
            )
            nx = pad + (track_w - 2) * ratio
            painter.fillRect(
                QRectF(nx - 1.0, track_y - 3.0, 2.5, track_h + 6.0),
                QColor(p.accent_hover if self._dragging else p.text_primary),
            )

        painter.end()
