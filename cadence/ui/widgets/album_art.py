"""AlbumArtFrame — crisp 1px framed square cover art with schematic placeholder."""

from __future__ import annotations

from collections import OrderedDict
from pathlib import Path

from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import QWidget

from cadence.library.metadata import artwork_paths
from cadence.ui.theme import CHARCOAL, ThemePalette

_PIXMAP_CACHE: OrderedDict[tuple[str, int], QPixmap] = OrderedDict()
_BACKDROP_CACHE: OrderedDict[str, QPixmap] = OrderedDict()
_PIXMAP_CACHE_LIMIT = 256
_BACKDROP_CACHE_LIMIT = 16


def clear_artwork_pixmap_cache() -> None:
    _PIXMAP_CACHE.clear()
    _BACKDROP_CACHE.clear()


def load_artwork_pixmap(art_cache_dir: Path, art_hash: str | None, size: int) -> QPixmap | None:
    if not art_hash:
        return None
    key = (art_hash, size)
    cached = _PIXMAP_CACHE.get(key)
    if cached is not None:
        _PIXMAP_CACHE.move_to_end(key)
        return cached
    full_path, thumb_path = artwork_paths(art_cache_dir, art_hash)
    chosen = thumb_path if size <= 200 and thumb_path.exists() else full_path
    if not chosen.exists():
        return None
    pm = QPixmap(str(chosen))
    if pm.isNull():
        return None
    scaled = pm.scaled(
        size * 2,
        size * 2,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    # Center-crop to exact square
    w, h = scaled.width(), scaled.height()
    side = min(w, h)
    x = (w - side) // 2
    y = (h - side) // 2
    cropped = scaled.copy(x, y, side, side)
    cropped.setDevicePixelRatio(2.0)
    _PIXMAP_CACHE[key] = cropped
    if len(_PIXMAP_CACHE) > _PIXMAP_CACHE_LIMIT:
        _PIXMAP_CACHE.popitem(last=False)
    return cropped


def load_ambient_backdrop_pixmap(art_cache_dir: Path, art_hash: str | None) -> QPixmap | None:
    """Return a cached soft-blurred cover pixmap for the modern Ambient Glass backdrop."""
    if not art_hash:
        return None
    cached = _BACKDROP_CACHE.get(art_hash)
    if cached is not None:
        _BACKDROP_CACHE.move_to_end(art_hash)
        return cached
    full_path, thumb_path = artwork_paths(art_cache_dir, art_hash)
    chosen = thumb_path if thumb_path.exists() else full_path
    if not chosen.exists():
        return None

    pm: QPixmap | None = None
    try:
        from PIL import Image, ImageFilter

        with Image.open(chosen) as img:
            rgb = img.convert("RGB").resize((180, 180), Image.Resampling.BILINEAR)
            blurred = rgb.filter(ImageFilter.GaussianBlur(radius=16))
            raw = blurred.tobytes("raw", "RGB")
            qimg = QImage(raw, blurred.width, blurred.height, blurred.width * 3, QImage.Format.Format_RGB888).copy()
            pm = QPixmap.fromImage(qimg)
    except Exception:  # noqa: BLE001
        raw_pm = QPixmap(str(chosen))
        if not raw_pm.isNull():
            pm = raw_pm.scaled(
                180,
                180,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
    if pm is None or pm.isNull():
        return None
    _BACKDROP_CACHE[art_hash] = pm
    if len(_BACKDROP_CACHE) > _BACKDROP_CACHE_LIMIT:
        _BACKDROP_CACHE.popitem(last=False)
    return pm


class AlbumArtFrame(QWidget):
    """Square cover art display with subtle geometric vinyl schematic fallback."""

    clicked = pyqtSignal()

    def __init__(
        self,
        art_cache_dir: Path,
        size: int = 48,
        palette: ThemePalette = CHARCOAL,
        clickable: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._art_cache_dir = art_cache_dir
        self._size = size
        self._palette = palette
        self._art_hash: str | None = None
        self._pixmap: QPixmap | None = None
        self._clickable = clickable
        self.setFixedSize(size, size)
        if clickable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def set_artwork(self, art_hash: str | None) -> None:
        if art_hash == self._art_hash and (art_hash is None or self._pixmap is not None):
            return
        self._art_hash = art_hash
        self._pixmap = load_artwork_pixmap(self._art_cache_dir, art_hash, self._size)
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent | None) -> None:
        if self._clickable and event and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event: object) -> None:
        painter = QPainter(self)
        p = self._palette
        s = float(self._size)

        if p.is_modern:
            radius = 8.0 if self._size <= 64 else 12.0
            frame_rect = QRectF(0.5, 0.5, s - 1.0, s - 1.0)
            clip_path = QPainterPath()
            clip_path.addRoundedRect(frame_rect, radius, radius)

            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.save()
            painter.setClipPath(clip_path)

            bg = QColor(p.bg_recessed)
            bg.setAlpha(180)
            painter.fillRect(QRectF(0, 0, s, s), bg)

            if self._pixmap is not None:
                painter.drawPixmap(QRectF(0, 0, s, s).toRect(), self._pixmap)
            else:
                cx = s / 2.0
                cy = s / 2.0
                r1 = s * 0.34
                r2 = s * 0.21
                r3 = s * 0.08
                ring_outer = QColor(255, 255, 255, 48)
                ring_inner = QColor(255, 255, 255, 26)
                painter.setPen(QPen(ring_outer, 1.2))
                painter.drawEllipse(QRectF(cx - r1, cy - r1, r1 * 2, r1 * 2))
                painter.setPen(QPen(ring_inner, 1.0))
                painter.drawEllipse(QRectF(cx - r2, cy - r2, r2 * 2, r2 * 2))
                accent_c = QColor(p.accent)
                painter.setPen(QPen(accent_c, 1.4))
                painter.drawEllipse(QRectF(cx - r3, cy - r3, r3 * 2, r3 * 2))
                painter.setBrush(accent_c)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(QRectF(cx - 1.5, cy - 1.5, 3.0, 3.0))

            painter.restore()
            painter.setPen(QPen(QColor(255, 255, 255, 36), 1.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(clip_path)
            painter.end()
            return

        painter.fillRect(QRectF(0, 0, s, s), QColor(p.bg_recessed))
        if self._pixmap is not None:
            painter.drawPixmap(QRectF(1, 1, s - 2, s - 2).toRect(), self._pixmap)
        else:
            # Minimal hardware schematic disc placeholder
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setPen(QPen(QColor(p.border_strong), 1))
            r1 = s * 0.34
            r2 = s * 0.22
            r3 = s * 0.08
            cx = s / 2.0
            cy = s / 2.0
            painter.drawEllipse(QRectF(cx - r1, cy - r1, r1 * 2, r1 * 2))
            painter.setPen(QPen(QColor(p.border), 1))
            painter.drawEllipse(QRectF(cx - r2, cy - r2, r2 * 2, r2 * 2))
            painter.setPen(QPen(QColor(p.accent), 1.2))
            painter.drawEllipse(QRectF(cx - r3, cy - r3, r3 * 2, r3 * 2))
            painter.drawPoint(int(cx), int(cy))

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setPen(QPen(QColor(p.border_strong), 1))
        painter.drawRect(QRectF(0.5, 0.5, s - 1, s - 1))
        painter.end()
