"""HardwareVolumeFader — tactile horizontal volume rail with mute LED and numeric readout."""

from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPen, QWheelEvent
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from cadence.ui.icons import render_icon
from cadence.ui.theme import CHARCOAL, ThemePalette, mono_font_family
from cadence.ui.artwork_colors import hex_to_rgba_css


class _FaderRail(QWidget):
    value_changed = pyqtSignal(int)
    value_committed = pyqtSignal(int)

    def __init__(self, palette: ThemePalette = CHARCOAL, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self._value = 80
        self._muted = False
        self._dragging = False
        self.setFixedSize(92, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def set_state(self, value: int, muted: bool) -> None:
        self._value = max(0, min(100, int(value)))
        self._muted = bool(muted)
        self.update()

    def _val_from_x(self, x: float) -> int:
        pad = 4.0
        usable = max(1.0, self.width() - pad * 2)
        ratio = max(0.0, min(1.0, (x - pad) / usable))
        return int(round(ratio * 100))

    def mousePressEvent(self, event: QMouseEvent | None) -> None:
        if event and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            val = self._val_from_x(event.position().x())
            self._value = val
            self.value_changed.emit(val)
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent | None) -> None:
        if event and self._dragging:
            val = self._val_from_x(event.position().x())
            self._value = val
            self.value_changed.emit(val)
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent | None) -> None:
        if event and event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            self.value_committed.emit(self._value)
            self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event: QWheelEvent | None) -> None:
        if not event:
            return
        step = 3 if event.angleDelta().y() > 0 else -3
        val = max(0, min(100, self._value + step))
        self._value = val
        self.value_changed.emit(val)
        self.value_committed.emit(val)
        self.update()

    def paintEvent(self, _event: object) -> None:
        painter = QPainter(self)
        p = self._palette
        pad = 4.0
        w = float(self.width())
        track_w = w - pad * 2

        if p.is_modern:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            track_h = 4.5
            track_y = (float(self.height()) - track_h) / 2.0
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 38))
            painter.drawRoundedRect(QRectF(pad, track_y, track_w, track_h), 2.25, 2.25)

            ratio = 0.0 if self._muted else self._value / 100.0
            if ratio > 0:
                painter.setBrush(QColor(p.accent))
                painter.drawRoundedRect(
                    QRectF(pad, track_y, max(track_h, track_w * ratio), track_h),
                    2.25,
                    2.25,
                )

            kx = pad + track_w * (self._value / 100.0)
            ky = track_y + track_h / 2.0
            painter.setBrush(QColor(p.text_primary if not self._muted else p.text_muted))
            painter.setPen(QPen(QColor(p.bg_recessed), 1.2))
            painter.drawEllipse(QRectF(kx - 4.5, ky - 4.5, 9.0, 9.0))
            painter.end()
            return

        track_y = 8.0
        track_h = 5.0

        painter.fillRect(QRectF(pad, track_y, track_w, track_h), QColor(p.bg_recessed))
        painter.setPen(QPen(QColor(p.border_strong), 1))
        painter.drawRect(QRectF(pad, track_y, track_w - 1, track_h - 1))

        ratio = 0.0 if self._muted else self._value / 100.0
        if ratio > 0:
            fill_color = QColor(p.accent)
            painter.fillRect(
                QRectF(pad + 1, track_y + 1, max(1.0, (track_w - 2) * ratio), track_h - 2),
                fill_color,
            )

        # Machined rectangular fader thumb
        tx = pad + (track_w - 6.0) * (self._value / 100.0)
        thumb = QRectF(tx, 4.0, 6.0, 13.0)
        painter.fillRect(thumb, QColor(p.bg_elevated))
        painter.setPen(QPen(QColor(p.text_primary if not self._muted else p.text_muted), 1))
        painter.drawRect(thumb)
        painter.end()


class HardwareVolumeFader(QWidget):
    """Combined mute button, recessed fader rail, and monospace level readout."""

    volume_changed = pyqtSignal(int)
    volume_committed = pyqtSignal(int)
    mute_toggled = pyqtSignal()

    def __init__(self, palette: ThemePalette = CHARCOAL, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self._volume = 80
        self._muted = False

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self._mute_btn = QPushButton(self)
        self._mute_btn.setFixedSize(26, 26)
        self._mute_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._mute_btn.setToolTip("Mute / Unmute (M)")
        self._mute_btn.clicked.connect(self.mute_toggled)

        self._rail = _FaderRail(palette, self)
        self._rail.value_changed.connect(self.volume_changed)
        self._rail.value_committed.connect(self.volume_committed)

        self._readout = QLabel("80%", self)
        self._readout.setFixedWidth(34)
        self._readout.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        mono = QFont(mono_font_family(), 10)
        self._readout.setFont(mono)

        layout.addWidget(self._mute_btn)
        layout.addWidget(self._rail)
        layout.addWidget(self._readout)
        self.set_state(self._volume, self._muted)

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._rail.set_palette(palette)
        self._refresh_visuals()

    def set_state(self, volume: int, muted: bool) -> None:
        self._volume = max(0, min(100, int(volume)))
        self._muted = bool(muted)
        self._rail.set_state(self._volume, self._muted)
        self._refresh_visuals()

    def _refresh_visuals(self) -> None:
        p = self._palette
        icon_name = "mute" if self._muted or self._volume == 0 else "volume"
        icon_color = p.accent if self._muted else p.text_secondary
        self._mute_btn.setIcon(render_icon(icon_name, icon_color, 14))
        if p.is_modern:
            bg_css = hex_to_rgba_css(p.accent, 0.22) if self._muted else hex_to_rgba_css(p.bg_surface, 0.55)
            border_css = hex_to_rgba_css(p.accent, 0.60) if self._muted else "rgba(255, 255, 255, 0.14)"
            hover_css = hex_to_rgba_css(p.bg_hover, 0.72)
            self._mute_btn.setStyleSheet(
                f"QPushButton {{ background-color: {bg_css}; border: 1px solid {border_css}; "
                f"border-radius: 7px; padding: 0; }}"
                f"QPushButton:hover {{ background-color: {hover_css}; }}"
            )
        else:
            self._mute_btn.setStyleSheet(
                f"QPushButton {{ background-color: {p.bg_surface}; border: 1px solid "
                f"{p.accent if self._muted else p.border_strong}; border-radius: 2px; padding: 0; }}"
                f"QPushButton:hover {{ background-color: {p.bg_hover}; }}"
            )
        self._readout.setText("MUTE" if self._muted else f"{self._volume:d}%")
        self._readout.setStyleSheet(
            f"color: {p.accent if self._muted else p.text_secondary}; font-family: '{mono_font_family()}'; font-size: 10px;"
        )
