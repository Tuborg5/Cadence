<div align="center">

<img src="cadence/assets/cadence.svg" alt="CADENCE Logo" width="88" height="88" />

# CADENCE

**`DAP-01` — Hi-Res Retro-DAP Desktop Music Player**

Lightweight native desktop audio player inspired by precision Digital Audio Players<br/>
*(Sony Walkman WM1 · Astell&Kern · Braun / Dieter Rams minimalism)*

[![Latest Release](https://img.shields.io/github/v/release/Tuborg5/Cadence?style=flat-square&color=E85D2A&label=release)](https://github.com/Tuborg5/Cadence/releases/latest)
[![License: MIT](https://img.shields.io/github/license/Tuborg5/Cadence?style=flat-square&color=3A3A3C)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)](pyproject.toml)
[![Platforms](https://img.shields.io/badge/platform-Linux%20%7C%20macOS%20%7C%20Windows-2B2B2E?style=flat-square)](#downloads)

[Features](#features) · [Downloads](#downloads) · [Keyboard Shortcuts](#keyboard-shortcuts) · [Development](#development) · [Architecture](#architecture)

<br/>

<img src="docs/Cadenceshowcase.png" alt="CADENCE DAP-01 running in Brushed Aluminum (light) and Anodized Charcoal (dark) themes" width="100%" />

<sub>Diagonal split showcasing <strong>Brushed Aluminum</strong> (light) and <strong>Anodized Charcoal</strong> (dark) themes — Now Playing Signal Monitor with live Queue drawer.</sub>

</div>

---

## Features

- **Native Hi-Res Audio Playback** — Direct `libmpv` (API v2.x via `ctypes`) decoding for `FLAC` (24-bit/96kHz+), `WAV`, `ALAC`, `MP3`, and `OGG`, with automatic `mpv` IPC and GStreamer `playbin3` fallbacks. Includes true gapless playback, ReplayGain support, optional exclusive hardware output, and a live signal monitor (codec, sample rate, bit depth, bitrate, channels, backend).
- **10-Band Graphic Equalizer** — Precision `31 Hz – 16 kHz` EQ (`±12 dB`) with a real-time frequency-response curve, custom fader widgets, and built-in presets (`Flat`, `BassBoost`, `Vocals`, `V shape`, `Vinyl`, plus `Custom`) persisted in SQLite.
- **Fast Local Library & Playlists** — Recursive incremental scanner backed by SQLite in WAL mode for instant startup, search, sorting, Albums/Artists browsing, and custom playlists. Extracts embedded tags via `mutagen` and caches album art (including folder fallbacks) with SHA-256 deduplication via `Pillow`.
- **Dual Precision Themes** — Built in native **PyQt6** (zero Electron/Chromium overhead) with custom `QPainter` hardware-style controls, crisp `1px` hairlines, `IBM Plex Sans` + `IBM Plex Mono` typography, and switchable **Anodized Charcoal** (dark) and **Brushed Aluminum** (light) themes.
- **Built-in GitHub Auto-Updater** — Checks GitHub Releases using strict SemVer comparison, matches your OS/architecture asset, streams downloads off the UI thread, and verifies `.sha256` checksums before applying updates.

---

## Downloads

Pre-built binaries and checksum files are published on the [**Releases page**](https://github.com/Tuborg5/Cadence/releases/latest).

| Platform | Architecture | Packages |
| :--- | :--- | :--- |
| **Linux** | `x86_64` | `.deb` · `.rpm` · `.tar.gz` |
| **macOS** | `arm64` | `.dmg` (`CADENCE.app`) |
| **Windows** | `x86_64` | Installer (`-setup.exe`) · Portable (`.exe`) |

Every release includes matching `.sha256` verification files.

### Quick Install on Linux

**Fedora / RPM-based:**
```bash
sudo dnf install --nogpgcheck https://github.com/Tuborg5/Cadence/releases/latest/download/cadence-linux-x86_64.rpm
```
*(Or update a downloaded package with `sudo dnf upgrade --nogpgcheck ./cadence-linux-x86_64.rpm`. `--nogpgcheck` is required until RPM GPG signing is configured.)*

**Ubuntu / Debian:**
```bash
curl -LO https://github.com/Tuborg5/Cadence/releases/latest/download/cadence-linux-x86_64.deb
sudo apt install ./cadence-linux-x86_64.deb
```

---

## Keyboard Shortcuts

| Shortcut | Action |
| :--- | :--- |
| `Space` | Play / Pause |
| `Ctrl+Right` | Next track |
| `Ctrl+Left` | Previous track (or restart if > 3s) |
| `S` | Toggle Shuffle |
| `R` | Cycle Repeat (`Off` → `All` → `One`) |
| `M` | Mute / Unmute |
| `Q` | Toggle Queue drawer |
| `Ctrl+F` | Focus library search filter |

---

## Development

### Requirements

- **Python 3.11+**
- **System Audio Library:** `libmpv2` (`libmpv.so.2` on Linux, `libmpv.2.dylib` on macOS, `mpv-2.dll` on Windows) — automatically falls back to `mpv` IPC or GStreamer 1.0 `playbin3`.
- **Python Dependencies:** `PyQt6`, `mutagen`, `Pillow`, `platformdirs`, `packaging`, `requests`.

On Ubuntu/Debian:
```bash
sudo apt install libmpv2 python3-pyqt6 python3-mutagen python3-pil python3-requests python3-packaging python3-platformdirs
```

### Run from Source

```bash
git clone https://github.com/Tuborg5/Cadence.git
cd Cadence
pip install -e ".[dev]"

python3 -m cadence
```

### Tests & Type Checking

```bash
python3 -m unittest discover -s tests -v
mypy cadence tests
```

---

## Auto-Updater Configuration

By default, CADENCE polls:

```text
https://api.github.com/repos/Tuborg5/Cadence/releases/latest
```

Configured via `DEFAULT_GITHUB_REPO` in [cadence/config.py](cadence/config.py). You can override it at any time:
1. In the app: **Settings → Software Updates → Repository** (saved to SQLite).
2. Via environment variable: `CADENCE_GITHUB_REPO="owner/repo" python3 -m cadence`.

Startup checks fail silently when offline. Manual checks report clear status and error details.

---

## Packaging & Releases

- **Linux desktop launcher (source checkout):**
  ```bash
  ./packaging/install-desktop-local.sh
  ```
- **Regenerate app icons (`svg`, `png`, `ico`, `icns`):**
  ```bash
  python3 packaging/generate_icons.py
  ```
- **Build a standalone binary locally:**
  ```bash
  pyinstaller --noconfirm packaging/cadence.spec
  ```
- **Publish a release:** Pushing a `v*` tag (e.g. `git tag -a v0.2.0 -m "Release v0.2.0" && git push origin v0.2.0`) triggers [`.github/workflows/release.yml`](.github/workflows/release.yml) to build and publish all Linux (`.deb`, `.rpm`, `.tar.gz`), macOS (`.dmg`), and Windows (`.exe`, `-setup.exe`) artifacts plus `.sha256` checksums.

<details>
<summary><strong>Architecture & Tech Stack</strong></summary>

<br/>

| Layer | Technology | Rationale |
| :--- | :--- | :--- |
| **UI** | **PyQt6 (Qt 6)** | Native C++ rendering, custom `QPainter` hardware controls, low memory footprint. |
| **Audio Engine** | **Native `libmpv` (`ctypes`)** + `mpv` IPC / GStreamer `playbin3` | Sample-accurate gapless playback, untouched Hi-Res output, ReplayGain, lavfi 10-band EQ. |
| **Metadata & Art** | **`mutagen` + `Pillow`** | Vorbis/ID3v2/MP4 tag parsing and SHA-256 deduplicated artwork caching. |
| **Database** | **`sqlite3` (WAL mode)** | Zero-dependency persistent index for tracks, playlists, queue, EQ, and settings. |
| **Auto-Updater** | **`requests` + `packaging`** | Strict SemVer checks, streaming downloads, SHA-256 verification. |

```text
cadence/
├── __init__.py              # Version, app name, model code
├── __main__.py              # Desktop entry point (sets LC_NUMERIC="C" for libmpv)
├── config.py                # AppPaths, formats, DEFAULT_GITHUB_REPO, env sanitizer
├── assets/                  # App icons (SVG/PNG/ICO/ICNS)
├── core/
│   ├── models.py            # Track, Album, Artist, Playlist, ReleaseInfo dataclasses
│   ├── queue_manager.py     # Queue ordering, shuffle deck, repeat modes, gapless sync
│   └── controller.py        # PlaybackController bridging audio, EQ, queue, and SQLite
├── audio/
│   ├── base.py              # Abstract AudioEngine interface
│   ├── equalizer.py         # 10-band EQ constants, presets, mpv filter & curve math
│   ├── mpv_engine.py        # Native libmpv ctypes wrapper with gapless preloading
│   ├── mpv_ipc_engine.py    # Subprocess mpv JSON IPC fallback engine
│   ├── gst_engine.py        # GStreamer playbin3 fallback engine
│   └── factory.py           # Backend selection + NullAudioEngine fallback
├── library/
│   ├── metadata.py          # mutagen tag extractor + Pillow artwork cache
│   ├── database.py          # SQLite WAL index (tracks, folders, playlists, settings)
│   └── scanner.py           # Incremental recursive scanner + QThread worker
├── updater/
│   ├── github_updater.py    # GitHub Releases API, SemVer check, download & install
│   └── worker.py            # Background QThread check/download workers
└── ui/
    ├── theme.py             # Anodized Charcoal (dark) & Brushed Aluminum (light) QSS
    ├── icons.py             # HiDPI QPainter vector icon factory
    ├── main_window.py       # Multi-pane retro-DAP shell & keyboard shortcuts
    ├── widgets/             # SeekBar, VolumeFader, SpecBadge, EqFader, EqGraph,
    │                        # TransportButton, AlbumArtFrame, UpdateBanner/Dialog
    └── views/               # Library, Albums, Artists, Now Playing, Equalizer,
                             # Playlist, Queue drawer, Settings

packaging/
├── cadence.spec             # PyInstaller spec (Linux OpenSSL relocation included)
├── rthook_linux_ssl.py      # Runtime hook for OpenSSL 3.x fallback on OpenSSL 4 hosts
├── nfpm.yaml                # Linux .deb / .rpm packaging definition
├── cadence.iss              # Windows Inno Setup installer script
├── cadence.desktop          # FreeDesktop entry
├── generate_icons.py        # Icon asset generator
└── install-desktop-local.sh # Source-checkout Linux launcher installer
```

</details>

---

<div align="center">

MIT License — see [LICENSE](LICENSE)

</div>
