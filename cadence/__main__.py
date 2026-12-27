"""Desktop entry point for CADENCE (DAP-01)."""

from __future__ import annotations

import locale
import logging
import sys

from PyQt6.QtWidgets import QApplication

from cadence import APP_NAME
from cadence.audio.factory import create_audio_engine
from cadence.config import AppPaths
from cadence.core.controller import PlaybackController
from cadence.library.database import LibraryDatabase
from cadence.ui.main_window import MainWindow


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )


def main() -> int:
    configure_logging()
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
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
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
