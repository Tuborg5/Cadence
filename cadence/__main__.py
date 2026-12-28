"""Desktop entry point for CADENCE (DAP-01)."""

from __future__ import annotations

from collections.abc import Sequence
import ctypes
import locale
import logging
import sys

from PyQt6.QtWidgets import QApplication

from cadence import APP_NAME, __version__
from cadence.audio.factory import create_audio_engine
from cadence.config import AppPaths
from cadence.core.controller import PlaybackController
from cadence.library.database import LibraryDatabase
from cadence.ui.icons import load_app_icon
from cadence.ui.main_window import MainWindow


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--version" in args or "-V" in args:
        print(f"{APP_NAME} {__version__}")
        return 0

    configure_logging()

    # Ensure Windows groups and pins CADENCE separately from python.exe in the taskbar.
    if sys.platform == "win32":
        windll = getattr(ctypes, "windll", None)
        if windll is not None:
            try:
                windll.shell32.SetCurrentProcessExplicitAppUserModelID("com.cadence.dap01")
            except OSError:
                pass

    app = QApplication([sys.argv[0], *args])
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setDesktopFileName("cadence")
    app_icon = load_app_icon()
    app.setWindowIcon(app_icon)
    app.setQuitOnLastWindowClosed(True)

    # libmpv requires LC_NUMERIC="C" after Qt initializes locale settings.
    try:
        locale.setlocale(locale.LC_NUMERIC, "C")
    except locale.Error:
        pass

    paths = AppPaths.resolve()
    db = LibraryDatabase(paths.db_path)
    engine = create_audio_engine()
    controller = PlaybackController(engine, db)

    window = MainWindow(paths, db, controller)
    window.setWindowIcon(app_icon)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
