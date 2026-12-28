"""Recursive incremental library scanner and background Qt worker."""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Callable, Sequence
from pathlib import Path

from PyQt6.QtCore import QObject, QThread, pyqtSignal

from cadence.config import SUPPORTED_EXTENSIONS
from cadence.core.models import FolderEntry, ScanProgress, ScanResult, Track
from cadence.library.database import LibraryDatabase
from cadence.library.metadata import extract_track_metadata, find_folder_artwork

logger = logging.getLogger(__name__)

_BATCH_SIZE = 50


def _discover_audio_files(root: Path, cancel_event: threading.Event | None) -> list[Path]:
    """Recursively discover supported audio files under *root*."""
    found: list[Path] = []
    stack: list[Path] = [root]
    while stack:
        if cancel_event and cancel_event.is_set():
            break
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    if cancel_event and cancel_event.is_set():
                        break
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            if Path(entry.name).suffix.lower() in SUPPORTED_EXTENSIONS:
                                found.append(Path(entry.path))
                    except OSError:
                        continue
        except OSError as exc:
            logger.warning("Cannot scan directory %s: %s", current, exc)
    found.sort()
    return found


class LibraryScanner:
    """Incremental recursive audio library scanner."""

    def __init__(self, db: LibraryDatabase, art_cache_dir: Path) -> None:
        self._db = db
        self._art_cache_dir = art_cache_dir

    def scan_folders(
        self,
        folders: Sequence[FolderEntry] | None = None,
        on_progress: Callable[[ScanProgress], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> ScanResult:
        target_folders = list(folders) if folders is not None else self._db.list_folders()
        if not target_folders:
            return ScanResult(total_seen=0, added=0, updated=0, skipped=0, removed=0, failed=0)

        discovered: list[tuple[FolderEntry, Path]] = []
        existing_by_folder: dict[int, dict[str, tuple[float, int]]] = {}
        missing_art_by_folder: dict[int, set[str]] = {}

        for folder in target_folders:
            if cancel_event and cancel_event.is_set():
                return ScanResult(
                    total_seen=0, added=0, updated=0, skipped=0, removed=0, failed=0, cancelled=True
                )
            root = Path(folder.path)
            existing_by_folder[folder.id] = self._db.get_file_index_map(folder.id)
            missing_art_by_folder[folder.id] = self._db.get_missing_artwork_paths(folder.id)
            if not root.exists():
                logger.warning("Watched folder does not exist: %s", root)
                continue
            for file_path in _discover_audio_files(root, cancel_event):
                discovered.append((folder, file_path))

        total = len(discovered)
        seen_paths_by_folder: dict[int, set[str]] = {f.id: set() for f in target_folders}
        batch: list[Track] = []
        artwork_updates: list[tuple[str, str]] = []
        folder_art_cache: dict[Path, str | None] = {}

        added = 0
        updated = 0
        skipped = 0
        failed = 0
        cancelled = False

        for idx, (folder, file_path) in enumerate(discovered, start=1):
            if cancel_event and cancel_event.is_set():
                cancelled = True
                break

            path_str = str(file_path)
            seen_paths_by_folder[folder.id].add(path_str)
            existing_map = existing_by_folder[folder.id]
            prev = existing_map.get(path_str)

            try:
                stat = file_path.stat()
            except OSError:
                failed += 1
                continue

            folder_root = Path(folder.path)
            if prev is not None and abs(prev[0] - stat.st_mtime) < 1e-3 and prev[1] == stat.st_size:
                if path_str in missing_art_by_folder[folder.id]:
                    art_hash = find_folder_artwork(
                        file_path.parent,
                        self._art_cache_dir,
                        folder_art_cache,
                        stop_dir=folder_root,
                    )
                    if art_hash is not None:
                        artwork_updates.append((art_hash, path_str))
                        updated += 1
                        if len(artwork_updates) >= _BATCH_SIZE:
                            self._db.update_tracks_artwork_batch(artwork_updates)
                            artwork_updates.clear()
                    else:
                        skipped += 1
                else:
                    skipped += 1
            else:
                track = extract_track_metadata(
                    file_path,
                    self._art_cache_dir,
                    folder_art_cache=folder_art_cache,
                    folder_id=folder.id,
                    stop_dir=folder_root,
                )
                if track is None:
                    failed += 1
                else:
                    batch.append(track)
                    if prev is None:
                        added += 1
                    else:
                        updated += 1
                    if len(batch) >= _BATCH_SIZE:
                        self._db.upsert_tracks_batch(batch)
                        batch.clear()

            if on_progress and (idx == 1 or idx == total or idx % 5 == 0):
                on_progress(
                    ScanProgress(
                        current_file=file_path.name,
                        processed=idx,
                        total=total,
                        added=added,
                        updated=updated,
                        skipped=skipped,
                        failed=failed,
                    )
                )

        if batch:
            self._db.upsert_tracks_batch(batch)
        if artwork_updates:
            self._db.update_tracks_artwork_batch(artwork_updates)

        removed = 0
        if not cancelled:
            stale_paths: list[str] = []
            for folder in target_folders:
                if not Path(folder.path).exists():
                    continue
                seen = seen_paths_by_folder.get(folder.id, set())
                for existing_path in existing_by_folder.get(folder.id, {}):
                    if existing_path not in seen:
                        stale_paths.append(existing_path)
            removed = self._db.delete_tracks_by_paths(stale_paths)

        return ScanResult(
            total_seen=total,
            added=added,
            updated=updated,
            skipped=skipped,
            removed=removed,
            failed=failed,
            cancelled=cancelled,
        )


class ScanWorker(QThread):
    """Background Qt thread running :class:`LibraryScanner`."""

    progress = pyqtSignal(object)
    finished_scan = pyqtSignal(object)
    error = pyqtSignal(str)

    def __init__(
        self,
        db: LibraryDatabase,
        art_cache_dir: Path,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._scanner = LibraryScanner(db, art_cache_dir)
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        try:
            result = self._scanner.scan_folders(
                on_progress=lambda prog: self.progress.emit(prog),
                cancel_event=self._cancel_event,
            )
            self.finished_scan.emit(result)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Library scan failed")
            self.error.emit(str(exc))
