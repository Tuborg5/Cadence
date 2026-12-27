"""Unit tests for QueueManager shuffle, repeat Off/All/One, move, and gapless peek/commit."""

from __future__ import annotations

import random
import unittest

from cadence.core.models import RepeatMode, Track
from cadence.core.queue_manager import QueueManager


def _trk(i: int) -> Track:
    return Track(
        id=i,
        file_path=f"/music/{i}.flac",
        title=f"Track {i}",
        artist="Artist",
        album_artist="Artist",
        album="Album",
        track_number=i,
        duration=180.0,
        codec="FLAC",
    )


class QueueManagerTests(unittest.TestCase):
    def test_linear_navigation_and_repeat_modes(self) -> None:
        qm = QueueManager()
        qm.set_queue([_trk(1), _trk(2), _trk(3)], start_index=0)
        self.assertEqual(qm.peek_next().id, 2)  # type: ignore[union-attr]
        self.assertEqual(qm.commit_advance().id, 2)  # type: ignore[union-attr]
        self.assertEqual(qm.commit_advance().id, 3)  # type: ignore[union-attr]
        self.assertIsNone(qm.peek_next())
        self.assertIsNone(qm.next_track(manual=False))

        # Repeat ALL wraps seamlessly
        qm.set_repeat_mode(RepeatMode.ALL)
        self.assertEqual(qm.peek_next().id, 1)  # type: ignore[union-attr]
        self.assertEqual(qm.commit_advance().id, 1)  # type: ignore[union-attr]

        # Repeat ONE repeats current on auto, advances on manual
        qm.set_repeat_mode(RepeatMode.ONE)
        self.assertEqual(qm.peek_next().id, 1)  # type: ignore[union-attr]
        self.assertEqual(qm.next_track(manual=False).id, 1)  # type: ignore[union-attr]
        self.assertEqual(qm.next_track(manual=True).id, 2)  # type: ignore[union-attr]

    def test_previous_restart_threshold(self) -> None:
        qm = QueueManager()
        qm.set_queue([_trk(1), _trk(2)], start_index=1)
        trk, restart = qm.previous_track(current_pos_sec=5.0)
        self.assertEqual(trk.id, 2)  # type: ignore[union-attr]
        self.assertTrue(restart)

        trk, restart = qm.previous_track(current_pos_sec=1.0)
        self.assertEqual(trk.id, 1)  # type: ignore[union-attr]
        self.assertFalse(restart)

    def test_shuffle_and_move_preserve_current(self) -> None:
        qm = QueueManager(rng=random.Random(42))
        qm.set_queue([_trk(1), _trk(2), _trk(3), _trk(4)], start_index=1)
        qm.set_shuffle(True)
        self.assertEqual(qm.current_track().id, 2)  # type: ignore[union-attr]
        seen = {qm.current_track().id}  # type: ignore[union-attr]
        for _ in range(3):
            nxt = qm.commit_advance()
            assert nxt is not None
            seen.add(nxt.id)
        self.assertEqual(seen, {1, 2, 3, 4})

        # Reorder moves preserve active track identity
        qm.set_shuffle(False)
        active = qm.current_track()
        assert active is not None
        qm.move(qm.current_index, 0)
        self.assertEqual(qm.current_index, 0)
        self.assertEqual(qm.current_track().id, active.id)  # type: ignore[union-attr]
