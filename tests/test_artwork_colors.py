"""Pure-Python unit tests for artwork color extraction and ambient palette generation."""

from __future__ import annotations

import colorsys
import re
import unittest

from cadence.ui.artwork_colors import (
    ArtworkColorScheme,
    build_ambient_palette_tokens,
    build_retro_dark_palette_tokens,
    build_retro_light_palette_tokens,
    contrast_ratio,
    extract_palette_colors_from_pixels,
    hex_to_rgb,
    hex_to_rgba_css,
    relative_luminance,
    rgb_to_hex,
)

_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_RETRO_REQUIRED_KEYS = {
    "bg_chassis",
    "bg_recessed",
    "bg_surface",
    "bg_elevated",
    "bg_hover",
    "bg_active",
    "bg_row_alt",
    "border",
    "border_strong",
    "border_inset",
    "text_primary",
    "text_secondary",
    "text_muted",
    "accent",
    "accent_hover",
    "accent_pressed",
    "accent_tint",
    "accent_text",
    "led_off",
    "danger",
}
_REQUIRED_KEYS = _RETRO_REQUIRED_KEYS | {
    "ambient_bg_top",
    "ambient_bg_bottom",
    "ambient_glow_primary",
    "ambient_glow_secondary",
}


class ArtworkColorTests(unittest.TestCase):
    def _assert_valid_accessible_tokens(
        self,
        tokens: dict[str, str],
        required_keys: set[str] = _REQUIRED_KEYS,
    ) -> None:
        self.assertTrue(required_keys.issubset(tokens.keys()))
        for key, value in tokens.items():
            self.assertRegex(value, _HEX_RE, f"Token {key!r} is not #RRGGBB: {value!r}")

        accent_rgb = hex_to_rgb(tokens["accent"])
        surface_rgb = hex_to_rgb(tokens["bg_surface"])
        accent_text_rgb = hex_to_rgb(tokens["accent_text"])
        self.assertGreaterEqual(contrast_ratio(accent_rgb, surface_rgb), 4.5)
        self.assertGreaterEqual(contrast_ratio(accent_text_rgb, accent_rgb), 4.5)

    def test_default_tokens_are_valid_and_accessible(self) -> None:
        tokens = build_ambient_palette_tokens(None)
        self._assert_valid_accessible_tokens(tokens)

    def test_hex_to_rgba_css_formats_and_clamps(self) -> None:
        self.assertEqual(hex_to_rgba_css("#E86A17", 0.5), "rgba(232, 106, 23, 0.50)")
        self.assertEqual(hex_to_rgba_css("#00ff00", -0.5), "rgba(0, 255, 0, 0.00)")
        self.assertEqual(hex_to_rgba_css("#fff", 1.8), "rgba(255, 255, 255, 1.00)")

    def test_warm_and_cool_covers_produce_distinct_hues(self) -> None:
        warm_pixels = [(230, 88, 34)] * 120 + [(40, 18, 14)] * 80
        cool_pixels = [(32, 146, 224)] * 120 + [(12, 24, 40)] * 80

        warm_scheme = extract_palette_colors_from_pixels(warm_pixels)
        cool_scheme = extract_palette_colors_from_pixels(cool_pixels)

        warm_h = colorsys.rgb_to_hls(*(c / 255.0 for c in warm_scheme.accent_rgb))[0]
        cool_h = colorsys.rgb_to_hls(*(c / 255.0 for c in cool_scheme.accent_rgb))[0]

        # Warm orange/red hue should stay near 0/1; cool blue near ~0.55–0.65.
        self.assertTrue(warm_h < 0.14 or warm_h > 0.90, f"Unexpected warm hue: {warm_h}")
        self.assertTrue(0.48 <= cool_h <= 0.68, f"Unexpected cool hue: {cool_h}")

        self._assert_valid_accessible_tokens(build_ambient_palette_tokens(warm_scheme))
        self._assert_valid_accessible_tokens(build_ambient_palette_tokens(cool_scheme))

    def test_monochrome_and_extreme_covers_fall_back_safely(self) -> None:
        cases = [
            [],
            [(0, 0, 0)] * 100,
            [(255, 255, 255)] * 100,
            [(128, 128, 128)] * 100,
            [(250, 240, 80)] * 100,  # very bright yellow
            [(28, 12, 82)] * 100,  # deep dark violet
        ]
        for pixels in cases:
            scheme = extract_palette_colors_from_pixels(pixels)
            tokens = build_ambient_palette_tokens(scheme)
            self._assert_valid_accessible_tokens(tokens)

    def test_rgb_hex_roundtrip(self) -> None:
        sample = ArtworkColorScheme(
            primary_rgb=(18, 42, 66),
            secondary_rgb=(36, 22, 58),
            accent_rgb=(240, 120, 64),
        )
        for rgb in (sample.primary_rgb, sample.secondary_rgb, sample.accent_rgb):
            self.assertEqual(hex_to_rgb(rgb_to_hex(rgb)), rgb)

    def test_retro_dark_and_light_palettes_accessible_and_distinct(self) -> None:
        cases = [
            [(230, 88, 34)] * 120 + [(40, 18, 14)] * 80,  # warm orange/red
            [(32, 146, 224)] * 120 + [(12, 24, 40)] * 80,  # cool blue
            [(128, 128, 128)] * 100,  # monochrome
            [(250, 240, 80)] * 100,  # bright yellow
            [(28, 12, 82)] * 100,  # deep dark violet
        ]
        dark_accents: list[str] = []
        light_accents: list[str] = []
        for pixels in cases:
            scheme = extract_palette_colors_from_pixels(pixels)
            dark_tokens = build_retro_dark_palette_tokens(scheme)
            light_tokens = build_retro_light_palette_tokens(scheme)

            self._assert_valid_accessible_tokens(dark_tokens, _RETRO_REQUIRED_KEYS)
            self._assert_valid_accessible_tokens(light_tokens, _RETRO_REQUIRED_KEYS)

            self.assertLess(relative_luminance(hex_to_rgb(dark_tokens["bg_chassis"])), 0.08)
            self.assertGreater(relative_luminance(hex_to_rgb(light_tokens["bg_chassis"])), 0.60)
            dark_accents.append(dark_tokens["accent"])
            light_accents.append(light_tokens["accent"])

        # Warm vs cool covers produce distinct accents on both dark and light retro palettes.
        self.assertNotEqual(dark_accents[0], dark_accents[1])
        self.assertNotEqual(light_accents[0], light_accents[1])
