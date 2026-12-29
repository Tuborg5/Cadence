"""Background QThread workers for GitHub release checks and asset downloads."""

from __future__ import annotations

import logging
from pathlib import Path

from PyQt6.QtCore import QObject, QThread, pyqtSignal

from cadence.core.models import ReleaseAsset, UpdateCheckResult
from cadence.updater.github_updater import GitHubUpdater, UpdateError

logger = logging.getLogger(__name__)


class UpdateCheckWorker(QThread):
    """Runs :meth:`GitHubUpdater.check_for_updates` off the UI thread."""

    checked = pyqtSignal(object)  # UpdateCheckResult

    def __init__(
        self,
        updater: GitHubUpdater,
        silent: bool = False,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._updater = updater
        self._silent = silent

    def run(self) -> None:
        try:
            result = self._updater.check_for_updates(silent=self._silent)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Update check worker failed unexpectedly: %s", exc)
            result = UpdateCheckResult(
                status="silent_error" if self._silent else "error",
                current_version=self._updater.current_version,
                message=f"Update check failed: {exc}",
            )
        self.checked.emit(result)


class UpdateDownloadWorker(QThread):
    """Downloads and verifies a release asset off the UI thread."""

    progress = pyqtSignal(int, int)  # (downloaded_bytes, total_bytes)
    downloaded = pyqtSignal(object)  # Path
    failed = pyqtSignal(str)

    def __init__(
        self,
        updater: GitHubUpdater,
        asset: ReleaseAsset,
        dest_dir: Path,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._updater = updater
        self._asset = asset
        self._dest_dir = dest_dir

    def run(self) -> None:
        try:
            path = self._updater.download_asset(
                self._asset,
                self._dest_dir,
                on_progress=lambda cur, total: self.progress.emit(cur, total),
            )
            self.downloaded.emit(path)
        except UpdateError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"Unexpected update error: {exc}")
