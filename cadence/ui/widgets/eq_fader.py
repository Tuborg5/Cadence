"""EqBandFader — tactile vertical hardware fader slot for one EQ frequency band."""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPen, QWheelEvent
from PyQt6.QtWidgets import QSizePolicy, QWidget

from cadence.audio.equalizer import EQ_MAX_DB, EQ_MIN_DB
from cadence.ui.theme import CHARCOAL, ThemePalette, mono_font_family


class EqBandFader(QWidget):
    """Vertical recessed fader with center 0 dB detent, readout, and frequency label."""

    gain_changed = pyqtSignal(int, float)
    gain_committed = pyqtSignal(int, float)

    def __init__(
        self,
        band_index: int,
        label: str,
        palette: ThemePalette = CHARCOAL,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._band_index = band_index
        self._label = label
        self._palette = palette
        self._value = 0.0
        self._enabled_visual = True
        self._dragging = False
        self._hovered = False
        self._mono_font = QFont(mono_font_family(), 9)
        self._mono_bold_font = QFont(mono_font_family(), 9)
        self._mono_bold_font.setWeight(QFont.Weight.DemiBold)

        self.setMinimumSize(46, 178)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(196)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self.setToolTip(f"{label} Hz — Drag to adjust, scroll ±0.5 dB, double-click to zero")

    @property
    def band_index(self) -> int:
        return self._band_index

    @property
    def value(self) -> float:
        return self._value

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def set_value(self, gain_db: float) -> None:
        clamped = max(EQ_MIN_DB, min(EQ_MAX_DB, round(float(gain_db), 1)))
        self._value = 0.0 if clamped == 0.0 else clamped
        self.update()

    def set_enabled_visual(self, enabled: bool) -> None:
        self._enabled_visual = bool(enabled)
        self.update()

    def _slot_rect(self) -> QRectF:
        cx = float(self.width()) / 2.0
        top = 26.0
        bottom = float(self.height()) - 28.0
        return QRectF(cx - 3.0, top, 6.0, max(60.0, bottom - top))

    def _db_to_y(self, db: float, slot: QRectF) -> float:
        norm = (EQ_MAX_DB - db) / (EQ_MAX_DB - EQ_MIN_DB)
        return slot.top() + norm * slot.height()

    def _y_to_db(self, y: float, slot: QRectF) -> float:
        norm = max(0.0, min(1.0, (y - slot.top()) / max(1.0, slot.height())))
        raw = EQ_MAX_DB - norm * (EQ_MAX_DB - EQ_MIN_DB)
        stepped = round(raw * 2.0) / 2.0
        clamped = max(EQ_MIN_DB, min(EQ_MAX_DB, stepped))
        return 0.0 if clamped == 0.0 else clamped

    def mousePressEvent(self, event: QMouseEvent | None) -> None:
        if event and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            val = self._y_to_db(event.position().y(), self._slot_rect())
            self._value = val
            self.gain_changed.emit(self._band_index, val)
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent | None) -> None:
        if not event:
            return
        if self._dragging:
            val = self._y_to_db(event.position().y(), self._slot_rect())
            if val != self._value:
                self._value = val
                self.gain_changed.emit(self._band_index, val)
                self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent | None) -> None:
        if event and event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            val = self._y_to_db(event.position().y(), self._slot_rect())
            self._value = val
            self.gain_committed.emit(self._band_index, val)
            self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent | None) -> None:
        if event and event.button() == Qt.MouseButton.LeftButton:
            self._value = 0.0
            self.gain_committed.emit(self._band_index, 0.0)
            self.update()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event: QWheelEvent | None) -> None:
        if not event:
            return
        step = 0.5 if event.angleDelta().y() > 0 else -0.5
        val = max(EQ_MIN_DB, min(EQ_MAX_DB, round((self._value + step) * 2.0) / 2.0))
        self._value = 0.0 if val == 0.0 else val
        self.gain_committed.emit(self._band_index, self._value)
        self.update()
        event.accept()

    def enterEvent(self, _event: object) -> None:
        self._hovered = True
        self.update()

    def leaveEvent(self, _event: object) -> None:
        self._hovered = False
        self.update()

    def paintEvent(self, _event: object) -> None:
        painter = QPainter(self)
        p = self._palette
        w = float(self.width())
        h = float(self.height())
        slot = self._slot_rect()
        cx = slot.center().x()
        active_color = QColor(p.accent if self._enabled_visual else p.text_muted)

        mono = self._mono_font
        mono_bold = self._mono_bold_font

        if p.is_modern:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # Top numeric dB readout
        readout = f"{self._value:+.1f}" if abs(self._value) >= 0.05 else "0.0"
        painter.setFont(mono_bold if (self._dragging or self._hovered) else mono)
        if not self._enabled_visual:
            painter.setPen(QColor(p.text_muted))
        elif abs(self._value) >= 0.05:
            painter.setPen(QColor(p.accent))
        else:
            painter.setPen(QColor(p.text_secondary))
        painter.drawText(QRectF(0.0, 2.0, w, 18.0), Qt.AlignmentFlag.AlignCenter, readout)

        # Scale ticks flanking slot
        for db in (12, 6, 0, -6, -12):
            ty = self._db_to_y(float(db), slot)
            tick_len = 8.0 if db == 0 else 4.0
            if p.is_modern:
                tick_c = QColor(255, 255, 255, 55 if db == 0 else 24)
            else:
                tick_c = QColor(p.border_strong if db == 0 else p.border)
            painter.setPen(QPen(tick_c, 1))
            painter.drawLine(QPointF(slot.left() - 3.0 - tick_len, ty), QPointF(slot.left() - 3.0, ty))
            painter.drawLine(QPointF(slot.right() + 3.0, ty), QPointF(slot.right() + 3.0 + tick_len, ty))

        # Recessed vertical slot
        if p.is_modern:
            painter.setBrush(QColor(255, 255, 255, 26))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(slot, 3.0, 3.0)
        else:
            painter.fillRect(slot, QColor(p.bg_recessed))
            painter.setPen(QPen(QColor(p.border_strong), 1))
            painter.drawRect(slot)

        # Active fill growing up or down from 0 dB center detent
        zero_y = self._db_to_y(0.0, slot)
        thumb_y = self._db_to_y(self._value, slot)
        if abs(thumb_y - zero_y) >= 1.0:
            bar_top = min(zero_y, thumb_y)
            bar_h = abs(thumb_y - zero_y)
            if p.is_modern:
                painter.setBrush(active_color)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRoundedRect(QRectF(slot.left(), bar_top, slot.width(), bar_h), 3.0, 3.0)
            else:
                painter.fillRect(QRectF(slot.left() + 1.0, bar_top, slot.width() - 2.0, bar_h), active_color)

        # Machined horizontal fader cap
        cap_w = 24.0
        cap_h = 10.0
        cap_rect = QRectF(cx - cap_w / 2.0, thumb_y - cap_h / 2.0, cap_w, cap_h)
        if p.is_modern:
            cap_bg = QColor(p.bg_elevated)
            cap_bg.setAlpha(235)
            border_c = QColor(
                p.accent if (self._dragging or self._hovered) and self._enabled_visual else p.text_primary
            )
            if not self._enabled_visual:
                border_c = QColor(p.border_strong)
            painter.setBrush(cap_bg)
            painter.setPen(QPen(border_c, 1.2))
            painter.drawRoundedRect(cap_rect, 4.0, 4.0)
        else:
            painter.fillRect(cap_rect, QColor(p.bg_elevated))
            border_c = QColor(
                p.accent if (self._dragging or self._hovered) and self._enabled_visual else p.text_primary
            )
            if not self._enabled_visual:
                border_c = QColor(p.border_strong)
            painter.setPen(QPen(border_c, 1.2))
            painter.drawRect(cap_rect)

        # Center hairline on cap
        painter.setPen(QPen(active_color if abs(self._value) >= 0.05 else QColor(p.text_muted), 1.2))
        painter.drawLine(QPointF(cap_rect.left() + 4.0, thumb_y), QPointF(cap_rect.right() - 4.0, thumb_y))

        # Bottom frequency label
        painter.setFont(mono_bold if (self._dragging or self._hovered) else mono)
        painter.setPen(QColor(p.text_primary if (self._dragging or self._hovered) else p.text_secondary))
        painter.drawText(QRectF(0.0, h - 22.0, w, 18.0), Qt.AlignmentFlag.AlignCenter, self._label)
        painter.end()
