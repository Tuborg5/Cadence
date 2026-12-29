"""SQLite persistence layer for library tracks, folders, playlists, settings, and queue."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections.abc import Iterable, Sequence
from pathlib import Path

from cadence.config import DEFAULT_SETTINGS
from cadence.core.models import (
    Album,
    Artist,
    FolderEntry,
    LibraryStats,
    Playlist,
    RepeatMode,
    Track,
)

_SORT_COLUMNS: dict[str, str] = {
    "track_number": "COALESCE(disc_number, 1), COALESCE(track_number, 9999), title COLLATE NOCASE",
    "title": "title COLLATE NOCASE",
    "artist": "artist COLLATE NOCASE, album COLLATE NOCASE, COALESCE(disc_number, 1), COALESCE(track_number, 9999)",
    "album": "album COLLATE NOCASE, COALESCE(disc_number, 1), COALESCE(track_number, 9999), title COLLATE NOCASE",
    "codec": "codec COLLATE NOCASE, COALESCE(bit_depth, 0) DESC, COALESCE(sample_rate, 0) DESC, title COLLATE NOCASE",
    "duration": "duration",
    "year": "COALESCE(year, 0), album COLLATE NOCASE, COALESCE(track_number, 9999)",
}


def _escape_like(query: str) -> str:
    """Escape SQL LIKE wildcards so literal user searches match accurately."""
    return query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _row_to_track(row: sqlite3.Row) -> Track:
    return Track(
        id=int(row["id"]),
        file_path=str(row["file_path"]),
        title=str(row["title"]),
        artist=str(row["artist"]),
        album_artist=str(row["album_artist"]),
        album=str(row["album"]),
        track_number=row["track_number"],
        disc_number=row["disc_number"],
        year=row["year"],
        genre=str(row["genre"] or ""),
        duration=float(row["duration"] or 0.0),
        codec=str(row["codec"] or "AUDIO"),
        sample_rate=row["sample_rate"],
        bit_depth=row["bit_depth"],
        bitrate=row["bitrate"],
        channels=row["channels"],
        file_size=int(row["file_size"] or 0),
        mtime=float(row["mtime"] or 0.0),
        artwork_hash=row["artwork_hash"],
        folder_id=row["folder_id"],
    )


class LibraryDatabase:
    """Thread-safe SQLite index for the local music library."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute("PRAGMA foreign_keys=ON;")
            self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS folders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                path TEXT UNIQUE NOT NULL,
                added_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS tracks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                file_path TEXT UNIQUE NOT NULL,
                folder_id INTEGER REFERENCES folders(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                artist TEXT NOT NULL,
                album_artist TEXT NOT NULL,
                album TEXT NOT NULL,
                track_number INTEGER,
                disc_number INTEGER,
                year INTEGER,
                genre TEXT NOT NULL DEFAULT '',
                duration REAL NOT NULL DEFAULT 0,
                codec TEXT NOT NULL DEFAULT 'AUDIO',
                sample_rate INTEGER,
                bit_depth INTEGER,
                bitrate INTEGER,
                channels INTEGER,
                file_size INTEGER NOT NULL DEFAULT 0,
                mtime REAL NOT NULL DEFAULT 0,
                artwork_hash TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_tracks_artist ON tracks(artist COLLATE NOCASE);
            CREATE INDEX IF NOT EXISTS idx_tracks_album ON tracks(album COLLATE NOCASE);
            CREATE INDEX IF NOT EXISTS idx_tracks_title ON tracks(title COLLATE NOCASE);
            CREATE INDEX IF NOT EXISTS idx_tracks_codec ON tracks(codec);
            CREATE INDEX IF NOT EXISTS idx_tracks_folder ON tracks(folder_id);

            CREATE TABLE IF NOT EXISTS playlists (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS playlist_tracks (
                playlist_id INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
                position INTEGER NOT NULL,
                track_id INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
                PRIMARY KEY (playlist_id, position)
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS queue_state (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                track_ids_json TEXT NOT NULL,
                current_index INTEGER NOT NULL,
                shuffle INTEGER NOT NULL,
                repeat_mode TEXT NOT NULL
            );
            """
        )
        for key, value in DEFAULT_SETTINGS.items():
            self._conn.execute(
                "INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)",
                (key, value),
            )
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ── Folders ──────────────────────────────────────────────────────────────

    def add_folder(self, folder_path: str | Path) -> FolderEntry:
        resolved = str(Path(folder_path).expanduser().resolve())
        now = time.time()
        with self._lock:
            self._conn.execute(
                "INSERT OR IGNORE INTO folders(path, added_at) VALUES (?, ?)",
                (resolved, now),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT id, path, added_at FROM folders WHERE path = ?",
                (resolved,),
            ).fetchone()
            assert row is not None
            return FolderEntry(id=int(row["id"]), path=str(row["path"]), added_at=float(row["added_at"]))

    def remove_folder(self, folder_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM folders WHERE id = ?", (folder_id,))
            self._conn.commit()

    def list_folders(self) -> list[FolderEntry]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, path, added_at FROM folders ORDER BY added_at ASC"
            ).fetchall()
            return [
                FolderEntry(id=int(r["id"]), path=str(r["path"]), added_at=float(r["added_at"]))
                for r in rows
            ]

    # ── Track Indexing ───────────────────────────────────────────────────────

    def get_file_index_map(self, folder_id: int | None = None) -> dict[str, tuple[float, int]]:
        """Map ``file_path -> (mtime, file_size)`` for incremental scanning."""
        with self._lock:
            if folder_id is not None:
                rows = self._conn.execute(
                    "SELECT file_path, mtime, file_size FROM tracks WHERE folder_id = ?",
                    (folder_id,),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT file_path, mtime, file_size FROM tracks"
                ).fetchall()
            return {
                str(r["file_path"]): (float(r["mtime"]), int(r["file_size"])) for r in rows
            }

    def get_missing_artwork_paths(self, folder_id: int | None = None) -> set[str]:
        """Return ``file_path`` values for tracks currently missing ``artwork_hash``."""
        with self._lock:
            if folder_id is not None:
                rows = self._conn.execute(
                    "SELECT file_path FROM tracks WHERE folder_id = ? AND (artwork_hash IS NULL OR artwork_hash = '')",
                    (folder_id,),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT file_path FROM tracks WHERE artwork_hash IS NULL OR artwork_hash = ''"
                ).fetchall()
            return {str(r["file_path"]) for r in rows}

    def update_tracks_artwork_batch(self, updates: Sequence[tuple[str, str]]) -> None:
        """Persist discovered artwork hashes for existing tracks: ``(artwork_hash, file_path)``."""
        if not updates:
            return
        with self._lock:
            self._conn.executemany(
                "UPDATE tracks SET artwork_hash = ? WHERE file_path = ?",
                updates,
            )
            self._conn.commit()

    def upsert_tracks_batch(self, tracks: Sequence[Track]) -> None:
        if not tracks:
            return
        with self._lock:
            self._conn.executemany(
                """
                INSERT INTO tracks (
                    file_path, folder_id, title, artist, album_artist, album,
                    track_number, disc_number, year, genre, duration, codec,
                    sample_rate, bit_depth, bitrate, channels, file_size, mtime,
                    artwork_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(file_path) DO UPDATE SET
                    folder_id = excluded.folder_id,
                    title = excluded.title,
                    artist = excluded.artist,
                    album_artist = excluded.album_artist,
                    album = excluded.album,
                    track_number = excluded.track_number,
                    disc_number = excluded.disc_number,
                    year = excluded.year,
                    genre = excluded.genre,
                    duration = excluded.duration,
                    codec = excluded.codec,
                    sample_rate = excluded.sample_rate,
                    bit_depth = excluded.bit_depth,
                    bitrate = excluded.bitrate,
                    channels = excluded.channels,
                    file_size = excluded.file_size,
                    mtime = excluded.mtime,
                    artwork_hash = excluded.artwork_hash
                """,
                [
                    (
                        t.file_path,
                        t.folder_id,
                        t.title,
                        t.artist,
                        t.album_artist,
                        t.album,
                        t.track_number,
                        t.disc_number,
                        t.year,
                        t.genre,
                        t.duration,
                        t.codec,
                        t.sample_rate,
                        t.bit_depth,
                        t.bitrate,
                        t.channels,
                        t.file_size,
                        t.mtime,
                        t.artwork_hash,
                    )
                    for t in tracks
                ],
            )
            self._conn.commit()

    def delete_tracks_by_paths(self, paths: Iterable[str]) -> int:
        path_list = list(paths)
        if not path_list:
            return 0
        with self._lock:
            deleted = 0
            for chunk_start in range(0, len(path_list), 500):
                chunk = path_list[chunk_start : chunk_start + 500]
                placeholders = ",".join("?" for _ in chunk)
                cur = self._conn.execute(
                    f"DELETE FROM tracks WHERE file_path IN ({placeholders})",
                    chunk,
                )
                deleted += cur.rowcount if cur.rowcount > 0 else 0
            self._conn.commit()
            return deleted

    # ── Library Queries ──────────────────────────────────────────────────────

    def get_tracks(
        self,
        search: str = "",
        sort_by: str = "artist",
        sort_desc: bool = False,
        album: str | None = None,
        artist: str | None = None,
        codec: str | None = None,
    ) -> list[Track]:
        clauses: list[str] = []
        params: list[object] = []

        q = search.strip()
        if q:
            like = f"%{_escape_like(q)}%"
            clauses.append(
                "(title LIKE ? ESCAPE '\\' OR artist LIKE ? ESCAPE '\\' OR album LIKE ? ESCAPE '\\' "
                "OR album_artist LIKE ? ESCAPE '\\' OR genre LIKE ? ESCAPE '\\' OR codec LIKE ? ESCAPE '\\')"
            )
            params.extend([like, like, like, like, like, like])

        if album is not None:
            clauses.append("album = ? COLLATE NOCASE")
            params.append(album)

        if artist is not None:
            clauses.append("(artist = ? COLLATE NOCASE OR album_artist = ? COLLATE NOCASE)")
            params.extend([artist, artist])

        if codec is not None:
            clauses.append("codec = ? COLLATE NOCASE")
            params.append(codec)

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        order_expr = _SORT_COLUMNS.get(sort_by, _SORT_COLUMNS["artist"])
        if sort_desc:
            order_parts = [part.strip() for part in order_expr.split(",")]
            primary = order_parts[0]
            if primary.upper().endswith(" DESC"):
                order_parts[0] = primary[:-5] + " ASC"
            elif primary.upper().endswith(" ASC"):
                order_parts[0] = primary[:-4] + " DESC"
            else:
                order_parts[0] = primary + " DESC"
            order_expr = ", ".join(order_parts)

        sql = f"SELECT * FROM tracks {where} ORDER BY {order_expr}"
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
            return [_row_to_track(r) for r in rows]

    def get_track_by_id(self, track_id: int) -> Track | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM tracks WHERE id = ?", (track_id,)).fetchone()
            return _row_to_track(row) if row is not None else None

    def get_tracks_by_ids(self, track_ids: Sequence[int]) -> list[Track]:
        if not track_ids:
            return []
        unique_ids = list(dict.fromkeys(track_ids))
        by_id: dict[int, Track] = {}
        with self._lock:
            for chunk_start in range(0, len(unique_ids), 500):
                chunk = unique_ids[chunk_start : chunk_start + 500]
                placeholders = ",".join("?" for _ in chunk)
                rows = self._conn.execute(
                    f"SELECT * FROM tracks WHERE id IN ({placeholders})",
                    chunk,
                ).fetchall()
                for r in rows:
                    by_id[int(r["id"])] = _row_to_track(r)
        return [by_id[tid] for tid in track_ids if tid in by_id]

    def get_albums(self, search: str = "", artist: str | None = None) -> list[Album]:
        clauses: list[str] = []
        params: list[object] = []
        q = search.strip()
        if q:
            like = f"%{_escape_like(q)}%"
            clauses.append(
                "(album LIKE ? ESCAPE '\\' OR album_artist LIKE ? ESCAPE '\\' OR artist LIKE ? ESCAPE '\\')"
            )
            params.extend([like, like, like])
        if artist is not None:
            clauses.append("(album_artist = ? COLLATE NOCASE OR artist = ? COLLATE NOCASE)")
            params.extend([artist, artist])

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT
                album,
                COALESCE(NULLIF(album_artist, ''), artist) AS display_artist,
                MAX(year) AS year,
                COUNT(*) AS track_count,
                SUM(duration) AS total_duration,
                MAX(artwork_hash) AS artwork_hash,
                MAX(CASE WHEN COALESCE(bit_depth, 0) >= 24 OR COALESCE(sample_rate, 0) > 48000 THEN 1 ELSE 0 END) AS is_hires,
                GROUP_CONCAT(DISTINCT codec) AS codecs,
                MAX(bit_depth) AS max_bit_depth,
                MAX(sample_rate) AS max_sample_rate
            FROM tracks
            {where}
            GROUP BY album COLLATE NOCASE, COALESCE(NULLIF(album_artist, ''), artist) COLLATE NOCASE
            ORDER BY album COLLATE NOCASE ASC
        """
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()

        albums: list[Album] = []
        for r in rows:
            codecs = str(r["codecs"] or "").split(",")
            primary_codec = codecs[0] if codecs else "AUDIO"
            max_bd = r["max_bit_depth"]
            max_sr = r["max_sample_rate"]
            if max_bd and max_sr:
                khz = max_sr / 1000.0
                khz_str = f"{int(khz)}" if khz.is_integer() else f"{khz:.1f}"
                summary = f"{primary_codec} {max_bd}/{khz_str}"
            else:
                summary = primary_codec
            albums.append(
                Album(
                    album=str(r["album"]),
                    artist=str(r["display_artist"]),
                    year=r["year"],
                    track_count=int(r["track_count"]),
                    total_duration=float(r["total_duration"] or 0.0),
                    artwork_hash=r["artwork_hash"],
                    codec_summary=summary,
                    is_hires=bool(r["is_hires"]),
                )
            )
        return albums

    def get_artists(self, search: str = "") -> list[Artist]:
        clauses: list[str] = []
        params: list[object] = []
        q = search.strip()
        if q:
            like = f"%{_escape_like(q)}%"
            clauses.append("(album_artist LIKE ? ESCAPE '\\' OR artist LIKE ? ESCAPE '\\')")
            params.extend([like, like])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT
                COALESCE(NULLIF(album_artist, ''), artist) AS name,
                COUNT(DISTINCT album) AS album_count,
                COUNT(*) AS track_count,
                MAX(artwork_hash) AS artwork_hash
            FROM tracks
            {where}
            GROUP BY name COLLATE NOCASE
            ORDER BY name COLLATE NOCASE ASC
        """
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [
            Artist(
                name=str(r["name"]),
                album_count=int(r["album_count"]),
                track_count=int(r["track_count"]),
                artwork_hash=r["artwork_hash"],
            )
            for r in rows
        ]

    def get_library_stats(self) -> LibraryStats:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT
                    COUNT(*) AS track_count,
                    COUNT(DISTINCT LOWER(album) || char(31) || LOWER(COALESCE(NULLIF(album_artist, ''), artist))) AS album_count,
                    COUNT(DISTINCT LOWER(COALESCE(NULLIF(album_artist, ''), artist))) AS artist_count,
                    COALESCE(SUM(duration), 0) AS total_duration,
                    SUM(CASE WHEN COALESCE(bit_depth, 0) >= 24 OR COALESCE(sample_rate, 0) > 48000 THEN 1 ELSE 0 END) AS hires_count
                FROM tracks
                """
            ).fetchone()
        assert row is not None
        return LibraryStats(
            track_count=int(row["track_count"] or 0),
            album_count=int(row["album_count"] or 0),
            artist_count=int(row["artist_count"] or 0),
            total_duration=float(row["total_duration"] or 0.0),
            hires_count=int(row["hires_count"] or 0),
        )

    # ── Playlists ────────────────────────────────────────────────────────────

    def list_playlists(self) -> list[Playlist]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT
                    p.id,
                    p.name,
                    p.created_at,
                    p.updated_at,
                    COUNT(pt.track_id) AS track_count,
                    COALESCE(SUM(t.duration), 0) AS total_duration
                FROM playlists p
                LEFT JOIN playlist_tracks pt ON pt.playlist_id = p.id
                LEFT JOIN tracks t ON t.id = pt.track_id
                GROUP BY p.id
                ORDER BY p.name COLLATE NOCASE ASC
                """
            ).fetchall()
        return [
            Playlist(
                id=int(r["id"]),
                name=str(r["name"]),
                track_count=int(r["track_count"] or 0),
                total_duration=float(r["total_duration"] or 0.0),
                created_at=float(r["created_at"]),
                updated_at=float(r["updated_at"]),
            )
            for r in rows
        ]

    def get_playlist(self, playlist_id: int) -> Playlist | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT
                    p.id,
                    p.name,
                    p.created_at,
                    p.updated_at,
                    COUNT(pt.track_id) AS track_count,
                    COALESCE(SUM(t.duration), 0) AS total_duration
                FROM playlists p
                LEFT JOIN playlist_tracks pt ON pt.playlist_id = p.id
                LEFT JOIN tracks t ON t.id = pt.track_id
                WHERE p.id = ?
                GROUP BY p.id
                """,
                (playlist_id,),
            ).fetchone()
        if row is None:
            return None
        return Playlist(
            id=int(row["id"]),
            name=str(row["name"]),
            track_count=int(row["track_count"] or 0),
            total_duration=float(row["total_duration"] or 0.0),
            created_at=float(row["created_at"]),
            updated_at=float(row["updated_at"]),
        )

    def create_playlist(self, name: str) -> Playlist:
        clean = name.strip()
        if not clean:
            raise ValueError("Playlist name cannot be empty.")
        now = time.time()
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO playlists(name, created_at, updated_at) VALUES (?, ?, ?)",
                (clean, now, now),
            )
            self._conn.commit()
            pid = int(cur.lastrowid or 0)
        return Playlist(id=pid, name=clean, created_at=now, updated_at=now)

    def rename_playlist(self, playlist_id: int, new_name: str) -> None:
        clean = new_name.strip()
        if not clean:
            raise ValueError("Playlist name cannot be empty.")
        with self._lock:
            self._conn.execute(
                "UPDATE playlists SET name = ?, updated_at = ? WHERE id = ?",
                (clean, time.time(), playlist_id),
            )
            self._conn.commit()

    def delete_playlist(self, playlist_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM playlists WHERE id = ?", (playlist_id,))
            self._conn.commit()

    def get_playlist_tracks(self, playlist_id: int) -> list[Track]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT t.*
                FROM playlist_tracks pt
                JOIN tracks t ON t.id = pt.track_id
                WHERE pt.playlist_id = ?
                ORDER BY pt.position ASC
                """,
                (playlist_id,),
            ).fetchall()
        return [_row_to_track(r) for r in rows]

    def add_tracks_to_playlist(self, playlist_id: int, track_ids: Sequence[int]) -> None:
        if not track_ids:
            return
        with self._lock:
            row = self._conn.execute(
                "SELECT COALESCE(MAX(position), -1) AS max_pos FROM playlist_tracks WHERE playlist_id = ?",
                (playlist_id,),
            ).fetchone()
            start_pos = int(row["max_pos"]) + 1 if row else 0
            self._conn.executemany(
                "INSERT INTO playlist_tracks(playlist_id, position, track_id) VALUES (?, ?, ?)",
                [(playlist_id, start_pos + idx, tid) for idx, tid in enumerate(track_ids)],
            )
            self._conn.execute(
                "UPDATE playlists SET updated_at = ? WHERE id = ?",
                (time.time(), playlist_id),
            )
            self._conn.commit()

    def remove_playlist_track_at(self, playlist_id: int, position: int) -> None:
        tracks = self.get_playlist_tracks(playlist_id)
        if 0 <= position < len(tracks):
            remaining_ids = [t.id for i, t in enumerate(tracks) if i != position and t.id is not None]
            self.reorder_playlist(playlist_id, remaining_ids)

    def reorder_playlist(self, playlist_id: int, ordered_track_ids: Sequence[int]) -> None:
        """Atomically replace a playlist's track ordering."""
        with self._lock:
            self._conn.execute("DELETE FROM playlist_tracks WHERE playlist_id = ?", (playlist_id,))
            self._conn.executemany(
                "INSERT INTO playlist_tracks(playlist_id, position, track_id) VALUES (?, ?, ?)",
                [(playlist_id, idx, tid) for idx, tid in enumerate(ordered_track_ids)],
            )
            self._conn.execute(
                "UPDATE playlists SET updated_at = ? WHERE id = ?",
                (time.time(), playlist_id),
            )
            self._conn.commit()

    # ── Settings & Queue State ───────────────────────────────────────────────

    def get_setting(self, key: str, default: str = "") -> str:
        with self._lock:
            row = self._conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
            return str(row["value"]) if row is not None else default

    def set_setting(self, key: str, value: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
            self._conn.commit()

    def get_all_settings(self) -> dict[str, str]:
        with self._lock:
            rows = self._conn.execute("SELECT key, value FROM settings").fetchall()
            return {str(r["key"]): str(r["value"]) for r in rows}

    def save_queue_state(
        self,
        track_ids: Sequence[int],
        current_index: int,
        shuffle: bool,
        repeat_mode: RepeatMode,
    ) -> None:
        payload = json.dumps(list(track_ids))
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO queue_state(id, track_ids_json, current_index, shuffle, repeat_mode)
                VALUES (1, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    track_ids_json = excluded.track_ids_json,
                    current_index = excluded.current_index,
                    shuffle = excluded.shuffle,
                    repeat_mode = excluded.repeat_mode
                """,
                (payload, current_index, 1 if shuffle else 0, repeat_mode.value),
            )
            self._conn.commit()

    def load_queue_state(self) -> tuple[list[int], int, bool, RepeatMode]:
        with self._lock:
            row = self._conn.execute(
                "SELECT track_ids_json, current_index, shuffle, repeat_mode FROM queue_state WHERE id = 1"
            ).fetchone()
        if row is None:
            return [], -1, False, RepeatMode.OFF
        try:
            raw_ids = json.loads(str(row["track_ids_json"]))
            ids = [int(x) for x in raw_ids if isinstance(x, int)]
        except (ValueError, TypeError):
            ids = []
        try:
            repeat = RepeatMode(str(row["repeat_mode"]))
        except ValueError:
            repeat = RepeatMode.OFF
        return ids, int(row["current_index"]), bool(row["shuffle"]), repeat
