"""TransportButton — tactile machined keycap with optional physical bottom LED bar."""

from __future__ import annotations

from PyQt6.QtCore import QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QMouseEvent, QPainter, QPen
from PyQt6.QtWidgets import QPushButton, QWidget

from cadence.ui.icons import render_icon_pixmap
from cadence.ui.theme import CHARCOAL, ThemePalette


class TransportButton(QPushButton):
    """Square hardware transport control button with recessed active LED indicator."""

    def __init__(
        self,
        icon_name: str,
        size: int = 32,
        primary: bool = False,
        led: bool = False,
        palette: ThemePalette = CHARCOAL,
        tooltip: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
        self._primary = primary
        self._show_led = led
        self._led_active = False
        self._palette = palette
        self._hovered = False
        self._pressed = False
        self._icon_px = 16 if primary else 14

        self.setFixedSize(QSize(size + (6 if primary else 0), size))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        if tooltip:
            self.setToolTip(tooltip)
        self.setFlat(True)

    def set_icon_name(self, name: str) -> None:
        self._icon_name = name
        self.update()

    def set_led_active(self, active: bool) -> None:
        self._led_active = bool(active)
        self.update()

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def enterEvent(self, event: object) -> None:
        self._hovered = True
        self.update()

    def leaveEvent(self, event: object) -> None:
        self._hovered = False
        self.update()

    def mousePressEvent(self, e: QMouseEvent | None) -> None:
        self._pressed = True
        self.update()
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e: QMouseEvent | None) -> None:
        self._pressed = False
        self.update()
        super().mouseReleaseEvent(e)

    def paintEvent(self, _event: object) -> None:
        painter = QPainter(self)
        p = self._palette
        w = float(self.width())
        h = float(self.height())

        if p.is_modern:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            radius = h / 2.0 if self._primary else 8.0
            rect = QRectF(0.5, 0.5, w - 1.0, h - 1.0)
            if self._primary:
                bg_c = QColor(p.accent_pressed if self._pressed else (p.accent_hover if self._hovered else p.accent))
                border_c = QColor(bg_c)
                fg = p.accent_text
            else:
                if self._pressed:
                    bg_c = QColor(p.bg_active)
                    bg_c.setAlpha(185)
                elif self._hovered:
                    bg_c = QColor(p.bg_hover)
                    bg_c.setAlpha(165)
                elif self._show_led and self._led_active:
                    bg_c = QColor(p.accent)
                    bg_c.setAlpha(48)
                else:
                    bg_c = QColor(p.bg_surface)
                    bg_c.setAlpha(120)
                if self._show_led and self._led_active:
                    border_c = QColor(p.accent)
                    border_c.setAlpha(150)
                    fg = p.accent
                else:
                    border_c = QColor(255, 255, 255, 42 if self._hovered else 24)
                    fg = p.text_primary

            painter.setBrush(bg_c)
            painter.setPen(QPen(border_c, 1.0))
            painter.drawRoundedRect(rect, radius, radius)

            if self._show_led and self._led_active and not self._primary:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(p.accent))
                painter.drawEllipse(QRectF(w / 2.0 - 2.0, h - 5.2, 4.0, 4.0))

            pm = render_icon_pixmap(self._icon_name, fg, self._icon_px)
            ix = int((w - self._icon_px) / 2)
            iy = int((h - self._icon_px) / 2) - (1 if self._show_led and not self._primary else 0)
            painter.drawPixmap(ix, iy, pm)
            painter.end()
            return

        if self._primary:
            bg = p.accent_pressed if self._pressed else (p.accent_hover if self._hovered else p.accent)
            border = bg
            fg = p.accent_text
        else:
            if self._pressed:
                bg = p.bg_active
            elif self._hovered:
                bg = p.bg_hover
            else:
                bg = p.bg_surface
            border = p.accent if (self._show_led and self._led_active) else (
                p.border_strong if self._hovered else p.border
            )
            fg = p.accent if (self._show_led and self._led_active) else p.text_primary

        painter.fillRect(QRectF(0, 0, w, h), QColor(bg))
        painter.setPen(QPen(QColor(border), 1))
        painter.drawRect(QRectF(0.5, 0.5, w - 1, h - 1))

        # Subtle hardware status LED bar along bottom edge
        if self._show_led and self._led_active and not self._primary:
            led_w = 12.0
            painter.fillRect(
                QRectF((w - led_w) / 2.0, h - 3.5, led_w, 2.0),
                QColor(p.accent),
            )

        pm = render_icon_pixmap(self._icon_name, fg, self._icon_px)
        ix = int((w - self._icon_px) / 2)
        iy = int((h - self._icon_px) / 2) - (1 if self._show_led and not self._primary else 0)
        painter.drawPixmap(ix, iy, pm)
        painter.end()
