"""SettingsView — library folders, audio engine config, theme finish, and GitHub updater."""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from cadence import __version__
from cadence.config import get_default_github_repo
from cadence.core.models import ScanProgress, ScanResult, UpdateCheckResult
from cadence.library.database import LibraryDatabase


def _make_group(legend_text: str) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("SettingsGroup")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(18, 16, 18, 16)
    layout.setSpacing(10)
    legend = QLabel(legend_text)
    legend.setObjectName("SectionLegend")
    layout.addWidget(legend)
    return frame, layout


class SettingsView(QWidget):
    """Hardware-structured configuration console."""

    scan_requested = pyqtSignal()
    theme_changed = pyqtSignal(str)
    dynamic_colors_changed = pyqtSignal(bool)
    gapless_changed = pyqtSignal(bool)
    exclusive_changed = pyqtSignal(bool)
    replaygain_changed = pyqtSignal(str)
    check_updates_requested = pyqtSignal()
    view_update_requested = pyqtSignal()
    github_repo_changed = pyqtSignal(str)
    auto_update_changed = pyqtSignal(bool)

    def __init__(
        self,
        db: LibraryDatabase,
        backend_name: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._db = db

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        host = QWidget()
        host.setObjectName("StageCanvas")
        col = QVBoxLayout(host)
        col.setContentsMargins(24, 20, 24, 28)
        col.setSpacing(16)
        col.setAlignment(Qt.AlignmentFlag.AlignTop)

        # ── 1. Music Library Folders ─────────────────────────────────────────
        lib_box, lib_l = _make_group("MUSIC LIBRARY FOLDERS")
        desc = QLabel(
            "Watched directories are scanned recursively for FLAC, WAV, ALAC, MP3, OGG, and Opus files."
        )
        desc.setObjectName("SecondaryText")
        lib_l.addWidget(desc)

        self._folder_list = QListWidget()
        self._folder_list.setObjectName("FolderList")
        self._folder_list.setFixedHeight(110)
        lib_l.addWidget(self._folder_list)

        f_btns = QHBoxLayout()
        f_btns.setSpacing(8)
        btn_add = QPushButton("+ ADD FOLDER")
        btn_add.clicked.connect(self._add_folder)
        btn_rem = QPushButton("REMOVE")
        btn_rem.clicked.connect(self._remove_folder)
        self._btn_scan = QPushButton("RESCAN LIBRARY")
        self._btn_scan.setObjectName("AccentButton")
        self._btn_scan.clicked.connect(self.scan_requested)
        f_btns.addWidget(btn_add)
        f_btns.addWidget(btn_rem)
        f_btns.addStretch(1)
        f_btns.addWidget(self._btn_scan)
        lib_l.addLayout(f_btns)

        self._scan_progress = QProgressBar()
        self._scan_progress.setRange(0, 100)
        self._scan_progress.hide()
        lib_l.addWidget(self._scan_progress)

        self._scan_status = QLabel("Ready.")
        self._scan_status.setObjectName("MonoReadout")
        lib_l.addWidget(self._scan_status)
        col.addWidget(lib_box)

        # ── 2. Audio Engine ──────────────────────────────────────────────────
        aud_box, aud_l = _make_group("AUDIO ENGINE")
        eng_lbl = QLabel(f"ACTIVE BACKEND:  {backend_name}")
        eng_lbl.setObjectName("MonoReadoutBright")
        aud_l.addWidget(eng_lbl)

        self._chk_gapless = QCheckBox("Enable sample-accurate gapless playback")
        self._chk_gapless.setChecked(db.get_setting("gapless", "1") == "1")
        self._chk_gapless.toggled.connect(self.gapless_changed)
        aud_l.addWidget(self._chk_gapless)

        self._chk_exclusive = QCheckBox("Request bit-perfect exclusive hardware output (when supported)")
        self._chk_exclusive.setChecked(db.get_setting("exclusive_mode", "0") == "1")
        self._chk_exclusive.toggled.connect(self.exclusive_changed)
        aud_l.addWidget(self._chk_exclusive)

        rg_row = QHBoxLayout()
        rg_lbl = QLabel("ReplayGain Mode:")
        rg_lbl.setObjectName("SecondaryText")
        self._cmb_rg = QComboBox()
        self._cmb_rg.addItems(["Off", "Track", "Album"])
        cur_rg = db.get_setting("replaygain", "off").lower()
        rg_map = {"off": 0, "track": 1, "album": 2}
        self._cmb_rg.setCurrentIndex(rg_map.get(cur_rg, 0))
        self._cmb_rg.currentTextChanged.connect(lambda t: self.replaygain_changed.emit(t.lower()))
        rg_row.addWidget(rg_lbl)
        rg_row.addWidget(self._cmb_rg)
        rg_row.addStretch(1)
        aud_l.addLayout(rg_row)
        col.addWidget(aud_box)

        # ── 3. Chassis Finish ────────────────────────────────────────────────
        thm_box, thm_l = _make_group("CHASSIS FINISH")
        thm_row = QHBoxLayout()
        thm_lbl = QLabel("Surface Finish:")
        thm_lbl.setObjectName("SecondaryText")
        self._cmb_theme = QComboBox()
        self._cmb_theme.addItem("Anodized Charcoal (Dark)", "charcoal")
        self._cmb_theme.addItem("Brushed Aluminum (Light)", "aluminum")
        self._cmb_theme.addItem("Ambient Glass (Modern • Artwork)", "ambient")
        cur_theme = db.get_setting("theme", "charcoal").lower()
        found_idx = self._cmb_theme.findData(cur_theme)
        self._cmb_theme.setCurrentIndex(found_idx if found_idx >= 0 else 0)
        self._cmb_theme.currentIndexChanged.connect(self._on_theme_combo_changed)
        thm_row.addWidget(thm_lbl)
        thm_row.addWidget(self._cmb_theme)
        thm_row.addStretch(1)
        thm_l.addLayout(thm_row)

        self._user_dynamic_colors: bool = db.get_setting("dynamic_artwork_colors", "1") == "1"
        self._chk_dynamic_colors = QCheckBox("Adapt colors from active album cover")
        self._chk_dynamic_colors.toggled.connect(self._on_dynamic_colors_toggled)
        thm_l.addWidget(self._chk_dynamic_colors)

        self._theme_hint = QLabel("")
        self._theme_hint.setObjectName("MutedText")
        self._theme_hint.setWordWrap(True)
        thm_l.addWidget(self._theme_hint)
        self._sync_theme_controls(str(self._cmb_theme.currentData()))
        col.addWidget(thm_box)

        # ── 4. GitHub Auto-Updater ───────────────────────────────────────────
        upd_box, upd_l = _make_group("SOFTWARE UPDATES  //  GITHUB RELEASES")
        ver_lbl = QLabel(f"INSTALLED VERSION:  v{__version__}")
        ver_lbl.setObjectName("MonoReadoutBright")
        upd_l.addWidget(ver_lbl)

        repo_row = QHBoxLayout()
        repo_lbl = QLabel("Repository:")
        repo_lbl.setObjectName("SecondaryText")
        repo_lbl.setFixedWidth(84)
        self._repo_input = QLineEdit(db.get_setting("github_repo", get_default_github_repo()))
        self._repo_input.setPlaceholderText("owner/repository")
        self._repo_input.editingFinished.connect(
            lambda: self.github_repo_changed.emit(self._repo_input.text().strip())
        )
        repo_row.addWidget(repo_lbl)
        repo_row.addWidget(self._repo_input, 1)
        upd_l.addLayout(repo_row)

        self._chk_auto_upd = QCheckBox("Automatically check GitHub Releases on startup")
        self._chk_auto_upd.setChecked(db.get_setting("check_updates_on_startup", "1") == "1")
        self._chk_auto_upd.toggled.connect(self.auto_update_changed)
        upd_l.addWidget(self._chk_auto_upd)

        upd_btns = QHBoxLayout()
        upd_btns.setSpacing(8)
        self._btn_check_upd = QPushButton("CHECK FOR UPDATES")
        self._btn_check_upd.setObjectName("AccentButton")
        self._btn_check_upd.clicked.connect(self._on_check_clicked)
        self._btn_view_upd = QPushButton("VIEW RELEASE && INSTALL")
        self._btn_view_upd.hide()
        self._btn_view_upd.clicked.connect(self.view_update_requested)
        upd_btns.addWidget(self._btn_check_upd)
        upd_btns.addWidget(self._btn_view_upd)
        upd_btns.addStretch(1)
        upd_l.addLayout(upd_btns)

        self._upd_status = QLabel("Not checked yet.")
        self._upd_status.setObjectName("MonoReadout")
        self._upd_status.setWordWrap(True)
        upd_l.addWidget(self._upd_status)
        col.addWidget(upd_box)

        col.addStretch(1)
        scroll.setWidget(host)
        outer.addWidget(scroll)

        self.refresh_folders()

    def _on_theme_combo_changed(self, _idx: int) -> None:
        theme_key = str(self._cmb_theme.currentData())
        self._sync_theme_controls(theme_key)
        self.theme_changed.emit(theme_key)

    def _on_dynamic_colors_toggled(self, checked: bool) -> None:
        theme_key = str(self._cmb_theme.currentData())
        if theme_key == "ambient":
            return
        self._user_dynamic_colors = bool(checked)
        self._sync_theme_controls(theme_key)
        self.dynamic_colors_changed.emit(self._user_dynamic_colors)

    def _sync_theme_controls(self, theme_key: str) -> None:
        self._chk_dynamic_colors.blockSignals(True)
        if theme_key == "ambient":
            self._chk_dynamic_colors.setChecked(True)
            self._chk_dynamic_colors.setEnabled(False)
            self._theme_hint.setText(
                "Modern frosted glass finish with slight window transparency and colors dynamically adapted to the active album cover."
            )
        elif theme_key == "aluminum":
            self._chk_dynamic_colors.setEnabled(True)
            self._chk_dynamic_colors.setChecked(self._user_dynamic_colors)
            if self._user_dynamic_colors:
                self._theme_hint.setText(
                    "Original retro-DAP light finish with accents and subtle chassis tinting adapted to the active album cover."
                )
            else:
                self._theme_hint.setText(
                    "Original retro-DAP light finish inspired by brushed aluminum hardware."
                )
        else:
            self._chk_dynamic_colors.setEnabled(True)
            self._chk_dynamic_colors.setChecked(self._user_dynamic_colors)
            if self._user_dynamic_colors:
                self._theme_hint.setText(
                    "Original retro-DAP dark finish with accents and subtle chassis tinting adapted to the active album cover."
                )
            else:
                self._theme_hint.setText(
                    "Original retro-DAP dark finish inspired by anodized charcoal hardware."
                )
        self._chk_dynamic_colors.blockSignals(False)

    def refresh_folders(self) -> None:
        self._folder_list.clear()
        for entry in self._db.list_folders():
            item = QListWidgetItem(entry.path)
            item.setData(Qt.ItemDataRole.UserRole, entry.id)
            self._folder_list.addItem(item)

    def _add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Music Folder")
        if folder:
            self._db.add_folder(folder)
            self.refresh_folders()
            self.scan_requested.emit()

    def _remove_folder(self) -> None:
        item = self._folder_list.currentItem()
        if item is None:
            return
        fid = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(fid, int):
            self._db.remove_folder(fid)
            self.refresh_folders()
            self.scan_requested.emit()

    def set_scan_running(self, running: bool) -> None:
        self._btn_scan.setEnabled(not running)
        if running:
            self._scan_progress.setValue(0)
            self._scan_progress.show()
            self._scan_status.setText("Scanning library folders…")
        else:
            self._scan_progress.hide()

    def update_scan_progress(self, prog: ScanProgress) -> None:
        if prog.total > 0:
            self._scan_progress.setValue(int(round((prog.processed / prog.total) * 100)))
        self._scan_status.setText(
            f"Scanning {prog.processed}/{prog.total} — {prog.current_file}"
        )

    def update_scan_result(self, res: ScanResult) -> None:
        self._scan_progress.hide()
        self._btn_scan.setEnabled(True)
        self._scan_status.setText(
            f"Done: {res.added} added, {res.updated} updated, "
            f"{res.skipped} unchanged, {res.removed} removed, {res.failed} failed."
        )

    def _on_check_clicked(self) -> None:
        self.github_repo_changed.emit(self._repo_input.text().strip())
        self._upd_status.setText("Checking GitHub Releases…")
        self._btn_check_upd.setEnabled(False)
        self.check_updates_requested.emit()

    def set_update_result(self, result: UpdateCheckResult) -> None:
        self._btn_check_upd.setEnabled(True)
        if result.update_available and result.release is not None:
            self._upd_status.setText(
                f"Update available: v{result.release.version} — {result.release.summary}"
            )
            self._btn_view_upd.show()
        elif result.status == "up_to_date":
            self._upd_status.setText(f"You are running the latest version (v{result.current_version}).")
            self._btn_view_upd.hide()
        elif result.status == "error":
            self._upd_status.setText(f"Check failed: {result.message}")
            self._btn_view_upd.hide()
