"""Pure-Python artwork color extraction and accessible ambient palette generator."""

from __future__ import annotations

import colorsys
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

RGB = tuple[int, int, int]

_HUE_BINS = 18
_DEFAULT_PRIMARY: RGB = (18, 22, 34)
_DEFAULT_SECONDARY: RGB = (28, 34, 54)
_DEFAULT_ACCENT: RGB = (114, 156, 255)
_MONO_ACCENT: RGB = (124, 168, 255)


@dataclass(frozen=True, slots=True)
class ArtworkColorScheme:
    """Extracted dominant, secondary, and vibrant accent colors for ambient theming."""

    primary_rgb: RGB
    secondary_rgb: RGB
    accent_rgb: RGB


def _clamp_byte(value: float) -> int:
    return max(0, min(255, int(round(value))))


def _clamp_unit(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def rgb_to_hex(rgb: RGB) -> str:
    """Convert an ``(r, g, b)`` tuple (0–255) to an uppercase ``#RRGGBB`` hex string."""
    return f"#{_clamp_byte(rgb[0]):02X}{_clamp_byte(rgb[1]):02X}{_clamp_byte(rgb[2]):02X}"


def hex_to_rgb(hex_color: str) -> RGB:
    """Parse a ``#RRGGBB`` (or ``#RGB``) color string into an ``(r, g, b)`` tuple."""
    clean = hex_color.strip().lstrip("#")
    if len(clean) == 3:
        clean = "".join(ch * 2 for ch in clean)
    if len(clean) != 6:
        raise ValueError(f"Expected #RRGGBB hex color, got {hex_color!r}")
    return (int(clean[0:2], 16), int(clean[2:4], 16), int(clean[4:6], 16))


def hex_to_rgba_css(hex_color: str, alpha: float) -> str:
    """Convert a ``#RRGGBB`` hex color and alpha (0.0–1.0) to a QSS ``rgba()`` string."""
    r, g, b = hex_to_rgb(hex_color)
    a = _clamp_unit(alpha)
    return f"rgba({r}, {g}, {b}, {a:.2f})"


def _srgb_channel_to_linear(channel: int) -> float:
    s = _clamp_unit(channel / 255.0)
    if s <= 0.04045:
        return s / 12.92
    return ((s + 0.055) / 1.055) ** 2.4


def relative_luminance(rgb: RGB) -> float:
    """Compute WCAG 2.1 relative luminance for an sRGB color tuple."""
    r = _srgb_channel_to_linear(rgb[0])
    g = _srgb_channel_to_linear(rgb[1])
    b = _srgb_channel_to_linear(rgb[2])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(rgb1: RGB, rgb2: RGB) -> float:
    """Compute WCAG 2.1 contrast ratio between two sRGB colors."""
    l1 = relative_luminance(rgb1)
    l2 = relative_luminance(rgb2)
    lighter = max(l1, l2)
    darker = min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def _hsl_to_rgb(h: float, s: float, lightness: float) -> RGB:
    r, g, b = colorsys.hls_to_rgb(h % 1.0, _clamp_unit(lightness), _clamp_unit(s))
    return (_clamp_byte(r * 255.0), _clamp_byte(g * 255.0), _clamp_byte(b * 255.0))


def _rgb_to_hsl(rgb: RGB) -> tuple[float, float, float]:
    h, lightness, s = colorsys.rgb_to_hls(
        _clamp_unit(rgb[0] / 255.0),
        _clamp_unit(rgb[1] / 255.0),
        _clamp_unit(rgb[2] / 255.0),
    )
    return (h % 1.0, _clamp_unit(s), _clamp_unit(lightness))


def _hue_distance(h1: float, h2: float) -> float:
    diff = abs((h1 % 1.0) - (h2 % 1.0))
    return min(diff, 1.0 - diff)


def _ensure_min_contrast(fg_rgb: RGB, bg_rgb: RGB, min_ratio: float = 4.5) -> RGB:
    """Lift foreground HSL lightness smoothly until WCAG contrast against *bg_rgb* is met."""
    if contrast_ratio(fg_rgb, bg_rgb) >= min_ratio:
        return fg_rgb
    h, s, lightness = _rgb_to_hsl(fg_rgb)
    for _ in range(24):
        if contrast_ratio(_hsl_to_rgb(h, s, lightness), bg_rgb) >= min_ratio:
            break
        if lightness >= 0.94:
            break
        lightness = min(0.94, lightness + 0.025)
    return _hsl_to_rgb(h, s, lightness)


def _ensure_min_contrast_dark_fg(fg_rgb: RGB, bg_rgb: RGB, min_ratio: float = 4.5) -> RGB:
    """Lower foreground HSL lightness smoothly until WCAG contrast against light *bg_rgb* is met."""
    if contrast_ratio(fg_rgb, bg_rgb) >= min_ratio:
        return fg_rgb
    h, s, lightness = _rgb_to_hsl(fg_rgb)
    for _ in range(28):
        if contrast_ratio(_hsl_to_rgb(h, s, lightness), bg_rgb) >= min_ratio:
            break
        if lightness <= 0.12:
            break
        lightness = max(0.12, lightness - 0.025)
    return _hsl_to_rgb(h, s, lightness)


def extract_palette_colors_from_pixels(pixels: Sequence[RGB]) -> ArtworkColorScheme:
    """Extract harmonious dark-chassis primary, secondary, and vibrant accent colors.

    Groups pixels into 18 hue buckets plus achromatic tracking so saturated cover
    features drive the accent while avoiding muddy or unreadable extremes.
    """
    if not pixels:
        return ArtworkColorScheme(
            primary_rgb=_DEFAULT_PRIMARY,
            secondary_rgb=_DEFAULT_SECONDARY,
            accent_rgb=_DEFAULT_ACCENT,
        )

    counts = [0] * _HUE_BINS
    sum_r = [0.0] * _HUE_BINS
    sum_g = [0.0] * _HUE_BINS
    sum_b = [0.0] * _HUE_BINS
    sum_s = [0.0] * _HUE_BINS
    sum_l = [0.0] * _HUE_BINS
    chromatic_total = 0

    for px in pixels:
        r, g, b = _clamp_byte(px[0]), _clamp_byte(px[1]), _clamp_byte(px[2])
        h, s, lightness = _rgb_to_hsl((r, g, b))
        # Ignore near-black, near-white, and desaturated noise when binning hues.
        if s < 0.14 or lightness < 0.07 or lightness > 0.94:
            continue
        bucket = min(_HUE_BINS - 1, int(h * _HUE_BINS))
        counts[bucket] += 1
        sum_r[bucket] += r
        sum_g[bucket] += g
        sum_b[bucket] += b
        sum_s[bucket] += s
        sum_l[bucket] += lightness
        chromatic_total += 1

    if chromatic_total < max(4, len(pixels) // 40):
        # Monochrome or very low-saturation artwork: refined cool-slate glass scheme.
        return ArtworkColorScheme(
            primary_rgb=(20, 23, 30),
            secondary_rgb=(32, 38, 50),
            accent_rgb=_MONO_ACCENT,
        )

    accent_scores: list[tuple[float, int]] = []
    bucket_hues: list[float] = [0.0] * _HUE_BINS
    bucket_sats: list[float] = [0.0] * _HUE_BINS
    for idx in range(_HUE_BINS):
        cnt = counts[idx]
        if cnt == 0:
            continue
        avg_r = sum_r[idx] / cnt
        avg_g = sum_g[idx] / cnt
        avg_b = sum_b[idx] / cnt
        avg_h, _avg_s_hsl, _avg_l_hsl = _rgb_to_hsl((_clamp_byte(avg_r), _clamp_byte(avg_g), _clamp_byte(avg_b)))
        avg_s = sum_s[idx] / cnt
        avg_l = sum_l[idx] / cnt
        # Favor vibrant mid-lightness colors with reasonable visual presence.
        light_weight = max(0.25, 1.0 - abs(avg_l - 0.52) * 1.6)
        score = (cnt ** 0.45) * (avg_s ** 1.6) * light_weight
        accent_scores.append((score, idx))
        bucket_hues[idx] = avg_h
        bucket_sats[idx] = avg_s

    accent_scores.sort(reverse=True)
    accent_idx = accent_scores[0][1]
    accent_h = bucket_hues[accent_idx]
    accent_s = max(0.55, min(0.85, bucket_sats[accent_idx] * 1.05))
    accent_l_raw = sum_l[accent_idx] / counts[accent_idx]
    accent_l = max(0.58, min(0.70, accent_l_raw if 0.58 <= accent_l_raw <= 0.70 else 0.64))
    accent_rgb = _hsl_to_rgb(accent_h, accent_s, accent_l)

    # Primary base hue comes from the most populous chromatic bucket.
    primary_idx = max(range(_HUE_BINS), key=lambda i: counts[i])
    primary_h = bucket_hues[primary_idx]
    primary_s = max(0.16, min(0.38, bucket_sats[primary_idx] * 0.58))
    primary_rgb = _hsl_to_rgb(primary_h, primary_s, 0.10)

    # Secondary glow hue prefers a distinct bucket (>= 35 deg separation).
    min_sep = 35.0 / 360.0
    secondary_h: float | None = None
    secondary_s = 0.28
    for idx in sorted(range(_HUE_BINS), key=lambda i: counts[i], reverse=True):
        if counts[idx] == 0:
            break
        if _hue_distance(bucket_hues[idx], primary_h) >= min_sep:
            secondary_h = bucket_hues[idx]
            secondary_s = max(0.20, min(0.44, bucket_sats[idx] * 0.62))
            break
    if secondary_h is None:
        secondary_h = (primary_h + 32.0 / 360.0) % 1.0
        secondary_s = max(0.20, min(0.44, primary_s + 0.06))
    secondary_rgb = _hsl_to_rgb(secondary_h, secondary_s, 0.15)

    return ArtworkColorScheme(
        primary_rgb=primary_rgb,
        secondary_rgb=secondary_rgb,
        accent_rgb=accent_rgb,
    )


def extract_palette_colors_from_image(image_path: Path) -> ArtworkColorScheme | None:
    """Open *image_path* via Pillow, downsample to 48×48, and extract ambient colors."""
    if not image_path.exists():
        return None
    try:
        from PIL import Image, UnidentifiedImageError

        with Image.open(image_path) as img:
            rgb_img = img.convert("RGB").resize((48, 48), Image.Resampling.BILINEAR)
            raw_pixels = list(rgb_img.getdata())
        pixels: list[RGB] = [(int(p[0]), int(p[1]), int(p[2])) for p in raw_pixels]
        return extract_palette_colors_from_pixels(pixels)
    except (ImportError, UnidentifiedImageError, OSError, ValueError, TypeError) as exc:
        logger.debug("Could not extract artwork palette from %s: %s", image_path, exc)
        return None


def build_ambient_palette_tokens(scheme: ArtworkColorScheme | None = None) -> dict[str, str]:
    """Derive a complete set of ``#RRGGBB`` ThemePalette color tokens from *scheme*."""
    resolved = scheme or ArtworkColorScheme(
        primary_rgb=_DEFAULT_PRIMARY,
        secondary_rgb=_DEFAULT_SECONDARY,
        accent_rgb=_DEFAULT_ACCENT,
    )

    p_h, p_s, _p_l = _rgb_to_hsl(resolved.primary_rgb)
    s_h, s_s, _s_l = _rgb_to_hsl(resolved.secondary_rgb)
    a_h, a_s, a_l = _rgb_to_hsl(resolved.accent_rgb)

    base_s = max(0.16, min(0.38, p_s))
    sec_s = max(0.20, min(0.44, s_s))

    bg_chassis_rgb = _hsl_to_rgb(p_h, base_s, 0.08)
    bg_recessed_rgb = _hsl_to_rgb(p_h, base_s, 0.06)
    bg_surface_rgb = _hsl_to_rgb(p_h, base_s * 0.92, 0.12)
    bg_elevated_rgb = _hsl_to_rgb(p_h, base_s * 0.85, 0.16)
    bg_hover_rgb = _hsl_to_rgb(p_h, base_s * 0.80, 0.20)
    bg_active_rgb = _hsl_to_rgb(p_h, base_s * 0.95, 0.10)
    bg_row_alt_rgb = _hsl_to_rgb(p_h, base_s * 0.90, 0.095)

    border_rgb = _hsl_to_rgb(p_h, base_s * 0.55, 0.24)
    border_strong_rgb = _hsl_to_rgb(p_h, base_s * 0.50, 0.34)
    border_inset_rgb = _hsl_to_rgb(p_h, base_s, 0.04)

    text_primary_rgb = _hsl_to_rgb(p_h, 0.08, 0.95)
    text_secondary_rgb = _hsl_to_rgb(p_h, 0.10, 0.72)
    text_muted_rgb = _hsl_to_rgb(p_h, 0.10, 0.54)

    accent_s = max(0.50, min(0.86, a_s))
    accent_base_rgb = _hsl_to_rgb(a_h, accent_s, max(0.56, min(0.72, a_l)))
    accent_rgb = _ensure_min_contrast(accent_base_rgb, bg_surface_rgb, min_ratio=4.5)
    final_ah, final_as, final_al = _rgb_to_hsl(accent_rgb)

    accent_hover_rgb = _hsl_to_rgb(final_ah, final_as, min(0.82, final_al + 0.07))
    accent_pressed_rgb = _hsl_to_rgb(final_ah, final_as, max(0.42, final_al - 0.09))
    accent_tint_rgb = _hsl_to_rgb(final_ah, min(0.55, final_as * 0.72), 0.18)

    dark_ink: RGB = (13, 16, 23)
    light_ink: RGB = (255, 255, 255)
    accent_text_rgb = (
        dark_ink if contrast_ratio(dark_ink, accent_rgb) >= contrast_ratio(light_ink, accent_rgb) else light_ink
    )

    led_off_rgb = _hsl_to_rgb(p_h, base_s * 0.45, 0.25)
    ambient_bg_top_rgb = _hsl_to_rgb(p_h, base_s, 0.11)
    ambient_bg_bottom_rgb = _hsl_to_rgb(s_h, sec_s * 0.85, 0.055)
    ambient_glow_primary_rgb = _hsl_to_rgb(final_ah, min(0.68, final_as * 0.85), 0.34)
    ambient_glow_secondary_rgb = _hsl_to_rgb(s_h, min(0.60, sec_s * 1.15), 0.28)

    return {
        "bg_chassis": rgb_to_hex(bg_chassis_rgb),
        "bg_recessed": rgb_to_hex(bg_recessed_rgb),
        "bg_surface": rgb_to_hex(bg_surface_rgb),
        "bg_elevated": rgb_to_hex(bg_elevated_rgb),
        "bg_hover": rgb_to_hex(bg_hover_rgb),
        "bg_active": rgb_to_hex(bg_active_rgb),
        "bg_row_alt": rgb_to_hex(bg_row_alt_rgb),
        "border": rgb_to_hex(border_rgb),
        "border_strong": rgb_to_hex(border_strong_rgb),
        "border_inset": rgb_to_hex(border_inset_rgb),
        "text_primary": rgb_to_hex(text_primary_rgb),
        "text_secondary": rgb_to_hex(text_secondary_rgb),
        "text_muted": rgb_to_hex(text_muted_rgb),
        "accent": rgb_to_hex(accent_rgb),
        "accent_hover": rgb_to_hex(accent_hover_rgb),
        "accent_pressed": rgb_to_hex(accent_pressed_rgb),
        "accent_tint": rgb_to_hex(accent_tint_rgb),
        "accent_text": rgb_to_hex(accent_text_rgb),
        "led_off": rgb_to_hex(led_off_rgb),
        "danger": "#E05A5A",
        "ambient_bg_top": rgb_to_hex(ambient_bg_top_rgb),
        "ambient_bg_bottom": rgb_to_hex(ambient_bg_bottom_rgb),
        "ambient_glow_primary": rgb_to_hex(ambient_glow_primary_rgb),
        "ambient_glow_secondary": rgb_to_hex(ambient_glow_secondary_rgb),
    }


def build_retro_dark_palette_tokens(scheme: ArtworkColorScheme) -> dict[str, str]:
    """Derive matte Anodized Charcoal tokens subtly tinted by *scheme* artwork colors."""
    p_h, p_s, _p_l = _rgb_to_hsl(scheme.primary_rgb)
    a_h, a_s, a_l = _rgb_to_hsl(scheme.accent_rgb)

    chassis_s = max(0.06, min(0.17, p_s))

    bg_chassis_rgb = _hsl_to_rgb(p_h, chassis_s, 0.072)
    bg_recessed_rgb = _hsl_to_rgb(p_h, chassis_s, 0.052)
    bg_surface_rgb = _hsl_to_rgb(p_h, chassis_s, 0.105)
    bg_elevated_rgb = _hsl_to_rgb(p_h, chassis_s, 0.135)
    bg_hover_rgb = _hsl_to_rgb(p_h, chassis_s, 0.165)
    bg_active_rgb = _hsl_to_rgb(p_h, chassis_s, 0.090)
    bg_row_alt_rgb = _hsl_to_rgb(p_h, chassis_s, 0.088)

    border_rgb = _hsl_to_rgb(p_h, chassis_s * 0.85, 0.19)
    border_strong_rgb = _hsl_to_rgb(p_h, chassis_s * 0.80, 0.26)
    border_inset_rgb = _hsl_to_rgb(p_h, chassis_s, 0.032)

    text_primary_rgb = _hsl_to_rgb(p_h, min(0.05, chassis_s * 0.35), 0.92)
    text_secondary_rgb = _hsl_to_rgb(p_h, min(0.06, chassis_s * 0.45), 0.63)
    text_muted_rgb = _hsl_to_rgb(p_h, min(0.06, chassis_s * 0.45), 0.43)

    accent_s = max(0.62, min(0.88, a_s))
    accent_base_rgb = _hsl_to_rgb(a_h, accent_s, max(0.54, min(0.66, a_l)))
    accent_rgb = _ensure_min_contrast(accent_base_rgb, bg_surface_rgb, min_ratio=4.5)
    final_ah, final_as, final_al = _rgb_to_hsl(accent_rgb)

    accent_hover_rgb = _hsl_to_rgb(final_ah, final_as, min(0.80, final_al + 0.06))
    accent_pressed_rgb = _hsl_to_rgb(final_ah, final_as, max(0.38, final_al - 0.09))
    accent_tint_rgb = _hsl_to_rgb(final_ah, min(0.50, final_as * 0.68), 0.14)

    dark_ink: RGB = (13, 16, 23)
    light_ink: RGB = (255, 255, 255)
    accent_text_rgb = (
        dark_ink if contrast_ratio(dark_ink, accent_rgb) >= contrast_ratio(light_ink, accent_rgb) else light_ink
    )

    led_off_rgb = _hsl_to_rgb(p_h, chassis_s * 0.70, 0.20)

    return {
        "bg_chassis": rgb_to_hex(bg_chassis_rgb),
        "bg_recessed": rgb_to_hex(bg_recessed_rgb),
        "bg_surface": rgb_to_hex(bg_surface_rgb),
        "bg_elevated": rgb_to_hex(bg_elevated_rgb),
        "bg_hover": rgb_to_hex(bg_hover_rgb),
        "bg_active": rgb_to_hex(bg_active_rgb),
        "bg_row_alt": rgb_to_hex(bg_row_alt_rgb),
        "border": rgb_to_hex(border_rgb),
        "border_strong": rgb_to_hex(border_strong_rgb),
        "border_inset": rgb_to_hex(border_inset_rgb),
        "text_primary": rgb_to_hex(text_primary_rgb),
        "text_secondary": rgb_to_hex(text_secondary_rgb),
        "text_muted": rgb_to_hex(text_muted_rgb),
        "accent": rgb_to_hex(accent_rgb),
        "accent_hover": rgb_to_hex(accent_hover_rgb),
        "accent_pressed": rgb_to_hex(accent_pressed_rgb),
        "accent_tint": rgb_to_hex(accent_tint_rgb),
        "accent_text": rgb_to_hex(accent_text_rgb),
        "led_off": rgb_to_hex(led_off_rgb),
        "danger": "#D44D3E",
    }


def build_retro_light_palette_tokens(scheme: ArtworkColorScheme) -> dict[str, str]:
    """Derive crisp Brushed Aluminum tokens delicately tinted by *scheme* artwork colors."""
    p_h, p_s, _p_l = _rgb_to_hsl(scheme.primary_rgb)
    a_h, a_s, _a_l = _rgb_to_hsl(scheme.accent_rgb)

    chassis_s = max(0.05, min(0.13, p_s * 0.72))

    bg_chassis_rgb = _hsl_to_rgb(p_h, chassis_s, 0.895)
    bg_recessed_rgb = _hsl_to_rgb(p_h, chassis_s, 0.845)
    bg_surface_rgb = _hsl_to_rgb(p_h, chassis_s, 0.935)
    bg_elevated_rgb = _hsl_to_rgb(p_h, chassis_s, 0.962)
    bg_hover_rgb = _hsl_to_rgb(p_h, chassis_s, 0.990)
    bg_active_rgb = _hsl_to_rgb(p_h, chassis_s, 0.855)
    bg_row_alt_rgb = _hsl_to_rgb(p_h, chassis_s, 0.868)

    border_rgb = _hsl_to_rgb(p_h, chassis_s * 0.85, 0.715)
    border_strong_rgb = _hsl_to_rgb(p_h, chassis_s * 0.80, 0.565)
    border_inset_rgb = _hsl_to_rgb(p_h, chassis_s, 0.765)

    text_primary_rgb = _hsl_to_rgb(p_h, min(0.06, chassis_s * 0.50), 0.10)
    text_secondary_rgb = _hsl_to_rgb(p_h, min(0.08, chassis_s * 0.65), 0.33)
    text_muted_rgb = _hsl_to_rgb(p_h, min(0.08, chassis_s * 0.65), 0.47)

    accent_s = max(0.64, min(0.88, a_s))
    accent_base_rgb = _hsl_to_rgb(a_h, accent_s, 0.42)
    accent_rgb = _ensure_min_contrast_dark_fg(accent_base_rgb, bg_surface_rgb, min_ratio=4.5)
    final_ah, final_as, final_al = _rgb_to_hsl(accent_rgb)

    accent_hover_rgb = _hsl_to_rgb(final_ah, final_as, min(0.55, final_al + 0.05))
    accent_pressed_rgb = _hsl_to_rgb(final_ah, final_as, max(0.22, final_al - 0.06))
    accent_tint_rgb = _hsl_to_rgb(final_ah, min(0.45, final_as * 0.58), 0.89)

    dark_ink: RGB = (23, 24, 26)
    light_ink: RGB = (255, 255, 255)
    accent_text_rgb = (
        light_ink if contrast_ratio(light_ink, accent_rgb) >= contrast_ratio(dark_ink, accent_rgb) else dark_ink
    )

    led_off_rgb = _hsl_to_rgb(p_h, chassis_s * 0.75, 0.69)

    return {
        "bg_chassis": rgb_to_hex(bg_chassis_rgb),
        "bg_recessed": rgb_to_hex(bg_recessed_rgb),
        "bg_surface": rgb_to_hex(bg_surface_rgb),
        "bg_elevated": rgb_to_hex(bg_elevated_rgb),
        "bg_hover": rgb_to_hex(bg_hover_rgb),
        "bg_active": rgb_to_hex(bg_active_rgb),
        "bg_row_alt": rgb_to_hex(bg_row_alt_rgb),
        "border": rgb_to_hex(border_rgb),
        "border_strong": rgb_to_hex(border_strong_rgb),
        "border_inset": rgb_to_hex(border_inset_rgb),
        "text_primary": rgb_to_hex(text_primary_rgb),
        "text_secondary": rgb_to_hex(text_secondary_rgb),
        "text_muted": rgb_to_hex(text_muted_rgb),
        "accent": rgb_to_hex(accent_rgb),
        "accent_hover": rgb_to_hex(accent_hover_rgb),
        "accent_pressed": rgb_to_hex(accent_pressed_rgb),
        "accent_tint": rgb_to_hex(accent_tint_rgb),
        "accent_text": rgb_to_hex(accent_text_rgb),
        "led_off": rgb_to_hex(led_off_rgb),
        "danger": "#BD3B2D",
    }
