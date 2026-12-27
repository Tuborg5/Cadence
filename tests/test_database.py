"""Tests for SQLite LibraryDatabase persistence, search, playlists, and queue state."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from cadence.core.models import RepeatMode, Track
from cadence.library.database import LibraryDatabase


def _sample_track(path: str, title: str, artist: str, album: str, num: int, codec: str = "FLAC") -> Track:
    return Track(
        id=None,
        file_path=path,
        title=title,
        artist=artist,
        album_artist=artist,
        album=album,
        track_number=num,
        duration=120.0 + num,
        codec=codec,
        sample_rate=96000 if codec == "FLAC" else 44100,
        bit_depth=24 if codec == "FLAC" else None,
        bitrate=2800000 if codec == "FLAC" else 320000,
        channels=2,
        file_size=1024 * num,
        mtime=1000.0 + num,
    )


class DatabaseTests(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.db = LibraryDatabase(Path(self._td.name) / "lib.db")
        self.folder = self.db.add_folder(self._td.name)
        tracks = [
            _sample_track("/m/a1.flac", "Alpha", "Klang", "Disk 1", 1, "FLAC"),
            _sample_track("/m/a2.flac", "Beta", "Klang", "Disk 1", 2, "FLAC"),
            _sample_track("/m/b1.mp3", "Gamma", "Pulse", "Radio", 1, "MP3"),
        ]
        for t in tracks:
            t.folder_id = self.folder.id
        self.db.upsert_tracks_batch(tracks)
        self.tracks = self.db.get_tracks(sort_by="title")

    def tearDown(self) -> None:
        self.db.close()
        self._td.cleanup()

    def test_search_and_aggregations(self) -> None:
        self.assertEqual(len(self.db.get_tracks(search="Beta")), 1)
        self.assertEqual(len(self.db.get_tracks(search="MP3")), 1)
        albums = self.db.get_albums()
        self.assertEqual(len(albums), 2)
        artists = self.db.get_artists()
        self.assertEqual(len(artists), 2)
        stats = self.db.get_library_stats()
        self.assertEqual(stats.track_count, 3)
        self.assertEqual(stats.hires_count, 2)

    def test_playlist_crud_and_reorder(self) -> None:
        pl = self.db.create_playlist("Reference Mix")
        ids = [t.id for t in self.tracks if t.id is not None]
        self.db.add_tracks_to_playlist(pl.id, ids)
        loaded = self.db.get_playlist_tracks(pl.id)
        self.assertEqual([t.title for t in loaded], ["Alpha", "Beta", "Gamma"])

        # Reorder Gamma -> Alpha -> Beta
        self.db.reorder_playlist(pl.id, [ids[2], ids[0], ids[1]])
        reordered = self.db.get_playlist_tracks(pl.id)
        self.assertEqual([t.title for t in reordered], ["Gamma", "Alpha", "Beta"])

        # Remove middle
        self.db.remove_playlist_track_at(pl.id, 1)
        self.assertEqual([t.title for t in self.db.get_playlist_tracks(pl.id)], ["Gamma", "Beta"])

        # Rename & delete
        self.db.rename_playlist(pl.id, "Master Mix")
        updated = self.db.get_playlist(pl.id)
        assert updated is not None
        self.assertEqual(updated.name, "Master Mix")
        self.db.delete_playlist(pl.id)
        self.assertIsNone(self.db.get_playlist(pl.id))

    def test_queue_and_settings_persistence(self) -> None:
        ids = [t.id for t in self.tracks if t.id is not None]
        self.db.save_queue_state(ids, 1, True, RepeatMode.ALL)
        got_ids, idx, shuf, rep = self.db.load_queue_state()
        self.assertEqual(got_ids, ids)
        self.assertEqual(idx, 1)
        self.assertTrue(shuf)
        self.assertEqual(rep, RepeatMode.ALL)

        self.db.set_setting("theme", "aluminum")
        self.assertEqual(self.db.get_setting("theme"), "aluminum")
