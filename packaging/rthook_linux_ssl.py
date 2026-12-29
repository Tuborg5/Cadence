"""PyInstaller runtime hook: load bundled OpenSSL 3.x only if the host lacks it.

Linux release binaries relocate ``libcrypto.so*`` and ``libssl.so*`` into
``_cadence_ssl/`` so they never shadow newer host OpenSSL 3.x libraries needed
by ``libmpv`` (e.g. Fedora 41-44, Arch, Ubuntu 26.04). On hosts that have moved
to OpenSSL 4 (e.g. Fedora 45, which ships ``libssl.so.4`` instead of
``libssl.so.3``), Python's ``_ssl`` and ``_hashlib`` extensions fail to import
unless the relocated OpenSSL 3.x libraries are preloaded via ``dlopen``.
"""

from __future__ import annotations

import ctypes
import sys
from collections.abc import Callable
from pathlib import Path

_SSL_FALLBACK_DIR = "_cadence_ssl"
_PRELOADED_HANDLES: list[object] = []


def ensure_linux_ssl_libraries(
    meipass: str | Path | None = None,
    loader: Callable[..., object] | None = None,
) -> list[object]:
    """Ensure OpenSSL libraries referenced by Python's ``_ssl`` are loaded.

    Tries each library's bare SONAME first so distros with matching host
    OpenSSL use their native copy. Only falls back to the relocated copy under
    ``_cadence_ssl/`` when the host lacks that SONAME, using ``RTLD_LOCAL`` so
    subsequent ``DT_NEEDED`` lookups resolve via glibc's SONAME matching without
    polluting the global symbol table.
    """
    raw_base = getattr(sys, "_MEIPASS", None) if meipass is None else meipass
    if not raw_base:
        return []

    ssl_dir = Path(raw_base) / _SSL_FALLBACK_DIR
    if not ssl_dir.is_dir():
        return []

    lib_paths = sorted(
        (
            entry
            for entry in ssl_dir.iterdir()
            if entry.is_file() and entry.name.startswith(("libcrypto.so", "libssl.so"))
        ),
        key=lambda p: (0 if p.name.startswith("libcrypto") else 1, p.name),
    )
    if not lib_paths:
        return []

    cdll_loader: Callable[..., object] = ctypes.CDLL if loader is None else loader
    rtld_local = getattr(ctypes, "RTLD_LOCAL", 0)
    handles: list[object] = []

    for lib_path in lib_paths:
        try:
            handles.append(cdll_loader(lib_path.name, mode=rtld_local))
            continue
        except OSError:
            pass

        try:
            handles.append(cdll_loader(str(lib_path), mode=rtld_local))
        except OSError:
            pass

    return handles


if getattr(sys, "frozen", False) and sys.platform.startswith("linux"):
    _PRELOADED_HANDLES.extend(ensure_linux_ssl_libraries())
