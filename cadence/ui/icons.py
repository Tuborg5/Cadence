"""Crisp geometric QPainter icon factory for retro-DAP hardware controls."""

from __future__ import annotations

import functools
import sys
from pathlib import Path

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap, QPolygonF


def app_asset_path(filename: str) -> Path:
    """Resolve a bundled asset path for both source runs and PyInstaller builds."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(str(meipass)) / "cadence" / "assets" / filename
    return Path(__file__).resolve().parent.parent / "assets" / filename


def load_app_icon() -> QIcon:
    """Load the CADENCE (DAP-01) application icon for window, taskbar, and dock."""
    icon = QIcon()
    for name in ("cadence_256.png", "cadence.png"):
        path = app_asset_path(name)
        if path.exists():
            icon.addFile(str(path))
    if not icon.isNull():
        return icon
    return render_icon("now_playing", "#E86A17", size=64)


@functools.lru_cache(maxsize=256)
def render_icon_pixmap(name: str, color: str, size: int = 16, dpr: float = 2.0) -> QPixmap:
    """Draw (and cache) a minimal industrial vector icon at HiDPI resolution."""
    px_size = max(12, int(round(size * dpr)))
    pm = QPixmap(px_size, px_size)
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    c = QColor(color)
    pen = QPen(c, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.SquareCap, Qt.PenJoinStyle.MiterJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    s = float(size)
    m = s * 0.2

    if name == "play":
        painter.setBrush(c)
        painter.setPen(Qt.PenStyle.NoPen)
        poly = QPolygonF([QPointF(s * 0.28, s * 0.18), QPointF(s * 0.80, s * 0.50), QPointF(s * 0.28, s * 0.82)])
        painter.drawPolygon(poly)

    elif name == "pause":
        painter.setBrush(c)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRect(QRectF(s * 0.26, s * 0.20, s * 0.17, s * 0.60))
        painter.drawRect(QRectF(s * 0.57, s * 0.20, s * 0.17, s * 0.60))

    elif name == "stop":
        painter.setBrush(c)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRect(QRectF(s * 0.25, s * 0.25, s * 0.50, s * 0.50))

    elif name == "next":
        painter.setBrush(c)
        painter.setPen(Qt.PenStyle.NoPen)
        poly = QPolygonF([QPointF(s * 0.20, s * 0.22), QPointF(s * 0.66, s * 0.50), QPointF(s * 0.20, s * 0.78)])
        painter.drawPolygon(poly)
        painter.drawRect(QRectF(s * 0.70, s * 0.22, s * 0.12, s * 0.56))

    elif name == "prev":
        painter.setBrush(c)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRect(QRectF(s * 0.18, s * 0.22, s * 0.12, s * 0.56))
        poly = QPolygonF([QPointF(s * 0.80, s * 0.22), QPointF(s * 0.34, s * 0.50), QPointF(s * 0.80, s * 0.78)])
        painter.drawPolygon(poly)

    elif name == "shuffle":
        painter.drawLine(QPointF(m, s * 0.32), QPointF(s * 0.42, s * 0.32))
        painter.drawLine(QPointF(s * 0.42, s * 0.32), QPointF(s * 0.62, s * 0.68))
        painter.drawLine(QPointF(s * 0.62, s * 0.68), QPointF(s * 0.82, s * 0.68))
        painter.drawLine(QPointF(m, s * 0.68), QPointF(s * 0.42, s * 0.68))
        painter.drawLine(QPointF(s * 0.42, s * 0.68), QPointF(s * 0.62, s * 0.32))
        painter.drawLine(QPointF(s * 0.62, s * 0.32), QPointF(s * 0.82, s * 0.32))
        # Arrowheads
        painter.drawLine(QPointF(s * 0.74, s * 0.24), QPointF(s * 0.83, s * 0.32))
        painter.drawLine(QPointF(s * 0.74, s * 0.40), QPointF(s * 0.83, s * 0.32))
        painter.drawLine(QPointF(s * 0.74, s * 0.60), QPointF(s * 0.83, s * 0.68))
        painter.drawLine(QPointF(s * 0.74, s * 0.76), QPointF(s * 0.83, s * 0.68))

    elif name in ("repeat", "repeat_one"):
        painter.drawLine(QPointF(s * 0.20, s * 0.32), QPointF(s * 0.78, s * 0.32))
        painter.drawLine(QPointF(s * 0.78, s * 0.32), QPointF(s * 0.78, s * 0.50))
        painter.drawLine(QPointF(s * 0.70, s * 0.22), QPointF(s * 0.80, s * 0.32))
        painter.drawLine(QPointF(s * 0.70, s * 0.42), QPointF(s * 0.80, s * 0.32))

        painter.drawLine(QPointF(s * 0.80, s * 0.68), QPointF(s * 0.22, s * 0.68))
        painter.drawLine(QPointF(s * 0.22, s * 0.68), QPointF(s * 0.22, s * 0.50))
        painter.drawLine(QPointF(s * 0.30, s * 0.58), QPointF(s * 0.20, s * 0.68))
        painter.drawLine(QPointF(s * 0.30, s * 0.78), QPointF(s * 0.20, s * 0.68))
        if name == "repeat_one":
            font = QFont("monospace")
            font.setPixelSize(int(s * 0.42))
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(QRectF(0, 0, s, s), Qt.AlignmentFlag.AlignCenter, "1")

    elif name == "volume":
        painter.setBrush(c)
        painter.setPen(Qt.PenStyle.NoPen)
        poly = QPolygonF(
            [
                QPointF(s * 0.16, s * 0.38),
                QPointF(s * 0.34, s * 0.38),
                QPointF(s * 0.54, s * 0.20),
                QPointF(s * 0.54, s * 0.80),
                QPointF(s * 0.34, s * 0.62),
                QPointF(s * 0.16, s * 0.62),
            ]
        )
        painter.drawPolygon(poly)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(QRectF(s * 0.46, s * 0.32, s * 0.24, s * 0.36), -60 * 16, 120 * 16)
        painter.drawArc(QRectF(s * 0.44, s * 0.20, s * 0.40, s * 0.60), -60 * 16, 120 * 16)

    elif name == "mute":
        painter.setBrush(c)
        painter.setPen(Qt.PenStyle.NoPen)
        poly = QPolygonF(
            [
                QPointF(s * 0.16, s * 0.38),
                QPointF(s * 0.34, s * 0.38),
                QPointF(s * 0.54, s * 0.20),
                QPointF(s * 0.54, s * 0.80),
                QPointF(s * 0.34, s * 0.62),
                QPointF(s * 0.16, s * 0.62),
            ]
        )
        painter.drawPolygon(poly)
        painter.setPen(pen)
        painter.drawLine(QPointF(s * 0.66, s * 0.36), QPointF(s * 0.86, s * 0.64))
        painter.drawLine(QPointF(s * 0.86, s * 0.36), QPointF(s * 0.66, s * 0.64))

    elif name == "queue":
        painter.drawLine(QPointF(m, s * 0.28), QPointF(s - m, s * 0.28))
        painter.drawLine(QPointF(m, s * 0.50), QPointF(s - m, s * 0.50))
        painter.drawLine(QPointF(m, s * 0.72), QPointF(s * 0.62, s * 0.72))

    elif name == "library":
        painter.drawRect(QRectF(m, s * 0.22, s - 2 * m, s * 0.56))
        painter.drawLine(QPointF(s * 0.38, s * 0.22), QPointF(s * 0.38, s * 0.78))
        painter.drawLine(QPointF(s * 0.56, s * 0.22), QPointF(s * 0.56, s * 0.78))

    elif name == "albums":
        g = s * 0.12
        box = (s - 2 * m - g) / 2.0
        painter.drawRect(QRectF(m, m, box, box))
        painter.drawRect(QRectF(m + box + g, m, box, box))
        painter.drawRect(QRectF(m, m + box + g, box, box))
        painter.drawRect(QRectF(m + box + g, m + box + g, box, box))

    elif name == "artists":
        painter.drawEllipse(QRectF(s * 0.33, s * 0.18, s * 0.34, s * 0.34))
        painter.drawArc(QRectF(s * 0.18, s * 0.56, s * 0.64, s * 0.44), 0, 180 * 16)

    elif name == "now_playing":
        painter.drawEllipse(QRectF(s * 0.18, s * 0.18, s * 0.64, s * 0.64))
        painter.drawEllipse(QRectF(s * 0.42, s * 0.42, s * 0.16, s * 0.16))

    elif name == "equalizer":
        # 4 stepped vertical frequency-band columns with crisp bar tops
        painter.setBrush(c)
        painter.setPen(Qt.PenStyle.NoPen)
        bars = (
            (0.16, 0.42, 0.40),
            (0.35, 0.22, 0.60),
            (0.54, 0.54, 0.28),
            (0.73, 0.30, 0.52),
        )
        for bx, by, bh in bars:
            painter.drawRect(QRectF(s * bx, s * by, s * 0.11, s * bh))

    elif name == "settings":
        # Hardware slider / fader bank icon
        painter.drawLine(QPointF(s * 0.26, m), QPointF(s * 0.26, s - m))
        painter.drawLine(QPointF(s * 0.50, m), QPointF(s * 0.50, s - m))
        painter.drawLine(QPointF(s * 0.74, m), QPointF(s * 0.74, s - m))
        painter.setBrush(c)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRect(QRectF(s * 0.16, s * 0.32, s * 0.20, s * 0.14))
        painter.drawRect(QRectF(s * 0.40, s * 0.56, s * 0.20, s * 0.14))
        painter.drawRect(QRectF(s * 0.64, s * 0.26, s * 0.20, s * 0.14))

    elif name == "plus":
        painter.drawLine(QPointF(s * 0.50, s * 0.20), QPointF(s * 0.50, s * 0.80))
        painter.drawLine(QPointF(s * 0.20, s * 0.50), QPointF(s * 0.80, s * 0.50))

    elif name == "up":
        painter.drawLine(QPointF(s * 0.24, s * 0.62), QPointF(s * 0.50, s * 0.34))
        painter.drawLine(QPointF(s * 0.50, s * 0.34), QPointF(s * 0.76, s * 0.62))

    elif name == "down":
        painter.drawLine(QPointF(s * 0.24, s * 0.38), QPointF(s * 0.50, s * 0.66))
        painter.drawLine(QPointF(s * 0.50, s * 0.66), QPointF(s * 0.76, s * 0.38))

    elif name == "close":
        painter.drawLine(QPointF(s * 0.26, s * 0.26), QPointF(s * 0.74, s * 0.74))
        painter.drawLine(QPointF(s * 0.74, s * 0.26), QPointF(s * 0.26, s * 0.74))

    elif name == "folder":
        poly = QPolygonF(
            [
                QPointF(m, s * 0.28),
                QPointF(s * 0.44, s * 0.28),
                QPointF(s * 0.52, s * 0.38),
                QPointF(s - m, s * 0.38),
                QPointF(s - m, s * 0.76),
                QPointF(m, s * 0.76),
            ]
        )
        painter.drawPolygon(poly)

    elif name == "download":
        painter.drawLine(QPointF(s * 0.50, s * 0.18), QPointF(s * 0.50, s * 0.64))
        painter.drawLine(QPointF(s * 0.32, s * 0.48), QPointF(s * 0.50, s * 0.66))
        painter.drawLine(QPointF(s * 0.68, s * 0.48), QPointF(s * 0.50, s * 0.66))
        painter.drawLine(QPointF(s * 0.20, s * 0.80), QPointF(s * 0.80, s * 0.80))

    elif name == "playlist":
        painter.drawLine(QPointF(m, s * 0.30), QPointF(s * 0.68, s * 0.30))
        painter.drawLine(QPointF(m, s * 0.52), QPointF(s * 0.68, s * 0.52))
        painter.drawLine(QPointF(m, s * 0.74), QPointF(s * 0.50, s * 0.74))
        painter.drawEllipse(QRectF(s * 0.66, s * 0.62, s * 0.18, s * 0.18))
        painter.drawLine(QPointF(s * 0.84, s * 0.70), QPointF(s * 0.84, s * 0.32))

    elif name == "back":
        painter.drawLine(QPointF(s * 0.78, s * 0.50), QPointF(s * 0.22, s * 0.50))
        painter.drawLine(QPointF(s * 0.44, s * 0.28), QPointF(s * 0.22, s * 0.50))
        painter.drawLine(QPointF(s * 0.44, s * 0.72), QPointF(s * 0.22, s * 0.50))

    painter.end()
    return pm


def render_icon(name: str, color: str, size: int = 16, dpr: float = 2.0) -> QIcon:
    """Return a cached HiDPI QIcon for a minimal industrial vector glyph."""
    return QIcon(render_icon_pixmap(name, color, size, dpr))
