"""10-band graphic equalizer DSP constants, presets, mpv filter builder, and curve math."""

from __future__ import annotations

import json
import math
from collections.abc import Sequence

EQ_BAND_FREQUENCIES: tuple[int, ...] = (31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)
EQ_BAND_LABELS: tuple[str, ...] = ("31", "62", "125", "250", "500", "1k", "2k", "4k", "8k", "16k")
EQ_MIN_DB: float = -12.0
EQ_MAX_DB: float = 12.0
EQ_BAND_Q: float = 1.414
EQ_PRESET_CUSTOM: str = "Custom"

EQ_PRESETS: dict[str, tuple[float, ...]] = {
    "Flat": (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
    "BassBoost": (6.5, 5.5, 4.0, 2.0, 0.0, 0.0, 0.0, 0.5, 1.0, 1.0),
    "Vocals": (-2.5, -2.0, -1.0, 1.0, 3.0, 4.5, 4.0, 2.5, 0.5, -1.0),
    "V shape": (5.5, 4.5, 2.5, 0.0, -2.5, -3.0, -1.5, 1.5, 4.0, 5.5),
    "Vinyl": (1.5, 2.5, 2.0, 1.5, 0.5, 0.0, -0.5, -1.5, -3.0, -4.5),
}

EQ_PRESET_NAMES: tuple[str, ...] = tuple(EQ_PRESETS.keys())


def normalize_eq_bands(bands: Sequence[float]) -> list[float]:
    """Return exactly 10 finite gain values clamped to ``[EQ_MIN_DB, EQ_MAX_DB]``."""
    count = len(EQ_BAND_FREQUENCIES)
    result: list[float] = []
    for idx in range(count):
        if idx < len(bands):
            raw = bands[idx]
            try:
                val = float(raw)
            except (TypeError, ValueError):
                val = 0.0
            if not math.isfinite(val):
                val = 0.0
        else:
            val = 0.0
        clamped = max(EQ_MIN_DB, min(EQ_MAX_DB, val))
        rounded = round(clamped, 1)
        result.append(0.0 if rounded == 0.0 else rounded)
    return result


def parse_eq_bands(raw: str | None) -> list[float]:
    """Parse a JSON-encoded list of band gains, defaulting to flat on invalid input."""
    if not raw:
        return [0.0] * len(EQ_BAND_FREQUENCIES)
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return [0.0] * len(EQ_BAND_FREQUENCIES)
    if not isinstance(parsed, list):
        return [0.0] * len(EQ_BAND_FREQUENCIES)
    return normalize_eq_bands(parsed)


def serialize_eq_bands(bands: Sequence[float]) -> str:
    """Serialize normalized band gains to JSON for SQLite settings storage."""
    return json.dumps(normalize_eq_bands(bands))


def is_eq_flat(bands: Sequence[float]) -> bool:
    """Return True when all 10 normalized bands are within 0.05 dB of zero."""
    return all(abs(g) < 0.05 for g in normalize_eq_bands(bands))


def detect_eq_preset(bands: Sequence[float]) -> str:
    """Match normalized band gains against built-in presets or return ``Custom``."""
    norm = normalize_eq_bands(bands)
    for name, preset_vals in EQ_PRESETS.items():
        if all(abs(a - b) < 0.05 for a, b in zip(norm, preset_vals)):
            return name
    return EQ_PRESET_CUSTOM


def build_mpv_eq_filter(enabled: bool, bands: Sequence[float]) -> str:
    """Build an mpv ``af`` lavfi equalizer filter string, or ``""`` for bypass."""
    if not enabled:
        return ""
    norm = normalize_eq_bands(bands)
    if is_eq_flat(norm):
        return ""
    stages = [
        f"equalizer=f={freq}:t=q:w={EQ_BAND_Q:.3f}:g={gain:.1f}"
        for freq, gain in zip(EQ_BAND_FREQUENCIES, norm)
        if abs(gain) >= 0.05
    ]
    if not stages:
        return ""
    chain = ",".join(stages)
    return f"@cadence_eq:lavfi=[{chain}]"


def _peaking_biquad_coeffs(
    center_hz: float,
    gain_db: float,
    q: float,
    sample_rate: float,
) -> tuple[float, float, float, float, float]:
    """Compute normalized RBJ Audio EQ Cookbook peaking EQ biquad coefficients."""
    amp = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * center_hz / sample_rate
    cos_w0 = math.cos(w0)
    sin_w0 = math.sin(w0)
    alpha = sin_w0 / (2.0 * q)

    b0 = 1.0 + alpha * amp
    b1 = -2.0 * cos_w0
    b2 = 1.0 - alpha * amp
    a0 = 1.0 + alpha / amp
    a1 = -2.0 * cos_w0
    a2 = 1.0 - alpha / amp
    return (b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0)


def evaluate_eq_response_db(
    bands: Sequence[float],
    frequencies_hz: Sequence[float],
    sample_rate: float = 96000.0,
) -> list[float]:
    """Evaluate cascaded 10-band peaking-EQ magnitude response (dB) at *frequencies_hz*."""
    if not frequencies_hz:
        return []
    norm = normalize_eq_bands(bands)
    if is_eq_flat(norm):
        return [0.0] * len(frequencies_hz)

    sr = max(48000.0, float(sample_rate))
    nyquist = sr * 0.499
    active_filters: list[tuple[float, float, float, float, float]] = []
    for freq, gain in zip(EQ_BAND_FREQUENCIES, norm):
        if abs(gain) < 0.05 or freq >= nyquist:
            continue
        active_filters.append(_peaking_biquad_coeffs(float(freq), gain, EQ_BAND_Q, sr))

    if not active_filters:
        return [0.0] * len(frequencies_hz)

    out: list[float] = []
    two_pi_over_sr = (2.0 * math.pi) / sr
    for f in frequencies_hz:
        w = max(0.0, min(math.pi, float(f) * two_pi_over_sr))
        cos_w = math.cos(w)
        sin_w = math.sin(w)
        cos_2w = math.cos(2.0 * w)
        sin_2w = math.sin(2.0 * w)
        total_db = 0.0
        for b0, b1, b2, a1, a2 in active_filters:
            num_re = b0 + b1 * cos_w + b2 * cos_2w
            num_im = -(b1 * sin_w + b2 * sin_2w)
            den_re = 1.0 + a1 * cos_w + a2 * cos_2w
            den_im = -(a1 * sin_w + a2 * sin_2w)
            num_sq = num_re * num_re + num_im * num_im
            den_sq = den_re * den_re + den_im * den_im
            if den_sq > 0.0 and num_sq > 0.0:
                total_db += 10.0 * math.log10(num_sq / den_sq)
        out.append(total_db)
    return out
