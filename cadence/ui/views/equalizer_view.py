"""EqualizerView — 10-band graphic EQ console with 5 presets and live response graph."""

from __future__ import annotations

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from cadence.audio.equalizer import (
    EQ_BAND_LABELS,
    EQ_PRESET_NAMES,
    detect_eq_preset,
    is_eq_flat,
    normalize_eq_bands,
)
from cadence.core.controller import PlaybackController
from cadence.ui.theme import CHARCOAL, ThemePalette, mono_font_family
from cadence.ui.widgets.eq_fader import EqBandFader
from cadence.ui.widgets.eq_graph import EqGraphWidget


class EqualizerView(QWidget):
    """Hardware-styled 10-band graphic equalizer with live frequency-response curve."""

    def __init__(
        self,
        controller: PlaybackController,
        palette: ThemePalette = CHARCOAL,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._controller = controller
        self._palette = palette
        self._syncing = False
        self._pending_bands: list[float] | None = None

        self._push_timer = QTimer(self)
        self._push_timer.setSingleShot(True)
        self._push_timer.setInterval(45)
        self._push_timer.timeout.connect(self._flush_live_bands)

        self.setObjectName("StageCanvas")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 20)
        outer.setSpacing(14)

        # ── 1. Control & Preset Console ──────────────────────────────────────
        ctrl_frame = QFrame()
        ctrl_frame.setObjectName("SettingsGroup")
        cl = QVBoxLayout(ctrl_frame)
        cl.setContentsMargins(18, 14, 18, 14)
        cl.setSpacing(12)

        top_row = QHBoxLayout()
        top_row.setSpacing(10)

        legend = QLabel("10-BAND GRAPHIC EQUALIZER")
        legend.setObjectName("SectionLegend")

        self._status_badge = QLabel("FLAT")
        self._status_badge.setObjectName("MonoReadoutBright")
        self._status_badge.setFont(QFont(mono_font_family(), 10))

        self._btn_power = QPushButton("EQ: ON")
        self._btn_power.setObjectName("EqPowerButton")
        self._btn_power.setCheckable(True)
        self._btn_power.setFixedWidth(116)
        self._btn_power.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_power.toggled.connect(self._on_power_toggled)

        self._btn_reset = QPushButton("RESET")
        self._btn_reset.setObjectName("GhostButton")
        self._btn_reset.setToolTip("Reset all 10 bands to Flat (0.0 dB)")
        self._btn_reset.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_reset.clicked.connect(self._controller.reset_eq)

        top_row.addWidget(legend)
        top_row.addSpacing(6)
        top_row.addWidget(self._status_badge)
        top_row.addStretch(1)
        top_row.addWidget(self._btn_reset)
        top_row.addWidget(self._btn_power)
        cl.addLayout(top_row)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(8)
        preset_lbl = QLabel("PRESETS")
        preset_lbl.setObjectName("MutedText")
        preset_lbl.setFont(QFont(mono_font_family(), 9))
        preset_row.addWidget(preset_lbl)

        self._preset_group = QButtonGroup(self)
        self._preset_group.setExclusive(False)
        self._preset_buttons: dict[str, QPushButton] = {}
        for name in EQ_PRESET_NAMES:
            btn = QPushButton(name)
            btn.setObjectName("EqPresetButton")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked, n=name: self._on_preset_clicked(n))
            self._preset_group.addButton(btn)
            self._preset_buttons[name] = btn
            preset_row.addWidget(btn)
        preset_row.addStretch(1)
        cl.addLayout(preset_row)

        outer.addWidget(ctrl_frame)

        # ── 2. Live Frequency-Response Graph ─────────────────────────────────
        self._graph = EqGraphWidget(palette, self)
        self._graph.band_changed.connect(self._on_band_dragged)
        self._graph.band_committed.connect(self._on_band_committed)
        outer.addWidget(self._graph, 1)

        # ── 3. 10-Band Fader Bank ────────────────────────────────────────────
        bank_frame = QFrame()
        bank_frame.setObjectName("SettingsGroup")
        bl = QVBoxLayout(bank_frame)
        bl.setContentsMargins(16, 14, 16, 12)
        bl.setSpacing(10)

        fader_row = QHBoxLayout()
        fader_row.setContentsMargins(0, 0, 0, 0)
        fader_row.setSpacing(4)

        scale_col = QVBoxLayout()
        scale_col.setContentsMargins(0, 18, 6, 20)
        scale_col.setSpacing(0)
        mono_scale = QFont(mono_font_family(), 9)
        for text in ("+12", "+6", "0 dB", "-6", "-12"):
            lbl = QLabel(text)
            lbl.setObjectName("MutedText")
            lbl.setFont(mono_scale)
            lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            lbl.setFixedWidth(32)
            scale_col.addWidget(lbl)
            if text != "-12":
                scale_col.addStretch(1)
        fader_row.addLayout(scale_col)

        self._faders: list[EqBandFader] = []
        for idx, label in enumerate(EQ_BAND_LABELS):
            fader = EqBandFader(idx, label, palette, self)
            fader.gain_changed.connect(self._on_band_dragged)
            fader.gain_committed.connect(self._on_band_committed)
            self._faders.append(fader)
            fader_row.addWidget(fader, 1)

        bl.addLayout(fader_row)

        hint = QLabel(
            "DRAG FADERS OR GRAPH NODES  •  DOUBLE-CLICK ANY BAND TO ZERO  •  SCROLL ±0.5 dB"
        )
        hint.setObjectName("MutedText")
        hint.setFont(QFont(mono_font_family(), 9))
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bl.addWidget(hint)

        outer.addWidget(bank_frame)

        # Wire controller updates & perform initial sync
        self._controller.equalizer_changed.connect(self._sync_from_state)
        self._sync_from_state(
            self._controller.eq_enabled,
            self._controller.eq_preset,
            self._controller.eq_bands,
        )

    @property
    def graph(self) -> EqGraphWidget:
        return self._graph

    @property
    def faders(self) -> list[EqBandFader]:
        return list(self._faders)

    @property
    def preset_buttons(self) -> dict[str, QPushButton]:
        return dict(self._preset_buttons)

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._graph.set_palette(palette)
        for fader in self._faders:
            fader.set_palette(palette)

    def _on_power_toggled(self, checked: bool) -> None:
        if self._syncing:
            return
        self._controller.set_eq_enabled(checked)

    def _on_preset_clicked(self, preset_name: str) -> None:
        self._push_timer.stop()
        self._pending_bands = None
        self._controller.apply_eq_preset(preset_name)

    def _on_band_dragged(self, band_index: int, gain_db: float) -> None:
        if self._syncing:
            return
        bands = list(self._controller.eq_bands) if self._pending_bands is None else list(self._pending_bands)
        if not (0 <= band_index < len(bands)):
            return
        bands[band_index] = gain_db
        norm = normalize_eq_bands(bands)
        self._pending_bands = norm
        preset = detect_eq_preset(norm)
        enabled = self._controller.eq_enabled

        self._faders[band_index].set_value(norm[band_index])
        self._graph.set_state(enabled, preset, norm)
        self._update_status_and_presets(enabled, preset, norm)
        if not self._push_timer.isActive():
            self._push_timer.start()

    def _on_band_committed(self, band_index: int, gain_db: float) -> None:
        if self._syncing:
            return
        self._push_timer.stop()
        base = list(self._controller.eq_bands) if self._pending_bands is None else list(self._pending_bands)
        self._pending_bands = None
        if not (0 <= band_index < len(base)):
            return
        base[band_index] = gain_db
        self._controller.set_eq_bands(base, persist=True)

    def _flush_live_bands(self) -> None:
        if self._pending_bands is None:
            return
        bands = self._pending_bands
        self._pending_bands = None
        self._controller.set_eq_bands(bands, persist=False)

    def _update_status_and_presets(
        self,
        enabled: bool,
        preset_name: str,
        bands: list[float],
    ) -> None:
        for name, btn in self._preset_buttons.items():
            btn.setChecked(name == preset_name)
        if not enabled:
            self._status_badge.setText(f"{preset_name.upper()}  •  BYPASSED")
            self._btn_power.setText("EQ: BYPASSED")
        elif is_eq_flat(bands):
            self._status_badge.setText("FLAT  •  BIT-PERFECT")
            self._btn_power.setText("EQ: ON")
        else:
            self._status_badge.setText(f"{preset_name.upper()}  •  ACTIVE")
            self._btn_power.setText("EQ: ON")

    def _sync_from_state(
        self,
        enabled: bool,
        preset_name: str,
        bands_db: list[float],
    ) -> None:
        self._syncing = True
        try:
            norm = normalize_eq_bands(bands_db)
            self._btn_power.setChecked(bool(enabled))
            self._graph.set_state(bool(enabled), preset_name, norm)
            for idx, fader in enumerate(self._faders):
                fader.set_value(norm[idx])
                fader.set_enabled_visual(bool(enabled))
            self._update_status_and_presets(bool(enabled), preset_name, norm)
        finally:
            self._syncing = False
