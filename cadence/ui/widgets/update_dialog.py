"""Non-intrusive GitHub update notification banner and install dialog."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt, QThread, QUrl, pyqtSignal
from PyQt6.QtGui import QCloseEvent, QDesktopServices
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from cadence.core.models import UpdateCheckResult
from cadence.updater.github_updater import GitHubUpdater
from cadence.updater.worker import UpdateDownloadWorker


def _format_bytes(size: int) -> str:
    if size <= 0:
        return "unknown size"
    mb = size / (1024 * 1024)
    if mb >= 1.0:
        return f"{mb:.1f} MB"
    return f"{size / 1024:.0f} KB"


class UpdateBanner(QFrame):
    """Subtle slim top strip shown when a newer GitHub release is detected."""

    details_requested = pyqtSignal()
    dismissed = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("UpdateBanner")
        self.setFixedHeight(34)
        self.hide()

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 0, 12, 0)
        layout.setSpacing(12)

        self._tag_label = QLabel("UPDATE AVAILABLE")
        self._tag_label.setObjectName("UpdateLinkLabel")

        self._summary_label = QLabel("")
        self._summary_label.setObjectName("SecondaryText")
        self._summary_label.setMinimumWidth(80)

        self._btn_details = QPushButton("DETAILS && INSTALL")
        self._btn_details.setObjectName("AccentButton")
        self._btn_details.setFixedHeight(22)
        self._btn_details.setStyleSheet("padding: 2px 10px; font-size: 10px;")
        self._btn_details.clicked.connect(self.details_requested)

        self._btn_close = QPushButton("×")
        self._btn_close.setObjectName("GhostButton")
        self._btn_close.setFixedSize(22, 22)
        self._btn_close.setToolTip("Dismiss banner")
        self._btn_close.clicked.connect(self._on_dismiss)

        layout.addWidget(self._tag_label)
        layout.addWidget(self._summary_label, 1)
        layout.addWidget(self._btn_details)
        layout.addWidget(self._btn_close)

    def show_update(self, result: UpdateCheckResult) -> None:
        if not result.update_available or result.release is None:
            self.hide()
            return
        self._tag_label.setText(f"UPDATE v{result.release.version}")
        self._summary_label.setText(result.release.summary)
        self.show()

    def _on_dismiss(self) -> None:
        self.hide()
        self.dismissed.emit()


class UpdateDialog(QDialog):
    """One-click changelog preview, download, checksum verification, and install flow."""

    quit_requested = pyqtSignal()

    def __init__(
        self,
        updater: GitHubUpdater,
        result: UpdateCheckResult,
        dest_dir: Path,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._updater = updater
        self._result = result
        self._dest_dir = dest_dir
        self._worker: UpdateDownloadWorker | None = None
        self._active_workers: set[QThread] = set()
        self._pending_quit = False

        release = result.release
        self.setWindowTitle("CADENCE — Software Update")
        self.setMinimumWidth(520)
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        header = QLabel(f"RELEASE {release.tag_name if release else ''}")
        header.setObjectName("ViewTitle")
        layout.addWidget(header)

        meta_text = (
            f"Installed: v{result.current_version}   →   Latest: v{release.version}"
            if release
            else f"Installed: v{result.current_version}"
        )
        if release and release.published_at:
            meta_text += f"   •   {release.published_at[:10]}"
        meta = QLabel(meta_text)
        meta.setObjectName("MonoReadout")
        layout.addWidget(meta)

        legend = QLabel("RELEASE NOTES")
        legend.setObjectName("SectionLegend")
        layout.addWidget(legend)

        notes = QTextEdit()
        notes.setReadOnly(True)
        notes.setMinimumHeight(180)
        notes.setPlainText(release.body if release and release.body else "No changelog notes provided.")
        layout.addWidget(notes)

        asset = result.selected_asset
        if asset is not None:
            asset_info = QLabel(f"PACKAGE: {asset.name}  ({_format_bytes(asset.size)})")
        else:
            asset_info = QLabel("PACKAGE: No matching platform binary attached to this release.")
        asset_info.setObjectName("MonoReadout")
        layout.addWidget(asset_info)

        self._progress = QProgressBar()
        self._progress.setRange(0, 100)
        self._progress.setValue(0)
        self._progress.hide()
        layout.addWidget(self._progress)

        self._status = QLabel("")
        self._status.setObjectName("MonoReadout")
        self._status.setWordWrap(True)
        layout.addWidget(self._status)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        if release and release.html_url:
            btn_open = QPushButton("OPEN ON GITHUB")
            btn_open.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(release.html_url)))
            btn_row.addWidget(btn_open)

        btn_row.addStretch(1)

        self._btn_close = QPushButton("CLOSE")
        self._btn_close.clicked.connect(self.reject)
        btn_row.addWidget(self._btn_close)

        self._btn_install = QPushButton("DOWNLOAD && INSTALL")
        self._btn_install.setObjectName("AccentButton")
        self._btn_install.setEnabled(asset is not None)
        self._btn_install.clicked.connect(self._start_download)
        btn_row.addWidget(self._btn_install)

        layout.addLayout(btn_row)

    def _cleanup_worker(self, worker: QThread) -> None:
        """Wait for a finished download thread before releasing references."""
        worker.wait()
        self._active_workers.discard(worker)
        if self._worker is worker:
            self._worker = None
        worker.deleteLater()

    def _start_download(self) -> None:
        asset = self._result.selected_asset
        if asset is None or self._worker is not None:
            return
        self._btn_install.setEnabled(False)
        self._btn_close.setEnabled(False)
        self._progress.show()
        self._progress.setValue(0)
        self._status.setText(f"Downloading {asset.name}…")

        worker = UpdateDownloadWorker(self._updater, asset, self._dest_dir, parent=self)
        worker.progress.connect(self._on_progress)
        worker.downloaded.connect(self._on_downloaded)
        worker.failed.connect(self._on_failed)
        worker.finished.connect(lambda w=worker: self._cleanup_worker(w))
        self._active_workers.add(worker)
        self._worker = worker
        worker.start()

    def _on_progress(self, cur: int, total: int) -> None:
        if total > 0:
            pct = int(round((cur / total) * 100))
            self._progress.setValue(max(0, min(100, pct)))
            self._status.setText(f"Downloading… {_format_bytes(cur)} / {_format_bytes(total)}")
        else:
            self._progress.setRange(0, 0)
            self._status.setText(f"Downloading… {_format_bytes(cur)}")

    def _on_downloaded(self, path: object) -> None:
        self._progress.setRange(0, 100)
        self._progress.setValue(100)
        downloaded_path = Path(str(path))
        apply_res = self._updater.apply_update(downloaded_path)
        self._status.setText(apply_res.message)
        self._btn_close.setEnabled(True)
        if apply_res.success and apply_res.should_quit:
            self._pending_quit = True
            for worker in list(self._active_workers):
                worker.wait(2000)
            self.accept()
            self.quit_requested.emit()

    def _on_failed(self, msg: str) -> None:
        self._progress.hide()
        self._status.setText(f"ERROR: {msg}")
        self._btn_install.setEnabled(True)
        self._btn_close.setEnabled(True)

    def reject(self) -> None:
        if any(w.isRunning() for w in self._active_workers):
            return
        for worker in list(self._active_workers):
            worker.wait(2000)
        super().reject()

    def closeEvent(self, event: QCloseEvent | None) -> None:
        if event is None:
            return
        if not self._pending_quit and any(w.isRunning() for w in self._active_workers):
            event.ignore()
            return
        for worker in list(self._active_workers):
            worker.wait(2000)
        super().closeEvent(event)
