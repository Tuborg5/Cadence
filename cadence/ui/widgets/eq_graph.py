"""EqGraphWidget — real-time logarithmic frequency-response oscilloscope for 10-band EQ."""

from __future__ import annotations

import math
from collections.abc import Sequence

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
)
from PyQt6.QtWidgets import QSizePolicy, QWidget

from cadence.audio.equalizer import (
    EQ_BAND_FREQUENCIES,
    EQ_BAND_LABELS,
    EQ_MAX_DB,
    EQ_MIN_DB,
    EQ_PRESET_CUSTOM,
    evaluate_eq_response_db,
    is_eq_flat,
    normalize_eq_bands,
)
from cadence.ui.theme import CHARCOAL, ThemePalette, mono_font_family

_FREQ_MIN = 20.0
_FREQ_MAX = 20000.0
_LOG_MIN = math.log10(_FREQ_MIN)
_LOG_MAX = math.log10(_FREQ_MAX)
_LOG_SPAN = _LOG_MAX - _LOG_MIN
_CURVE_SAMPLES = 160
_DB_TICKS: tuple[int, ...] = (12, 6, 0, -6, -12)
_SAMPLE_FREQS: tuple[float, ...] = tuple(
    10.0 ** (_LOG_MIN + (_LOG_SPAN * idx) / (_CURVE_SAMPLES - 1))
    for idx in range(_CURVE_SAMPLES)
)


def _format_freq_hz(freq_hz: float) -> str:
    if freq_hz >= 1000.0:
        khz = freq_hz / 1000.0
        return f"{khz:.1f} kHz" if khz < 10.0 else f"{int(round(khz))} kHz"
    return f"{int(round(freq_hz))} Hz"


class EqGraphWidget(QWidget):
    """Interactive RBJ biquad frequency-response display (20 Hz – 20 kHz, ±12 dB)."""

    band_changed = pyqtSignal(int, float)
    band_committed = pyqtSignal(int, float)

    def __init__(
        self,
        palette: ThemePalette = CHARCOAL,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._palette = palette
        self._bands: list[float] = [0.0] * len(EQ_BAND_FREQUENCIES)
        self._enabled: bool = True
        self._preset_name: str = "Flat"
        self._hover_band: int = -1
        self._drag_band: int = -1
        self._hover_freq_hz: float | None = None
        self._hover_db: float | None = None
        self._curve_db: list[float] = evaluate_eq_response_db(self._bands, _SAMPLE_FREQS)
        self._mono_font = QFont(mono_font_family(), 9)
        self._mono_hdr_font = QFont(mono_font_family(), 9)
        self._mono_hdr_font.setWeight(QFont.Weight.DemiBold)

        self.setMinimumHeight(180)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)

    @property
    def curve_db(self) -> list[float]:
        """Current plotted response values in dB across 160 log-spaced points."""
        return list(self._curve_db)

    @property
    def bands(self) -> list[float]:
        return list(self._bands)

    @property
    def eq_enabled(self) -> bool:
        return self._enabled

    @property
    def preset_name(self) -> str:
        return self._preset_name

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def set_state(self, enabled: bool, preset_name: str, bands: Sequence[float]) -> None:
        self._enabled = bool(enabled)
        self._preset_name = preset_name or EQ_PRESET_CUSTOM
        self._bands = normalize_eq_bands(bands)
        self._curve_db = evaluate_eq_response_db(self._bands, _SAMPLE_FREQS)
        self.update()

    def _plot_rect(self) -> QRectF:
        left = 48.0
        right = 18.0
        top = 34.0
        bottom = 30.0
        w = max(80.0, float(self.width()) - left - right)
        h = max(80.0, float(self.height()) - top - bottom)
        return QRectF(left, top, w, h)

    def _freq_to_x(self, freq_hz: float, rect: QRectF) -> float:
        clamped = max(_FREQ_MIN, min(_FREQ_MAX, freq_hz))
        ratio = (math.log10(clamped) - _LOG_MIN) / _LOG_SPAN
        return rect.left() + ratio * rect.width()

    def _x_to_freq(self, x: float, rect: QRectF) -> float:
        ratio = max(0.0, min(1.0, (x - rect.left()) / max(1.0, rect.width())))
        return float(10.0 ** (_LOG_MIN + ratio * _LOG_SPAN))

    def _db_to_y(self, db: float, rect: QRectF) -> float:
        clamped = max(EQ_MIN_DB - 1.5, min(EQ_MAX_DB + 1.5, db))
        norm = (EQ_MAX_DB - clamped) / (EQ_MAX_DB - EQ_MIN_DB)
        # Keep ±12 dB lines inside a small padding inside the plot rect
        inner_pad = 4.0
        usable_h = max(1.0, rect.height() - inner_pad * 2.0)
        return rect.top() + inner_pad + norm * usable_h

    def _y_to_db(self, y: float, rect: QRectF) -> float:
        inner_pad = 4.0
        usable_h = max(1.0, rect.height() - inner_pad * 2.0)
        norm = (y - rect.top() - inner_pad) / usable_h
        raw = EQ_MAX_DB - norm * (EQ_MAX_DB - EQ_MIN_DB)
        stepped = round(raw * 2.0) / 2.0
        return max(EQ_MIN_DB, min(EQ_MAX_DB, stepped))

    def _nearest_band(self, pos: QPointF, max_dist_px: float = 16.0) -> int:
        rect = self._plot_rect()
        best_idx = -1
        best_dist = max_dist_px
        for idx, freq in enumerate(EQ_BAND_FREQUENCIES):
            nx = self._freq_to_x(float(freq), rect)
            ny = self._db_to_y(self._bands[idx], rect)
            dist = math.hypot(pos.x() - nx, pos.y() - ny)
            if dist <= best_dist:
                best_dist = dist
                best_idx = idx
        return best_idx

    def _update_band_from_pos(self, band_idx: int, y: float, commit: bool) -> None:
        rect = self._plot_rect()
        gain = self._y_to_db(y, rect)
        if abs(gain - self._bands[band_idx]) < 0.05 and not commit:
            return
        self._bands[band_idx] = 0.0 if gain == 0.0 else gain
        self._curve_db = evaluate_eq_response_db(self._bands, _SAMPLE_FREQS)
        self._hover_freq_hz = float(EQ_BAND_FREQUENCIES[band_idx])
        self._hover_db = self._bands[band_idx]
        if commit:
            self.band_committed.emit(band_idx, self._bands[band_idx])
        else:
            self.band_changed.emit(band_idx, self._bands[band_idx])
        self.update()

    def mousePressEvent(self, event: QMouseEvent | None) -> None:
        if event and event.button() == Qt.MouseButton.LeftButton:
            idx = self._nearest_band(event.position(), max_dist_px=18.0)
            if idx >= 0:
                self._drag_band = idx
                self._hover_band = idx
                self.setCursor(Qt.CursorShape.SizeVerCursor)
                self._update_band_from_pos(idx, event.position().y(), commit=False)
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent | None) -> None:
        if not event:
            return
        pos = event.position()
        rect = self._plot_rect()
        if self._drag_band >= 0:
            self._update_band_from_pos(self._drag_band, pos.y(), commit=False)
            event.accept()
            return

        self._hover_band = self._nearest_band(pos, max_dist_px=16.0)
        if rect.contains(pos):
            freq = self._x_to_freq(pos.x(), rect)
            self._hover_freq_hz = freq
            self._hover_db = evaluate_eq_response_db(self._bands, (freq,))[0]
            self.setCursor(
                Qt.CursorShape.SizeVerCursor if self._hover_band >= 0 else Qt.CursorShape.CrossCursor
            )
        else:
            self._hover_freq_hz = None
            self._hover_db = None
            self.setCursor(Qt.CursorShape.ArrowCursor)
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent | None) -> None:
        if event and event.button() == Qt.MouseButton.LeftButton and self._drag_band >= 0:
            idx = self._drag_band
            self._drag_band = -1
            self._update_band_from_pos(idx, event.position().y(), commit=True)
            self.setCursor(Qt.CursorShape.SizeVerCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent | None) -> None:
        if event and event.button() == Qt.MouseButton.LeftButton:
            idx = self._nearest_band(event.position(), max_dist_px=18.0)
            if idx >= 0:
                self._bands[idx] = 0.0
                self._curve_db = evaluate_eq_response_db(self._bands, _SAMPLE_FREQS)
                self.band_committed.emit(idx, 0.0)
                self.update()
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def leaveEvent(self, _event: object) -> None:
        if self._drag_band < 0:
            self._hover_band = -1
            self._hover_freq_hz = None
            self._hover_db = None
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.update()

    def paintEvent(self, _event: object) -> None:
        painter = QPainter(self)
        p = self._palette
        w = float(self.width())
        h = float(self.height())
        rect = self._plot_rect()
        active = self._enabled and not is_eq_flat(self._bands)
        mono = self._mono_font
        mono_hdr = self._mono_hdr_font

        # Recessed oscilloscope chassis
        if p.is_modern:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            bg_c = QColor(p.bg_recessed)
            bg_c.setAlpha(135)
            painter.setBrush(bg_c)
            painter.setPen(QPen(QColor(255, 255, 255, 26), 1.0))
            painter.drawRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), float(p.radius_md), float(p.radius_md))
        else:
            painter.fillRect(QRectF(0, 0, w, h), QColor(p.bg_recessed))
            painter.setPen(QPen(QColor(p.border_strong), 1))
            painter.drawRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0))

        # Top telemetry strip
        painter.setFont(mono_hdr)
        painter.setPen(QColor(p.text_secondary))
        painter.drawText(
            QRectF(14.0, 8.0, w * 0.55, 18.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            "FREQ RESPONSE  //  20 Hz – 20 kHz",
        )

        if self._hover_freq_hz is not None and self._hover_db is not None:
            right_text = f"{_format_freq_hz(self._hover_freq_hz)}   {self._hover_db:+.1f} dB"
            right_color = QColor(p.accent if self._enabled else p.text_secondary)
        else:
            state_lbl = "BYPASSED" if not self._enabled else ("FLAT" if not active else "ACTIVE")
            right_text = f"{self._preset_name.upper()}  •  {state_lbl}"
            right_color = QColor(p.accent if active else p.text_muted)
        painter.setPen(right_color)
        painter.drawText(
            QRectF(w * 0.45, 8.0, w * 0.55 - 14.0, 18.0),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            right_text,
        )

        # Subtle separator under header strip
        painter.setPen(QPen(QColor(p.border), 1))
        painter.drawLine(QPointF(1.0, 29.5), QPointF(w - 1.0, 29.5))

        # Horizontal dB gridlines & left labels
        painter.setFont(mono)
        for db in _DB_TICKS:
            y = self._db_to_y(float(db), rect)
            if db == 0:
                grid_pen = QPen(QColor(p.border_strong), 1, Qt.PenStyle.SolidLine)
                label_color = QColor(p.text_secondary)
            else:
                grid_pen = QPen(QColor(p.border), 1, Qt.PenStyle.DotLine)
                label_color = QColor(p.text_muted)
            painter.setPen(grid_pen)
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))

            painter.setPen(label_color)
            lbl = f"{db:+d}" if db != 0 else " 0"
            painter.drawText(
                QRectF(4.0, y - 8.0, rect.left() - 10.0, 16.0),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                lbl,
            )

        # Vertical ISO band gridlines & bottom frequency labels
        for idx, (freq, label) in enumerate(zip(EQ_BAND_FREQUENCIES, EQ_BAND_LABELS)):
            x = self._freq_to_x(float(freq), rect)
            is_focus = idx == self._hover_band or idx == self._drag_band
            line_color = QColor(p.border_strong if is_focus else p.border)
            painter.setPen(QPen(line_color, 1, Qt.PenStyle.SolidLine if is_focus else Qt.PenStyle.DotLine))
            painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))

            painter.setPen(QColor(p.accent if is_focus else p.text_muted))
            painter.drawText(
                QRectF(x - 18.0, rect.bottom() + 6.0, 36.0, 16.0),
                Qt.AlignmentFlag.AlignCenter,
                label,
            )

        # Clip response curve cleanly to plot area
        painter.save()
        painter.setClipRect(rect.adjusted(-2.0, -2.0, 2.0, 2.0))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        zero_y = self._db_to_y(0.0, rect)
        line_path = QPainterPath()
        fill_path = QPainterPath()
        for idx, (freq_hz, db_val) in enumerate(zip(_SAMPLE_FREQS, self._curve_db)):
            px = self._freq_to_x(freq_hz, rect)
            py = self._db_to_y(db_val, rect)
            if idx == 0:
                line_path.moveTo(px, py)
                fill_path.moveTo(px, zero_y)
                fill_path.lineTo(px, py)
            else:
                line_path.lineTo(px, py)
                fill_path.lineTo(px, py)

        last_x = self._freq_to_x(_SAMPLE_FREQS[-1], rect)
        fill_path.lineTo(last_x, zero_y)
        fill_path.closeSubpath()

        curve_base = QColor(p.accent if self._enabled else p.text_muted)
        if p.is_modern:
            grad = QLinearGradient(0.0, rect.top(), 0.0, rect.bottom())
            top_c = QColor(curve_base)
            top_c.setAlpha(82 if active else 30)
            bot_c = QColor(curve_base)
            bot_c.setAlpha(6)
            grad.setColorAt(0.0, top_c)
            grad.setColorAt(1.0, bot_c)
            painter.fillPath(fill_path, grad)
        else:
            fill_color = QColor(curve_base)
            fill_color.setAlpha(48 if active else 22)
            painter.fillPath(fill_path, fill_color)

        stroke_style = Qt.PenStyle.SolidLine if self._enabled else Qt.PenStyle.DashLine
        painter.setPen(QPen(curve_base, 2.0, stroke_style, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(line_path)

        # 10 hardware node markers
        for idx, (freq, gain) in enumerate(zip(EQ_BAND_FREQUENCIES, self._bands)):
            nx = self._freq_to_x(float(freq), rect)
            ny = self._db_to_y(gain, rect)
            is_focus = idx == self._hover_band or idx == self._drag_band
            half = 4.8 if is_focus else 3.4
            node_rect = QRectF(nx - half, ny - half, half * 2.0, half * 2.0)
            border_c = QColor(
                p.text_primary if is_focus else (p.accent if self._enabled else p.text_muted)
            )
            if p.is_modern:
                painter.setBrush(QColor(p.accent if (is_focus and self._enabled) else p.bg_elevated))
                painter.setPen(QPen(border_c, 1.4))
                painter.drawEllipse(node_rect)
            else:
                painter.fillRect(node_rect, QColor(p.accent if (is_focus and self._enabled) else p.bg_elevated))
                painter.setPen(QPen(border_c, 1.2))
                painter.drawRect(node_rect)

        painter.restore()
        painter.end()
