# CADENCE `DAP-01`

A precision, lightweight desktop music player modeled after modern high-end retro Digital Audio Players (Sony Walkman WM1, Astell&Kern, Braun/Dieter Rams minimalism, Teenage Engineering industrial clarity). Built for **native Hi-Res audio playback** (`FLAC` 24-bit/96kHz+, `WAV`, `ALAC`, `MP3`, `OGG`), instant SQLite library indexing, custom playlists, and automated GitHub Releases updating.

---

## Stack Selection & Justification

| Layer | Technology | Rationale |
|---|---|---|
| **UI** | **PyQt6 (Qt 6)** | Native C++ widget rendering with crisp 1px hairlines, custom `QPainter` precision hardware controls, exact typography (`IBM Plex Sans` + `IBM Plex Mono`), low memory footprint (no Chromium/Electron overhead). |
| **Audio Engine** | **Native `libmpv` (`ctypes`, API v2.x)** + GStreamer `playbin3` fallback | True sample-accurate gapless playback (`gapless-audio=yes`), native untouched sample rates for Hi-Res FLAC/WAV/ALAC/MP3/OGG, ReplayGain control, and optional exclusive hardware output (`audio-exclusive=yes`). |
| **Metadata & Art** | **`mutagen` + `Pillow`** | Reliable extraction of Vorbis comments, ID3v2, and MP4/ALAC atoms plus embedded/folder album art (`cover.jpg`, `folder.jpg`) with SHA-256 deduplicated disk caching. |
| **Database** | **`sqlite3` (WAL mode)** | Zero-dependency persistent local index for instant startup, fast search/sorting, playlists, settings, and queue restoration. |
| **Auto-Updater** | **`requests` + `packaging`** | Strict SemVer comparison against GitHub Releases API, platform/arch asset matching, streaming downloads, and SHA-256 verification. |

---

## Architecture

```
cadence/
├── __init__.py          # Version, app name, model code
├── __main__.py          # Desktop entry point (sets LC_NUMERIC="C" for libmpv)
├── config.py            # Paths, supported formats, DEFAULT_GITHUB_REPO config
├── core/
│   ├── models.py        # Track, Album, Artist, Playlist, ReleaseInfo dataclasses
│   ├── queue_manager.py # Pure queue, shuffle deck, repeat Off/All/One, gapless sync
│   └── controller.py    # Qt PlaybackController bridging audio, queue, and SQLite
├── audio/
│   ├── base.py          # Abstract AudioEngine interface
│   ├── mpv_engine.py    # Native libmpv ctypes wrapper w/ gapless preloading
│   ├── gst_engine.py    # GStreamer playbin3 fallback engine
│   └── factory.py       # Backend selection + NullAudioEngine fallback
├── library/
│   ├── metadata.py      # mutagen extractor + Pillow artwork cache
│   ├── database.py      # SQLite WAL index (tracks, folders, playlists, settings, queue)
│   └── scanner.py       # Incremental recursive directory scanner + QThread worker
├── updater/
│   ├── github_updater.py# GitHub Releases polling, SemVer check, download & install
│   └── worker.py        # Background QThread check/download workers
└── ui/
    ├── theme.py         # Anodized Charcoal (dark) & Brushed Aluminum (light) QSS
    ├── icons.py         # Geometric HiDPI QPainter vector icon factory
    ├── main_window.py   # Multi-pane retro-DAP shell & keyboard shortcuts
    ├── widgets/         # PrecisionSeekBar, HardwareVolumeFader, SpecBadge,
    │                    # TransportButton, AlbumArtFrame, UpdateBanner/Dialog
    └── views/           # Library, Albums (+Detail), Artists, Now Playing,
                         # Playlist, Queue drawer, Settings
```

---

## Requirements

- **Python 3.11+**
- **System Audio Library:** `libmpv2` (recommended: `libmpv.so.2` on Linux, `libmpv.2.dylib` on macOS, `mpv-2.dll` on Windows) — falls back to GStreamer 1.0 `playbin3` if `libmpv` is absent.
- **Python packages:** `PyQt6`, `mutagen`, `Pillow`, `platformdirs`, `packaging`, `requests`.

On Ubuntu/Debian:
```bash
sudo apt install libmpv2 python3-pyqt6 python3-mutagen python3-pil python3-requests python3-packaging python3-platformdirs
```

---

## Running & Development

```bash
# Install in editable mode (or run directly if system packages are installed)
pip install -e ".[dev]"

# Launch the desktop player
python3 -m cadence
```

### Run Tests & Type Check

```bash
python3 -m unittest discover -s tests -v
mypy cadence
```

---

## GitHub Auto-Updater Configuration

The updater polls:
```
https://api.github.com/repos/<OWNER>/<REPO>/releases/latest
```

Default repository placeholder is configured in [cadence/config.py](cadence/config.py):
```python
DEFAULT_GITHUB_REPO = "Tuborg5/MusicPlayer"
```

You can override it at any time via:
1. **Settings → Software Updates → Repository** (persisted to SQLite).
2. Environment variable: `CADENCE_GITHUB_REPO="your-org/your-repo" python3 -m cadence`.

Background checks on startup fail silently when offline or when no releases exist yet. Manual checks via **Check for Updates** report clear status/error messages.

---

## Packaging, Desktop Integration & Releases

### Install Into Linux App Launcher (Source Checkout)

```bash
./packaging/install-desktop-local.sh
```

This installs the CADENCE retro-DAP icons and `cadence.desktop` into `~/.local/share/applications/` so it appears in your app launcher/search and can be pinned to your taskbar.

### Regenerate Icons

```bash
python3 packaging/generate_icons.py
```

Generates `cadence.svg`, `cadence.png`, `cadence_256.png`, `cadence.ico`, and `cadence.icns` in `cadence/assets/`.

### Standalone Binary & Cross-Platform Releases

Build a standalone binary with PyInstaller:
```bash
pyinstaller --noconfirm packaging/cadence.spec
```

Tagging a release (`git tag -a v0.2.0 -m "v0.2.0" && git push origin v0.2.0`) triggers [`.github/workflows/release.yml`](.github/workflows/release.yml) to build and publish:
- **Linux (`x86_64`):** `.deb`, `.rpm` (via [`packaging/nfpm.yaml`](packaging/nfpm.yaml), including `.desktop` entry & hicolor icons), and `.tar.gz`
- **macOS (`arm64`):** `.dmg` containing `CADENCE.app` with an `/Applications` link
- **Windows (`x86_64`):** Inno Setup installer (`-setup.exe`, via [`packaging/cadence.iss`](packaging/cadence.iss)) and portable `.exe`
- `.sha256` checksum files for every artifact

---

## Keyboard Shortcuts

| Shortcut | Action |
|---|---|
| `Space` | Play / Pause |
| `Ctrl+Right` | Next track |
| `Ctrl+Left` | Previous track (or restart if > 3s) |
| `S` | Toggle Shuffle |
| `R` | Cycle Repeat (`Off` → `All` → `One`) |
| `M` | Mute / Unmute |
| `Q` | Toggle Queue drawer |
| `Ctrl+F` | Focus library search filter |

---

## License

MIT License — see [LICENSE](LICENSE).
