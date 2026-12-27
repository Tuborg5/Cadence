"""Generate retro-DAP CADENCE (DAP-01) app icons for Linux, Windows, and macOS.

Outputs into ``cadence/assets/``:
  - cadence.svg       (scalable vector)
  - cadence.png       (512x512 RGBA PNG)
  - cadence_256.png   (256x256 RGBA PNG)
  - cadence.ico       (multi-size Windows icon)
  - cadence.icns      (multi-size macOS icon)
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT / "cadence" / "assets"

# Anodized Charcoal + Signal Orange hardware palette
CHASSIS_BG = (20, 22, 24, 255)      # #141618
RECESSED_BG = (12, 13, 15, 255)     # #0C0D0F
BEZEL_OUTER = (60, 64, 71, 255)     # #3C4047
RING_DARK = (42, 45, 50, 255)       # #2A2D32
RING_MID = (72, 77, 86, 255)        # #484D56
RING_BRIGHT = (154, 157, 163, 255)  # #9A9DA3
TICK_COLOR = (132, 136, 144, 255)   # #848890
ACCENT = (232, 106, 23, 255)        # #E86A17
ACCENT_INNER = (242, 121, 41, 255)  # #F27929
PIN_DARK = (17, 18, 20, 255)        # #111214


def build_svg() -> str:
    """Return crisp scalable SVG matching the raster hardware emblem."""
    return """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512">
  <!-- Matte anodized charcoal chassis -->
  <rect x="24" y="24" width="464" height="464" rx="52" ry="52" fill="#141618" stroke="#3C4047" stroke-width="6"/>
  <!-- Corner precision screw pips -->
  <circle cx="68" cy="68" r="6" fill="#2A2D32"/>
  <circle cx="444" cy="68" r="6" fill="#2A2D32"/>
  <circle cx="68" cy="444" r="6" fill="#2A2D32"/>
  <circle cx="444" cy="444" r="6" fill="#2A2D32"/>
  <!-- Recessed circular platter well -->
  <circle cx="256" cy="256" r="176" fill="#0C0D0F" stroke="#2A2D32" stroke-width="4"/>
  <!-- Fine concentric machined dial grooves -->
  <circle cx="256" cy="256" r="152" fill="none" stroke="#2A2D32" stroke-width="2"/>
  <circle cx="256" cy="256" r="134" fill="none" stroke="#484D56" stroke-width="3"/>
  <circle cx="256" cy="256" r="112" fill="none" stroke="#9A9DA3" stroke-width="4"/>
  <!-- Cardinal calibration ticks (3, 6, 9 o'clock) -->
  <line x1="256" y1="382" x2="256" y2="412" stroke="#848890" stroke-width="6" stroke-linecap="square"/>
  <line x1="100" y1="256" x2="130" y2="256" stroke="#848890" stroke-width="6" stroke-linecap="square"/>
  <line x1="382" y1="256" x2="412" y2="256" stroke="#848890" stroke-width="6" stroke-linecap="square"/>
  <!-- 12 o'clock signal orange index notch -->
  <rect x="248" y="96" width="16" height="36" fill="#E86A17"/>
  <!-- Machined signal orange rotary center cap -->
  <circle cx="256" cy="256" r="66" fill="#E86A17"/>
  <circle cx="256" cy="256" r="54" fill="none" stroke="#F27929" stroke-width="3"/>
  <!-- Dark center spindle pin -->
  <circle cx="256" cy="256" r="18" fill="#111214"/>
</svg>
"""


def render_master_png(size: int = 1024) -> Image.Image:
    """Render supersampled RGBA raster icon matching the SVG geometry."""
    s = size / 512.0
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    def sc(val: float) -> int:
        return int(round(val * s))

    def circle(cx: float, cy: float, r: float, **kwargs: object) -> None:
        bbox = [sc(cx - r), sc(cy - r), sc(cx + r), sc(cy + r)]
        draw.ellipse(bbox, **kwargs)  # type: ignore[arg-type]

    # Outer chamfered anodized chassis
    draw.rounded_rectangle(
        [sc(24), sc(24), sc(488), sc(488)],
        radius=sc(52),
        fill=CHASSIS_BG,
        outline=BEZEL_OUTER,
        width=max(1, sc(6)),
    )

    # Subtle corner chassis fasteners
    for px, py in ((68, 68), (444, 68), (68, 444), (444, 444)):
        circle(px, py, 6, fill=RING_DARK)

    # Recessed circular platter well
    circle(256, 256, 176, fill=RECESSED_BG, outline=RING_DARK, width=max(1, sc(4)))

    # Concentric machined grooves
    circle(256, 256, 152, outline=RING_DARK, width=max(1, sc(2)))
    circle(256, 256, 134, outline=RING_MID, width=max(1, sc(3)))
    circle(256, 256, 112, outline=RING_BRIGHT, width=max(1, sc(4)))

    # Minor angular calibration ticks around outer groove
    for deg in range(0, 360, 30):
        if deg in (0, 90, 180, 270):
            continue
        rad = math.radians(deg)
        x0 = 256 + math.cos(rad) * 140
        y0 = 256 + math.sin(rad) * 140
        x1 = 256 + math.cos(rad) * 154
        y1 = 256 + math.sin(rad) * 154
        draw.line([sc(x0), sc(y0), sc(x1), sc(y1)], fill=RING_MID, width=max(1, sc(3)))

    # Cardinal calibration ticks (3, 6, 9 o'clock)
    tw = max(1, sc(6))
    draw.line([sc(256), sc(382), sc(256), sc(412)], fill=TICK_COLOR, width=tw)
    draw.line([sc(100), sc(256), sc(130), sc(256)], fill=TICK_COLOR, width=tw)
    draw.line([sc(382), sc(256), sc(412), sc(256)], fill=TICK_COLOR, width=tw)

    # 12 o'clock signal orange status notch
    draw.rectangle([sc(248), sc(96), sc(264), sc(132)], fill=ACCENT)

    # Signal orange center cap + crisp center spindle pin
    circle(256, 256, 66, fill=ACCENT)
    circle(256, 256, 54, outline=ACCENT_INNER, width=max(1, sc(3)))
    circle(256, 256, 18, fill=PIN_DARK)

    return img


def main() -> None:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    svg_path = ASSETS_DIR / "cadence.svg"
    svg_path.write_text(build_svg(), encoding="utf-8")

    master = render_master_png(1024)
    png_512 = master.resize((512, 512), Image.Resampling.LANCZOS)
    png_256 = master.resize((256, 256), Image.Resampling.LANCZOS)

    png_512.save(ASSETS_DIR / "cadence.png", format="PNG", optimize=True)
    png_256.save(ASSETS_DIR / "cadence_256.png", format="PNG", optimize=True)

    master.save(
        ASSETS_DIR / "cadence.ico",
        format="ICO",
        sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    master.save(
        ASSETS_DIR / "cadence.icns",
        format="ICNS",
        sizes=[(16, 16), (32, 32), (64, 64), (128, 128), (256, 256), (512, 512)],
    )
    print(f"Generated icons in {ASSETS_DIR}")


if __name__ == "__main__":
    main()
