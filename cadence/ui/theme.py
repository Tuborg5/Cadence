"""Retro-DAP design tokens, font selection, and precision QSS stylesheet."""

from __future__ import annotations

from dataclasses import dataclass

from PyQt6.QtGui import QColor, QFontDatabase, QPalette


@dataclass(frozen=True, slots=True)
class ThemePalette:
    """Color tokens for a physical chassis finish."""

    name: str
    display_name: str
    bg_chassis: str
    bg_recessed: str
    bg_surface: str
    bg_elevated: str
    bg_hover: str
    bg_active: str
    bg_row_alt: str
    border: str
    border_strong: str
    border_inset: str
    text_primary: str
    text_secondary: str
    text_muted: str
    accent: str
    accent_hover: str
    accent_pressed: str
    accent_tint: str
    accent_text: str
    led_off: str
    danger: str


CHARCOAL = ThemePalette(
    name="charcoal",
    display_name="Anodized Charcoal",
    bg_chassis="#111214",
    bg_recessed="#0C0D0F",
    bg_surface="#181A1D",
    bg_elevated="#1E2125",
    bg_hover="#23262B",
    bg_active="#15171A",
    bg_row_alt="#141618",
    border="#2A2D32",
    border_strong="#3C4047",
    border_inset="#070809",
    text_primary="#ECEBE6",
    text_secondary="#9A9DA3",
    text_muted="#666A72",
    accent="#E86A17",
    accent_hover="#F27929",
    accent_pressed="#C2550F",
    accent_tint="#26180F",
    accent_text="#FFFFFF",
    led_off="#2E3238",
    danger="#D44D3E",
)

ALUMINUM = ThemePalette(
    name="aluminum",
    display_name="Brushed Aluminum",
    bg_chassis="#E6E4DE",
    bg_recessed="#D8D6CE",
    bg_surface="#F0EFEA",
    bg_elevated="#F7F6F2",
    bg_hover="#FFFFFF",
    bg_active="#DCDAD2",
    bg_row_alt="#E0DED7",
    border="#B8B5AC",
    border_strong="#918E85",
    border_inset="#C6C3B9",
    text_primary="#17181A",
    text_secondary="#4F5359",
    text_muted="#737780",
    accent="#D95B12",
    accent_hover="#E86A17",
    accent_pressed="#B3480A",
    accent_tint="#EFE0D6",
    accent_text="#FFFFFF",
    led_off="#B6B3A9",
    danger="#BD3B2D",
)

THEMES: dict[str, ThemePalette] = {
    CHARCOAL.name: CHARCOAL,
    ALUMINUM.name: ALUMINUM,
}


def get_theme(name: str) -> ThemePalette:
    return THEMES.get(name.lower(), CHARCOAL)


def _pick_font(candidates: tuple[str, ...], fallback: str) -> str:
    families = set(QFontDatabase.families())
    for cand in candidates:
        if cand in families:
            return cand
    return fallback


_CACHED_SANS: str | None = None
_CACHED_MONO: str | None = None


def sans_font_family() -> str:
    global _CACHED_SANS
    if _CACHED_SANS is None:
        _CACHED_SANS = _pick_font(
            ("IBM Plex Sans", "Inter", "SF Pro Text", "Segoe UI", "DejaVu Sans"),
            "Sans Serif",
        )
    return _CACHED_SANS


def mono_font_family() -> str:
    global _CACHED_MONO
    if _CACHED_MONO is None:
        _CACHED_MONO = _pick_font(
            ("IBM Plex Mono", "DM Mono", "JetBrains Mono", "Hack", "DejaVu Sans Mono"),
            "Monospace",
        )
    return _CACHED_MONO


def build_qt_palette(p: ThemePalette) -> QPalette:
    """Build a matching QPalette so native viewports and scroll areas never flash white."""
    pal = QPalette()
    chassis = QColor(p.bg_chassis)
    recessed = QColor(p.bg_recessed)
    surface = QColor(p.bg_surface)
    text_pri = QColor(p.text_primary)
    text_sec = QColor(p.text_secondary)
    accent = QColor(p.accent)
    accent_txt = QColor(p.accent_text)

    pal.setColor(QPalette.ColorRole.Window, chassis)
    pal.setColor(QPalette.ColorRole.WindowText, text_pri)
    pal.setColor(QPalette.ColorRole.Base, recessed)
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor(p.bg_row_alt))
    pal.setColor(QPalette.ColorRole.ToolTipBase, surface)
    pal.setColor(QPalette.ColorRole.ToolTipText, text_pri)
    pal.setColor(QPalette.ColorRole.Text, text_pri)
    pal.setColor(QPalette.ColorRole.Button, surface)
    pal.setColor(QPalette.ColorRole.ButtonText, text_pri)
    pal.setColor(QPalette.ColorRole.BrightText, accent_txt)
    pal.setColor(QPalette.ColorRole.Highlight, accent)
    pal.setColor(QPalette.ColorRole.HighlightedText, accent_txt)
    pal.setColor(QPalette.ColorRole.PlaceholderText, text_sec)
    return pal


def build_stylesheet(p: ThemePalette) -> str:
    """Generate strict flat industrial QSS with 1px borders and zero neon/blur."""
    sans = sans_font_family()
    mono = mono_font_family()
    return f"""
* {{
    font-family: "{sans}", sans-serif;
    outline: 0;
}}

QMainWindow, QDialog {{
    background-color: {p.bg_chassis};
    color: {p.text_primary};
}}

QStackedWidget, QWidget#StageCanvas {{
    background-color: {p.bg_chassis};
}}

QWidget {{
    color: {p.text_primary};
    background-color: transparent;
}}

/* ── Structural Panels ── */
#Sidebar {{
    background-color: {p.bg_recessed};
    border-right: 1px solid {p.border};
}}

#TopBar {{
    background-color: {p.bg_chassis};
    border-bottom: 1px solid {p.border};
}}

#TransportDeck {{
    background-color: {p.bg_recessed};
    border-top: 1px solid {p.border_strong};
}}

#QueuePanel {{
    background-color: {p.bg_recessed};
    border-left: 1px solid {p.border};
}}

#UpdateBanner {{
    background-color: {p.accent_tint};
    border-bottom: 1px solid {p.accent};
}}

#CardFrame, #SettingsGroup, #TelemetryCell {{
    background-color: {p.bg_surface};
    border: 1px solid {p.border};
    border-radius: 2px;
}}

#SettingsGroup QLabel, #TelemetryCell QLabel {{
    border: none;
    background-color: transparent;
}}

#AlbumCard {{
    background-color: {p.bg_surface};
    border: 1px solid {p.border};
    border-radius: 2px;
}}

#AlbumCard:hover {{
    background-color: {p.bg_hover};
    border: 1px solid {p.border_strong};
}}

#RecessedPlate {{
    background-color: {p.bg_recessed};
    border: 1px solid {p.border};
    border-radius: 2px;
}}

#RecessedPlate QLabel {{
    border: none;
    background-color: transparent;
}}

/* ── Typography Roles ── */
#BrandWordmark {{
    font-family: "{sans}", sans-serif;
    font-size: 14px;
    font-weight: 700;
    letter-spacing: 3px;
    color: {p.text_primary};
}}

#BrandModel {{
    font-family: "{mono}", monospace;
    font-size: 10px;
    font-weight: 600;
    color: {p.accent};
    letter-spacing: 1px;
}}

#SectionLegend {{
    font-family: "{mono}", monospace;
    font-size: 10px;
    font-weight: 600;
    color: {p.text_secondary};
    letter-spacing: 1.5px;
}}

#ViewTitle {{
    font-size: 16px;
    font-weight: 600;
    color: {p.text_primary};
    letter-spacing: 0.4px;
}}

#MonoReadout {{
    font-family: "{mono}", monospace;
    font-size: 11px;
    color: {p.text_secondary};
}}

#MonoReadoutBright {{
    font-family: "{mono}", monospace;
    font-size: 11px;
    font-weight: 600;
    color: {p.text_primary};
}}

#MonoValueLarge {{
    font-family: "{mono}", monospace;
    font-size: 14px;
    font-weight: 600;
    color: {p.text_primary};
}}

#SecondaryText {{
    color: {p.text_secondary};
    font-size: 12px;
}}

#MutedText {{
    color: {p.text_muted};
    font-size: 11px;
}}

#UpdateLinkLabel {{
    color: {p.accent};
    font-family: "{mono}", monospace;
    font-size: 11px;
    font-weight: 600;
}}

/* ── Navigation Buttons ── */
QPushButton#NavButton {{
    text-align: left;
    padding: 7px 12px;
    background-color: transparent;
    border: 1px solid transparent;
    border-left: 2px solid transparent;
    border-radius: 1px;
    color: {p.text_secondary};
    font-size: 12px;
    font-weight: 500;
}}

QPushButton#NavButton:hover {{
    background-color: {p.bg_surface};
    color: {p.text_primary};
}}

QPushButton#NavButton:checked {{
    background-color: {p.bg_surface};
    border-top: 1px solid {p.border};
    border-right: 1px solid {p.border};
    border-bottom: 1px solid {p.border};
    border-left: 2px solid {p.accent};
    color: {p.text_primary};
    font-weight: 600;
}}

QPushButton#UpdateNavBadge {{
    background-color: {p.accent_tint};
    border: 1px solid {p.accent};
    border-radius: 2px;
    color: {p.accent};
    font-family: "{mono}", monospace;
    font-size: 10px;
    font-weight: 600;
    padding: 6px 8px;
    text-align: left;
}}

QPushButton#UpdateNavBadge:hover {{
    background-color: {p.accent};
    color: {p.accent_text};
}}

/* ── Tactile Buttons ── */
QPushButton {{
    background-color: {p.bg_surface};
    border: 1px solid {p.border_strong};
    border-radius: 2px;
    padding: 5px 12px;
    color: {p.text_primary};
    font-size: 12px;
    font-weight: 500;
}}

QPushButton:hover {{
    background-color: {p.bg_hover};
    border-color: {p.text_muted};
}}

QPushButton:pressed {{
    background-color: {p.bg_active};
}}

QPushButton:disabled {{
    color: {p.text_muted};
    border-color: {p.border};
    background-color: {p.bg_recessed};
}}

QPushButton#AccentButton {{
    background-color: {p.accent};
    border: 1px solid {p.accent};
    color: {p.accent_text};
    font-family: "{mono}", monospace;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.6px;
    padding: 6px 14px;
}}

QPushButton#AccentButton:hover {{
    background-color: {p.accent_hover};
    border-color: {p.accent_hover};
}}

QPushButton#AccentButton:pressed {{
    background-color: {p.accent_pressed};
}}

QPushButton#GhostButton {{
    background-color: transparent;
    border: 1px solid transparent;
    padding: 4px 8px;
    color: {p.text_secondary};
    font-family: "{mono}", monospace;
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 0.8px;
}}

QPushButton#GhostButton:hover {{
    background-color: {p.bg_hover};
    border: 1px solid {p.border};
    color: {p.text_primary};
}}

QPushButton#DangerButton {{
    background-color: transparent;
    border: 1px solid {p.border_strong};
    color: {p.danger};
    font-family: "{mono}", monospace;
    font-size: 10px;
    font-weight: 600;
    padding: 5px 10px;
}}

QPushButton#DangerButton:hover {{
    border-color: {p.danger};
    background-color: {p.bg_hover};
}}

QPushButton#EqPresetButton {{
    background-color: {p.bg_recessed};
    border: 1px solid {p.border_strong};
    border-radius: 2px;
    padding: 5px 12px;
    color: {p.text_secondary};
    font-family: "{mono}", monospace;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.4px;
}}

QPushButton#EqPresetButton:hover {{
    background-color: {p.bg_hover};
    border-color: {p.text_muted};
    color: {p.text_primary};
}}

QPushButton#EqPresetButton:checked {{
    background-color: {p.accent_tint};
    border: 1px solid {p.accent};
    color: {p.accent};
}}

QPushButton#EqPowerButton {{
    background-color: {p.bg_recessed};
    border: 1px solid {p.border_strong};
    border-radius: 2px;
    padding: 5px 12px;
    color: {p.text_muted};
    font-family: "{mono}", monospace;
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 0.8px;
}}

QPushButton#EqPowerButton:hover {{
    background-color: {p.bg_hover};
    color: {p.text_primary};
}}

QPushButton#EqPowerButton:checked {{
    background-color: {p.accent};
    border: 1px solid {p.accent};
    color: {p.accent_text};
}}

/* ── Inputs ── */
QLineEdit {{
    background-color: {p.bg_recessed};
    border: 1px solid {p.border};
    border-radius: 2px;
    padding: 5px 9px;
    color: {p.text_primary};
    font-size: 12px;
    selection-background-color: {p.accent};
    selection-color: {p.accent_text};
}}

QLineEdit:focus {{
    border: 1px solid {p.accent};
}}

QComboBox {{
    background-color: {p.bg_recessed};
    border: 1px solid {p.border_strong};
    border-radius: 2px;
    padding: 4px 10px;
    color: {p.text_primary};
    font-size: 12px;
    min-width: 140px;
}}

QComboBox:hover {{
    border-color: {p.text_muted};
}}

QComboBox::drop-down {{
    border: none;
    width: 20px;
}}

QComboBox QAbstractItemView {{
    background-color: {p.bg_surface};
    border: 1px solid {p.border_strong};
    selection-background-color: {p.accent};
    selection-color: {p.accent_text};
}}

QCheckBox {{
    spacing: 8px;
    font-size: 12px;
    color: {p.text_primary};
}}

QCheckBox::indicator {{
    width: 14px;
    height: 14px;
    border: 1px solid {p.border_strong};
    border-radius: 1px;
    background-color: {p.bg_recessed};
}}

QCheckBox::indicator:checked {{
    background-color: {p.accent};
    border-color: {p.accent};
}}

/* ── Tables & Lists ── */
QTableWidget, QListWidget {{
    background-color: {p.bg_chassis};
    alternate-background-color: {p.bg_row_alt};
    border: none;
    gridline-color: {p.border};
    color: {p.text_primary};
    font-size: 12px;
    selection-background-color: {p.accent_tint};
    selection-color: {p.text_primary};
}}

QTableWidget::item {{
    padding: 4px 6px;
    border-bottom: 1px solid {p.border};
}}

QTableWidget::item:selected {{
    background-color: {p.accent_tint};
    color: {p.text_primary};
    border-top: 1px solid {p.accent};
    border-bottom: 1px solid {p.accent};
}}

QHeaderView::section {{
    background-color: {p.bg_recessed};
    color: {p.text_muted};
    border: none;
    border-bottom: 1px solid {p.border_strong};
    border-right: 1px solid {p.border};
    padding: 6px 10px;
    font-family: "{mono}", monospace;
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 1px;
}}

QHeaderView::section:hover {{
    color: {p.text_primary};
    background-color: {p.bg_surface};
}}

QListWidget#QueueList, QListWidget#SidebarList, QListWidget#FolderList {{
    background-color: transparent;
    border: none;
}}

QListWidget#SidebarList::item {{
    padding: 5px 12px;
    border-left: 2px solid transparent;
    color: {p.text_secondary};
    font-size: 12px;
}}

QListWidget#SidebarList::item:hover {{
    background-color: {p.bg_surface};
    color: {p.text_primary};
}}

QListWidget#SidebarList::item:selected {{
    background-color: {p.bg_surface};
    border-left: 2px solid {p.accent};
    color: {p.text_primary};
    font-weight: 600;
}}

QListWidget#QueueList::item {{
    padding: 6px 10px;
    border-bottom: 1px solid {p.border};
    color: {p.text_primary};
}}

QListWidget#QueueList::item:selected {{
    background-color: {p.accent_tint};
    color: {p.text_primary};
}}

QListWidget#FolderList {{
    background-color: {p.bg_recessed};
    border: 1px solid {p.border};
    border-radius: 2px;
}}

QListWidget#FolderList::item {{
    padding: 6px 10px;
    border-bottom: 1px solid {p.border};
    font-family: "{mono}", monospace;
    font-size: 11px;
}}

QListWidget#ArtistList {{
    background-color: {p.bg_recessed};
    border-right: 1px solid {p.border};
}}

QListWidget#ArtistList::item {{
    padding: 9px 12px;
    border-bottom: 1px solid {p.border};
}}

QListWidget#ArtistList::item:selected {{
    background-color: {p.accent_tint};
    border-left: 2px solid {p.accent};
    color: {p.text_primary};
}}

/* ── Progress Bar ── */
QProgressBar {{
    background-color: {p.bg_recessed};
    border: 1px solid {p.border};
    border-radius: 1px;
    height: 10px;
    text-align: center;
    font-family: "{mono}", monospace;
    font-size: 9px;
    color: {p.text_primary};
}}

QProgressBar::chunk {{
    background-color: {p.accent};
}}

/* ── Scroll Areas & Bars ── */
QScrollArea {{
    border: none;
    background-color: {p.bg_chassis};
}}

QScrollArea > QWidget > QWidget {{
    background-color: {p.bg_chassis};
}}

QScrollBar:vertical {{
    background-color: {p.bg_recessed};
    width: 8px;
    margin: 0;
    border-left: 1px solid {p.border};
}}

QScrollBar::handle:vertical {{
    background-color: {p.border_strong};
    min-height: 28px;
}}

QScrollBar::handle:vertical:hover {{
    background-color: {p.text_muted};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    height: 0;
    background: none;
}}

QScrollBar:horizontal {{
    background-color: {p.bg_recessed};
    height: 8px;
    margin: 0;
    border-top: 1px solid {p.border};
}}

QScrollBar::handle:horizontal {{
    background-color: {p.border_strong};
    min-width: 28px;
}}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    width: 0;
    background: none;
}}

/* ── Menus & Text Edits ── */
QMenu {{
    background-color: {p.bg_elevated};
    border: 1px solid {p.border_strong};
    padding: 4px 0;
}}

QMenu::item {{
    padding: 6px 20px;
    font-size: 12px;
    color: {p.text_primary};
}}

QMenu::item:selected {{
    background-color: {p.accent};
    color: {p.accent_text};
}}

QMenu::separator {{
    height: 1px;
    background-color: {p.border};
    margin: 4px 0;
}}

QTextEdit, QPlainTextEdit {{
    background-color: {p.bg_recessed};
    border: 1px solid {p.border};
    border-radius: 2px;
    padding: 8px;
    font-family: "{mono}", monospace;
    font-size: 11px;
    color: {p.text_primary};
}}

QSplitter::handle {{
    background-color: {p.border};
}}

QToolTip {{
    background-color: {p.bg_elevated};
    color: {p.text_primary};
    border: 1px solid {p.border_strong};
    padding: 4px 6px;
    font-family: "{mono}", monospace;
    font-size: 10px;
}}

QFrame#HairlineH {{
    background-color: {p.border};
    max-height: 1px;
    min-height: 1px;
}}

QFrame#HairlineV {{
    background-color: {p.border};
    max-width: 1px;
    min-width: 1px;
}}
"""
