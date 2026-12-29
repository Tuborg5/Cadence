"""Retro-DAP design tokens, font selection, and precision QSS stylesheet."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

from PyQt6.QtGui import QColor, QFontDatabase, QPalette

from cadence.library.metadata import artwork_paths
from cadence.ui.artwork_colors import (
    build_ambient_palette_tokens,
    build_retro_dark_palette_tokens,
    build_retro_light_palette_tokens,
    extract_palette_colors_from_image,
    hex_to_rgba_css,
)


@dataclass(frozen=True, slots=True)
class ThemePalette:
    """Color tokens for a physical chassis finish or modern ambient surface."""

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
    is_modern: bool = False
    is_dynamic: bool = False
    window_opacity: float = 1.0
    radius_sm: int = 2
    radius_md: int = 2
    radius_lg: int = 2
    ambient_bg_top: str = ""
    ambient_bg_bottom: str = ""
    ambient_glow_primary: str = ""
    ambient_glow_secondary: str = ""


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

def _theme_from_tokens(tokens: dict[str, str]) -> ThemePalette:
    return ThemePalette(
        name="ambient",
        display_name="Ambient Glass (Modern)",
        is_modern=True,
        is_dynamic=True,
        window_opacity=0.95,
        radius_sm=8,
        radius_md=12,
        radius_lg=16,
        **tokens,
    )


AMBIENT_DEFAULT: ThemePalette = _theme_from_tokens(build_ambient_palette_tokens(None))

THEMES: dict[str, ThemePalette] = {
    CHARCOAL.name: CHARCOAL,
    ALUMINUM.name: ALUMINUM,
    AMBIENT_DEFAULT.name: AMBIENT_DEFAULT,
}

_DYNAMIC_THEME_CACHE: OrderedDict[tuple[str, str, str], ThemePalette] = OrderedDict()
_DYNAMIC_CACHE_LIMIT = 128


def clear_ambient_theme_cache() -> None:
    """Clear all cached artwork-derived dynamic ThemePalette instances."""
    _DYNAMIC_THEME_CACHE.clear()


def build_ambient_theme(
    art_cache_dir: Path | None,
    artwork_hash: str | None,
) -> ThemePalette:
    """Build (or return cached) modern Ambient Glass palette derived from album artwork."""
    if art_cache_dir is None or not artwork_hash:
        return AMBIENT_DEFAULT
    cache_key = ("ambient", str(art_cache_dir), artwork_hash)
    cached = _DYNAMIC_THEME_CACHE.get(cache_key)
    if cached is not None:
        _DYNAMIC_THEME_CACHE.move_to_end(cache_key)
        return cached
    full_path, thumb_path = artwork_paths(art_cache_dir, artwork_hash)
    chosen = thumb_path if thumb_path.exists() else full_path
    scheme = extract_palette_colors_from_image(chosen) if chosen.exists() else None
    if scheme is None:
        return AMBIENT_DEFAULT
    palette = _theme_from_tokens(build_ambient_palette_tokens(scheme))
    _DYNAMIC_THEME_CACHE[cache_key] = palette
    if len(_DYNAMIC_THEME_CACHE) > _DYNAMIC_CACHE_LIMIT:
        _DYNAMIC_THEME_CACHE.popitem(last=False)
    return palette


def build_dynamic_theme(
    mode: str,
    art_cache_dir: Path | None,
    artwork_hash: str | None,
    dynamic_colors: bool = True,
) -> ThemePalette:
    """Build a static or artwork-adapted ThemePalette for ``charcoal``, ``aluminum``, or ``ambient``."""
    norm_mode = mode.lower()
    if norm_mode not in THEMES:
        norm_mode = "charcoal"
    if norm_mode == "ambient":
        return build_ambient_theme(art_cache_dir, artwork_hash)

    base = get_theme(norm_mode)
    if not dynamic_colors or art_cache_dir is None or not artwork_hash:
        return base

    cache_key = (norm_mode, str(art_cache_dir), artwork_hash)
    cached = _DYNAMIC_THEME_CACHE.get(cache_key)
    if cached is not None:
        _DYNAMIC_THEME_CACHE.move_to_end(cache_key)
        return cached

    full_path, thumb_path = artwork_paths(art_cache_dir, artwork_hash)
    chosen = thumb_path if thumb_path.exists() else full_path
    scheme = extract_palette_colors_from_image(chosen) if chosen.exists() else None
    if scheme is None:
        return base

    tokens = (
        build_retro_light_palette_tokens(scheme)
        if norm_mode == "aluminum"
        else build_retro_dark_palette_tokens(scheme)
    )
    palette = ThemePalette(
        name=norm_mode,
        display_name=base.display_name,
        is_modern=False,
        is_dynamic=True,
        window_opacity=1.0,
        radius_sm=2,
        radius_md=2,
        radius_lg=2,
        **tokens,
    )
    _DYNAMIC_THEME_CACHE[cache_key] = palette
    if len(_DYNAMIC_THEME_CACHE) > _DYNAMIC_CACHE_LIMIT:
        _DYNAMIC_THEME_CACHE.popitem(last=False)
    return palette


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


def _build_modern_stylesheet(p: ThemePalette) -> str:
    """Generate frosted translucent modern glass QSS adapted to artwork colors."""
    sans = sans_font_family()
    mono = mono_font_family()
    r_sm = p.radius_sm
    r_md = p.radius_md
    r_lg = p.radius_lg
    chrome_bg = hex_to_rgba_css(p.bg_recessed, 0.64)
    topbar_bg = hex_to_rgba_css(p.bg_chassis, 0.56)
    deck_bg = hex_to_rgba_css(p.bg_recessed, 0.72)
    glass_surface = hex_to_rgba_css(p.bg_surface, 0.56)
    glass_surface_strong = hex_to_rgba_css(p.bg_surface, 0.70)
    glass_hover = hex_to_rgba_css(p.bg_hover, 0.68)
    glass_active = hex_to_rgba_css(p.bg_active, 0.74)
    glass_recessed = hex_to_rgba_css(p.bg_recessed, 0.52)
    glass_menu = hex_to_rgba_css(p.bg_elevated, 0.90)
    glass_border = "rgba(255, 255, 255, 0.09)"
    glass_border_strong = "rgba(255, 255, 255, 0.16)"
    accent_soft = hex_to_rgba_css(p.accent, 0.22)
    accent_soft_hover = hex_to_rgba_css(p.accent, 0.30)
    accent_border = hex_to_rgba_css(p.accent, 0.55)
    row_alt = "rgba(255, 255, 255, 0.025)"
    scroll_handle = "rgba(255, 255, 255, 0.18)"
    scroll_handle_hover = "rgba(255, 255, 255, 0.32)"
    return f"""
* {{
    font-family: "{sans}", sans-serif;
    outline: 0;
}}

QMainWindow {{
    background-color: {p.bg_chassis};
    color: {p.text_primary};
}}

QDialog {{
    background-color: {hex_to_rgba_css(p.bg_chassis, 0.94)};
    color: {p.text_primary};
}}

QWidget#AmbientRoot, QStackedWidget, QWidget#StageCanvas {{
    background-color: transparent;
}}

QWidget {{
    color: {p.text_primary};
    background-color: transparent;
}}

/* ── Translucent Structural Panels ── */
#Sidebar {{
    background-color: {chrome_bg};
    border-right: 1px solid {glass_border};
}}

#TopBar {{
    background-color: {topbar_bg};
    border-bottom: 1px solid {glass_border};
}}

#TransportDeck {{
    background-color: {deck_bg};
    border-top: 1px solid {glass_border_strong};
}}

#QueuePanel {{
    background-color: {chrome_bg};
    border-left: 1px solid {glass_border};
}}

#UpdateBanner {{
    background-color: {accent_soft};
    border-bottom: 1px solid {accent_border};
}}

#CardFrame, #SettingsGroup, #TelemetryCell {{
    background-color: {glass_surface};
    border: 1px solid {glass_border};
    border-radius: {r_md}px;
}}

#SettingsGroup QLabel, #TelemetryCell QLabel {{
    border: none;
    background-color: transparent;
}}

#AlbumCard {{
    background-color: {glass_surface};
    border: 1px solid {glass_border};
    border-radius: {r_md}px;
}}

#AlbumCard:hover {{
    background-color: {glass_hover};
    border: 1px solid {accent_border};
}}

#RecessedPlate {{
    background-color: {glass_recessed};
    border: 1px solid {glass_border};
    border-radius: {r_lg}px;
}}

#RecessedPlate QLabel {{
    border: none;
    background-color: transparent;
}}

/* ── Typography Roles ── */
#BrandWordmark {{
    font-family: "{sans}", sans-serif;
    font-size: 15px;
    font-weight: 700;
    letter-spacing: 2.5px;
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
    letter-spacing: 1.4px;
}}

#ViewTitle {{
    font-size: 17px;
    font-weight: 700;
    color: {p.text_primary};
    letter-spacing: 0.2px;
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

#AlbumCardTitle {{
    font-size: 12px;
    font-weight: 600;
    color: {p.text_primary};
    border: none;
    background-color: transparent;
}}

#AlbumCardArtist {{
    font-size: 11px;
    color: {p.text_secondary};
    border: none;
    background-color: transparent;
}}

#AlbumCardMeta {{
    font-family: "{mono}", monospace;
    font-size: 10px;
    color: {p.text_muted};
    border: none;
    background-color: transparent;
}}

#AlbumCardCodec {{
    font-family: "{mono}", monospace;
    font-size: 9px;
    font-weight: 600;
    color: {p.text_muted};
    border: none;
    background-color: transparent;
}}

#AlbumCardCodec[hires="true"] {{
    color: {p.accent};
}}

#StatusPill {{
    font-family: "{mono}", monospace;
    font-size: 9px;
    font-weight: 700;
    letter-spacing: 1px;
    color: {p.text_secondary};
    background-color: {glass_surface_strong};
    border: 1px solid {glass_border_strong};
    border-radius: 9px;
    padding: 2px 9px;
}}

#StatusPill[state="playing"] {{
    color: {p.accent};
    background-color: {accent_soft};
    border: 1px solid {accent_border};
}}

/* ── Navigation Buttons ── */
QPushButton#NavButton {{
    text-align: left;
    padding: 8px 12px;
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: {r_sm}px;
    color: {p.text_secondary};
    font-size: 12px;
    font-weight: 500;
}}

QPushButton#NavButton:hover {{
    background-color: {glass_surface};
    color: {p.text_primary};
}}

QPushButton#NavButton:checked {{
    background-color: {accent_soft};
    border: 1px solid {accent_border};
    color: {p.text_primary};
    font-weight: 600;
}}

QPushButton#UpdateNavBadge {{
    background-color: {accent_soft};
    border: 1px solid {accent_border};
    border-radius: {r_sm}px;
    color: {p.accent};
    font-family: "{mono}", monospace;
    font-size: 10px;
    font-weight: 600;
    padding: 7px 10px;
    text-align: left;
}}

QPushButton#UpdateNavBadge:hover {{
    background-color: {p.accent};
    color: {p.accent_text};
}}

/* ── Buttons ── */
QPushButton {{
    background-color: {glass_surface};
    border: 1px solid {glass_border_strong};
    border-radius: {r_sm}px;
    padding: 6px 14px;
    color: {p.text_primary};
    font-size: 12px;
    font-weight: 500;
}}

QPushButton:hover {{
    background-color: {glass_hover};
    border-color: {accent_border};
}}

QPushButton:pressed {{
    background-color: {glass_active};
}}

QPushButton:disabled {{
    color: {p.text_muted};
    border-color: {glass_border};
    background-color: {glass_recessed};
}}

QPushButton#AccentButton {{
    background-color: {p.accent};
    border: 1px solid {p.accent};
    border-radius: {r_sm}px;
    color: {p.accent_text};
    font-family: "{mono}", monospace;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.5px;
    padding: 6px 16px;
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
    border-radius: {r_sm}px;
    padding: 4px 9px;
    color: {p.text_secondary};
    font-family: "{mono}", monospace;
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 0.6px;
}}

QPushButton#GhostButton:hover {{
    background-color: {glass_hover};
    border: 1px solid {glass_border};
    color: {p.text_primary};
}}

QPushButton#DangerButton {{
    background-color: transparent;
    border: 1px solid {glass_border_strong};
    border-radius: {r_sm}px;
    color: {p.danger};
    font-family: "{mono}", monospace;
    font-size: 10px;
    font-weight: 600;
    padding: 5px 12px;
}}

QPushButton#DangerButton:hover {{
    border-color: {p.danger};
    background-color: {hex_to_rgba_css(p.danger, 0.16)};
}}

QPushButton#EqPresetButton {{
    background-color: {glass_recessed};
    border: 1px solid {glass_border_strong};
    border-radius: {r_sm}px;
    padding: 5px 13px;
    color: {p.text_secondary};
    font-family: "{mono}", monospace;
    font-size: 11px;
    font-weight: 600;
}}

QPushButton#EqPresetButton:hover {{
    background-color: {glass_hover};
    border-color: {accent_border};
    color: {p.text_primary};
}}

QPushButton#EqPresetButton:checked {{
    background-color: {accent_soft};
    border: 1px solid {p.accent};
    color: {p.accent};
}}

QPushButton#EqPowerButton {{
    background-color: {glass_recessed};
    border: 1px solid {glass_border_strong};
    border-radius: {r_sm}px;
    padding: 5px 14px;
    color: {p.text_muted};
    font-family: "{mono}", monospace;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.8px;
}}

QPushButton#EqPowerButton:hover {{
    background-color: {glass_hover};
    color: {p.text_primary};
}}

QPushButton#EqPowerButton:checked {{
    background-color: {p.accent};
    border: 1px solid {p.accent};
    color: {p.accent_text};
}}

/* ── Inputs ── */
QLineEdit {{
    background-color: {glass_recessed};
    border: 1px solid {glass_border_strong};
    border-radius: 10px;
    padding: 5px 12px;
    color: {p.text_primary};
    font-size: 12px;
    selection-background-color: {p.accent};
    selection-color: {p.accent_text};
}}

QLineEdit:focus {{
    background-color: {glass_surface_strong};
    border: 1px solid {p.accent};
}}

QComboBox {{
    background-color: {glass_recessed};
    border: 1px solid {glass_border_strong};
    border-radius: {r_sm}px;
    padding: 5px 12px;
    color: {p.text_primary};
    font-size: 12px;
    min-width: 160px;
}}

QComboBox:hover {{
    border-color: {accent_border};
}}

QComboBox::drop-down {{
    border: none;
    width: 22px;
}}

QComboBox QAbstractItemView {{
    background-color: {glass_menu};
    border: 1px solid {glass_border_strong};
    border-radius: {r_sm}px;
    selection-background-color: {accent_soft_hover};
    selection-color: {p.text_primary};
}}

QCheckBox {{
    spacing: 8px;
    font-size: 12px;
    color: {p.text_primary};
}}

QCheckBox::indicator {{
    width: 15px;
    height: 15px;
    border: 1px solid {glass_border_strong};
    border-radius: 4px;
    background-color: {glass_recessed};
}}

QCheckBox::indicator:checked {{
    background-color: {p.accent};
    border-color: {p.accent};
}}

/* ── Tables & Lists ── */
QTableWidget, QListWidget {{
    background-color: transparent;
    alternate-background-color: {row_alt};
    border: none;
    gridline-color: {glass_border};
    color: {p.text_primary};
    font-size: 12px;
    selection-background-color: {accent_soft};
    selection-color: {p.text_primary};
}}

QTableWidget::item {{
    padding: 4px 8px;
    border-bottom: 1px solid {glass_border};
}}

QTableWidget::item:selected {{
    background-color: {accent_soft};
    color: {p.text_primary};
    border-top: 1px solid {accent_border};
    border-bottom: 1px solid {accent_border};
}}

QHeaderView::section {{
    background-color: {glass_recessed};
    color: {p.text_muted};
    border: none;
    border-bottom: 1px solid {glass_border_strong};
    border-right: 1px solid {glass_border};
    padding: 6px 10px;
    font-family: "{mono}", monospace;
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 1px;
}}

QHeaderView::section:hover {{
    color: {p.text_primary};
    background-color: {glass_surface};
}}

QListWidget#QueueList, QListWidget#SidebarList, QListWidget#FolderList {{
    background-color: transparent;
    border: none;
}}

QListWidget#SidebarList::item {{
    padding: 6px 12px;
    border-radius: {r_sm}px;
    color: {p.text_secondary};
    font-size: 12px;
}}

QListWidget#SidebarList::item:hover {{
    background-color: {glass_surface};
    color: {p.text_primary};
}}

QListWidget#SidebarList::item:selected {{
    background-color: {accent_soft};
    border: 1px solid {accent_border};
    color: {p.text_primary};
    font-weight: 600;
}}

QListWidget#QueueList::item {{
    padding: 7px 10px;
    border-bottom: 1px solid {glass_border};
    color: {p.text_primary};
}}

QListWidget#QueueList::item:selected {{
    background-color: {accent_soft};
    color: {p.text_primary};
}}

QListWidget#FolderList {{
    background-color: {glass_recessed};
    border: 1px solid {glass_border};
    border-radius: {r_sm}px;
}}

QListWidget#FolderList::item {{
    padding: 6px 10px;
    border-bottom: 1px solid {glass_border};
    font-family: "{mono}", monospace;
    font-size: 11px;
}}

QListWidget#ArtistList {{
    background-color: {hex_to_rgba_css(p.bg_recessed, 0.42)};
    border-right: 1px solid {glass_border};
}}

QListWidget#ArtistList::item {{
    padding: 10px 12px;
    border-bottom: 1px solid {glass_border};
}}

QListWidget#ArtistList::item:selected {{
    background-color: {accent_soft};
    border-left: 2px solid {p.accent};
    color: {p.text_primary};
}}

/* ── Progress Bar ── */
QProgressBar {{
    background-color: {glass_recessed};
    border: 1px solid {glass_border};
    border-radius: 5px;
    height: 10px;
    text-align: center;
    font-family: "{mono}", monospace;
    font-size: 9px;
    color: {p.text_primary};
}}

QProgressBar::chunk {{
    background-color: {p.accent};
    border-radius: 4px;
}}

/* ── Scroll Areas & Bars ── */
QScrollArea {{
    border: none;
    background-color: transparent;
}}

QScrollArea > QWidget > QWidget {{
    background-color: transparent;
}}

QScrollBar:vertical {{
    background-color: transparent;
    width: 7px;
    margin: 2px;
}}

QScrollBar::handle:vertical {{
    background-color: {scroll_handle};
    border-radius: 3px;
    min-height: 28px;
}}

QScrollBar::handle:vertical:hover {{
    background-color: {scroll_handle_hover};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    height: 0;
    background: none;
}}

QScrollBar:horizontal {{
    background-color: transparent;
    height: 7px;
    margin: 2px;
}}

QScrollBar::handle:horizontal {{
    background-color: {scroll_handle};
    border-radius: 3px;
    min-width: 28px;
}}

QScrollBar::handle:horizontal:hover {{
    background-color: {scroll_handle_hover};
}}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    width: 0;
    background: none;
}}

/* ── Menus & Text Edits ── */
QMenu {{
    background-color: {glass_menu};
    border: 1px solid {glass_border_strong};
    border-radius: {r_sm}px;
    padding: 5px 4px;
}}

QMenu::item {{
    padding: 6px 18px;
    border-radius: 5px;
    font-size: 12px;
    color: {p.text_primary};
}}

QMenu::item:selected {{
    background-color: {p.accent};
    color: {p.accent_text};
}}

QMenu::separator {{
    height: 1px;
    background-color: {glass_border};
    margin: 4px 8px;
}}

QTextEdit, QPlainTextEdit {{
    background-color: {glass_recessed};
    border: 1px solid {glass_border};
    border-radius: {r_sm}px;
    padding: 8px;
    font-family: "{mono}", monospace;
    font-size: 11px;
    color: {p.text_primary};
}}

QSplitter::handle {{
    background-color: {glass_border};
}}

QToolTip {{
    background-color: {glass_menu};
    color: {p.text_primary};
    border: 1px solid {glass_border_strong};
    border-radius: 6px;
    padding: 4px 8px;
    font-family: "{mono}", monospace;
    font-size: 10px;
}}

QFrame#HairlineH {{
    background-color: {glass_border};
    max-height: 1px;
    min-height: 1px;
}}

QFrame#HairlineV {{
    background-color: {glass_border};
    max-width: 1px;
    min-width: 1px;
}}
"""


def build_stylesheet(p: ThemePalette) -> str:
    """Generate strict flat industrial QSS for retro themes or glass QSS for modern."""
    if p.is_modern:
        return _build_modern_stylesheet(p)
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

#AlbumCardTitle {{
    font-size: 12px;
    font-weight: 600;
    color: {p.text_primary};
    border: none;
    background-color: transparent;
}}

#AlbumCardArtist {{
    font-size: 11px;
    color: {p.text_secondary};
    border: none;
    background-color: transparent;
}}

#AlbumCardMeta {{
    font-family: "{mono}", monospace;
    font-size: 10px;
    color: {p.text_muted};
    border: none;
    background-color: transparent;
}}

#AlbumCardCodec {{
    font-family: "{mono}", monospace;
    font-size: 9px;
    font-weight: 600;
    color: {p.text_muted};
    border: none;
    background-color: transparent;
}}

#AlbumCardCodec[hires="true"] {{
    color: {p.accent};
}}

#StatusPill {{
    font-family: "{mono}", monospace;
    font-size: 9px;
    font-weight: 700;
    letter-spacing: 1px;
    color: {p.text_secondary};
    background-color: {p.bg_recessed};
    border: 1px solid {p.border_strong};
    border-radius: 2px;
    padding: 2px 8px;
}}

#StatusPill[state="playing"] {{
    color: {p.accent};
    background-color: {p.accent_tint};
    border: 1px solid {p.accent};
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
