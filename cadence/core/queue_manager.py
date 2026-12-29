"""Pure playback queue state machine with shuffle deck, repeat modes, and gapless sync."""

from __future__ import annotations

import random
from collections.abc import Sequence

from cadence.core.models import RepeatMode, Track


class QueueManager:
    """Manages ordered playback queue, shuffle order, and repeat state.

    Decoupled from both Qt and audio backends for straightforward unit testing.
    """

    def __init__(self, rng: random.Random | None = None) -> None:
        self._rng = rng or random.Random()
        self._tracks: list[Track] = []
        self._current_index: int = -1
        self._shuffle: bool = False
        self._repeat_mode: RepeatMode = RepeatMode.OFF
        self._shuffle_order: list[int] = []
        self._shuffle_pos: int = -1

    # ── Inspection ───────────────────────────────────────────────────────────

    @property
    def tracks(self) -> list[Track]:
        return list(self._tracks)

    @property
    def current_index(self) -> int:
        return self._current_index

    @property
    def shuffle(self) -> bool:
        return self._shuffle

    @property
    def repeat_mode(self) -> RepeatMode:
        return self._repeat_mode

    def __len__(self) -> int:
        return len(self._tracks)

    def current_track(self) -> Track | None:
        if 0 <= self._current_index < len(self._tracks):
            return self._tracks[self._current_index]
        return None

    def up_next(self) -> list[Track]:
        """Return tracks queued after the current item (respecting shuffle order)."""
        if not self._tracks or self._current_index < 0:
            return []
        if self._shuffle:
            if 0 <= self._shuffle_pos < len(self._shuffle_order):
                return [self._tracks[i] for i in self._shuffle_order[self._shuffle_pos + 1 :]]
            return []
        return list(self._tracks[self._current_index + 1 :])

    def ordered_queue(self) -> tuple[list[tuple[int, Track]], int]:
        """Return ``(entries, active_row)`` in playback order.

        Each entry is ``(queue_index, track)`` where ``queue_index`` is the
        track's index inside the underlying queue list.
        """
        if not self._tracks:
            return [], -1
        if self._shuffle:
            if not self._shuffle_order:
                self._rebuild_shuffle_order(anchor_index=self._current_index)
            entries = [(i, self._tracks[i]) for i in self._shuffle_order if 0 <= i < len(self._tracks)]
            active_row = -1
            if 0 <= self._shuffle_pos < len(entries) and entries[self._shuffle_pos][0] == self._current_index:
                active_row = self._shuffle_pos
            else:
                for row, (queue_idx, _track) in enumerate(entries):
                    if queue_idx == self._current_index:
                        active_row = row
                        break
            return entries, active_row
        entries = list(enumerate(self._tracks))
        active_row = self._current_index if 0 <= self._current_index < len(entries) else -1
        return entries, active_row

    # ── Mutations ────────────────────────────────────────────────────────────

    def set_queue(
        self,
        tracks: Sequence[Track],
        start_index: int = 0,
        random_start: bool = False,
    ) -> Track | None:
        self._tracks = list(tracks)
        if not self._tracks:
            self._current_index = -1
            self._shuffle_order = []
            self._shuffle_pos = -1
            return None
        if random_start and self._shuffle:
            self._current_index = self._rng.randrange(len(self._tracks))
        else:
            self._current_index = max(0, min(start_index, len(self._tracks) - 1))
        self._rebuild_shuffle_order(anchor_index=self._current_index)
        return self._tracks[self._current_index]

    def enqueue_next(self, track: Track) -> None:
        if not self._tracks or self._current_index < 0:
            self.set_queue([track], 0)
            return
        insert_idx = self._current_index + 1
        self._tracks.insert(insert_idx, track)
        # Shift existing shuffle indices >= insert_idx
        self._shuffle_order = [i + 1 if i >= insert_idx else i for i in self._shuffle_order]
        if self._shuffle:
            self._shuffle_order.insert(self._shuffle_pos + 1, insert_idx)
        else:
            self._shuffle_order.append(insert_idx)

    def enqueue_end(self, track: Track) -> None:
        if not self._tracks:
            self.set_queue([track], 0)
            return
        new_idx = len(self._tracks)
        self._tracks.append(track)
        self._shuffle_order.append(new_idx)

    def jump_to(self, index: int) -> Track | None:
        if not (0 <= index < len(self._tracks)):
            return None
        self._current_index = index
        if self._shuffle:
            if index in self._shuffle_order:
                self._shuffle_pos = self._shuffle_order.index(index)
            else:
                self._rebuild_shuffle_order(anchor_index=index)
        return self._tracks[self._current_index]

    def remove_at(self, index: int) -> bool:
        """Remove track at *index*. Returns True if the active track changed."""
        if not (0 <= index < len(self._tracks)):
            return False
        was_current = index == self._current_index
        old_spos = self._shuffle_pos
        self._tracks.pop(index)
        if not self._tracks:
            self._current_index = -1
            self._shuffle_order = []
            self._shuffle_pos = -1
            return True

        new_order: list[int] = []
        for i in self._shuffle_order:
            if i == index:
                continue
            new_order.append(i - 1 if i > index else i)
        self._shuffle_order = new_order

        if self._shuffle and was_current and self._shuffle_order:
            new_spos = min(max(old_spos, 0), len(self._shuffle_order) - 1)
            self._shuffle_pos = new_spos
            self._current_index = self._shuffle_order[new_spos]
            return True

        if index < self._current_index:
            self._current_index -= 1
        elif was_current:
            self._current_index = min(self._current_index, len(self._tracks) - 1)

        if self._shuffle_order:
            if self._current_index in self._shuffle_order:
                self._shuffle_pos = self._shuffle_order.index(self._current_index)
            else:
                self._shuffle_pos = 0
        else:
            self._shuffle_pos = -1
        return was_current

    def move_in_playback_order(self, from_row: int, to_row: int) -> None:
        """Move track between playback-order positions without re-randomizing shuffle."""
        if not self._shuffle:
            self.move(from_row, to_row)
            return
        if not self._tracks:
            return
        if not self._shuffle_order:
            self._rebuild_shuffle_order(anchor_index=self._current_index)
        n = len(self._shuffle_order)
        if not (0 <= from_row < n and 0 <= to_row < n) or from_row == to_row:
            return
        moved_idx = self._shuffle_order.pop(from_row)
        self._shuffle_order.insert(to_row, moved_idx)
        if self._current_index in self._shuffle_order:
            self._shuffle_pos = self._shuffle_order.index(self._current_index)
        else:
            self._shuffle_pos = 0

    def move(self, from_idx: int, to_idx: int) -> None:
        """Move track from *from_idx* to *to_idx*, updating current index safely."""
        if not (0 <= from_idx < len(self._tracks) and 0 <= to_idx < len(self._tracks)):
            return
        if from_idx == to_idx:
            return
        current_ref = self._current_index
        item = self._tracks.pop(from_idx)
        self._tracks.insert(to_idx, item)
        if current_ref == from_idx:
            self._current_index = to_idx
        elif from_idx < current_ref <= to_idx:
            self._current_index -= 1
        elif to_idx <= current_ref < from_idx:
            self._current_index += 1
        self._rebuild_shuffle_order(anchor_index=self._current_index)

    def clear(self) -> None:
        self._tracks.clear()
        self._current_index = -1
        self._shuffle_order.clear()
        self._shuffle_pos = -1

    # ── Modes ────────────────────────────────────────────────────────────────

    def set_shuffle(self, enabled: bool) -> None:
        self._shuffle = bool(enabled)
        if self._tracks and self._current_index >= 0:
            self._rebuild_shuffle_order(anchor_index=self._current_index)

    def set_repeat_mode(self, mode: RepeatMode) -> None:
        self._repeat_mode = mode

    def cycle_repeat(self) -> RepeatMode:
        self._repeat_mode = self._repeat_mode.next_mode()
        return self._repeat_mode

    # ── Navigation & Gapless Sync ────────────────────────────────────────────

    def _compute_next_index(self, manual: bool) -> tuple[int | None, int | None]:
        """Return ``(next_track_index, next_shuffle_pos)`` or ``(None, None)``."""
        if not self._tracks or self._current_index < 0:
            return None, None
        if not manual and self._repeat_mode == RepeatMode.ONE:
            return self._current_index, self._shuffle_pos

        if self._shuffle:
            if not self._shuffle_order:
                self._rebuild_shuffle_order(anchor_index=self._current_index)
            next_pos = self._shuffle_pos + 1
            if next_pos < len(self._shuffle_order):
                return self._shuffle_order[next_pos], next_pos
            if self._repeat_mode == RepeatMode.ALL or (manual and self._repeat_mode == RepeatMode.ONE):
                return self._shuffle_order[0], 0
            return None, None

        next_idx = self._current_index + 1
        if next_idx < len(self._tracks):
            return next_idx, None
        if self._repeat_mode == RepeatMode.ALL or (manual and self._repeat_mode == RepeatMode.ONE):
            return 0, None
        return None, None

    def peek_next(self) -> Track | None:
        """Peek at the track that will play automatically after the current track."""
        next_idx, _ = self._compute_next_index(manual=False)
        if next_idx is None:
            return None
        return self._tracks[next_idx]

    def commit_advance(self) -> Track | None:
        """Commit an automatic/gapless transition to the next track."""
        next_idx, next_spos = self._compute_next_index(manual=False)
        if next_idx is None:
            return None
        self._current_index = next_idx
        if self._shuffle and next_spos is not None:
            self._shuffle_pos = next_spos
        return self._tracks[self._current_index]

    def next_track(self, manual: bool = True) -> Track | None:
        next_idx, next_spos = self._compute_next_index(manual=manual)
        if next_idx is None:
            return None
        self._current_index = next_idx
        if self._shuffle and next_spos is not None:
            self._shuffle_pos = next_spos
        return self._tracks[self._current_index]

    def previous_track(self, current_pos_sec: float = 0.0) -> tuple[Track | None, bool]:
        """Return ``(track, restart_only)``.

        If more than 3 seconds into the active track, returns current track with
        ``restart_only=True`` matching classic hardware DAP transport behavior.
        """
        current = self.current_track()
        if current is None:
            return None, False
        if current_pos_sec > 3.0:
            return current, True

        if self._shuffle and self._shuffle_order:
            prev_pos = self._shuffle_pos - 1
            if prev_pos >= 0:
                self._shuffle_pos = prev_pos
                self._current_index = self._shuffle_order[prev_pos]
                return self._tracks[self._current_index], False
            if self._repeat_mode == RepeatMode.ALL:
                self._shuffle_pos = len(self._shuffle_order) - 1
                self._current_index = self._shuffle_order[self._shuffle_pos]
                return self._tracks[self._current_index], False
            return current, True

        prev_idx = self._current_index - 1
        if prev_idx >= 0:
            self._current_index = prev_idx
            return self._tracks[self._current_index], False
        if self._repeat_mode == RepeatMode.ALL:
            self._current_index = len(self._tracks) - 1
            return self._tracks[self._current_index], False
        return current, True

    def _rebuild_shuffle_order(self, anchor_index: int) -> None:
        indices = list(range(len(self._tracks)))
        if not indices:
            self._shuffle_order = []
            self._shuffle_pos = -1
            return
        if self._shuffle:
            if 0 <= anchor_index < len(indices):
                others = [i for i in indices if i != anchor_index]
                self._rng.shuffle(others)
                self._shuffle_order = [anchor_index, *others]
                self._shuffle_pos = 0
            else:
                self._rng.shuffle(indices)
                self._shuffle_order = indices
                self._shuffle_pos = 0
        else:
            self._shuffle_order = indices
            self._shuffle_pos = max(0, min(anchor_index, len(indices) - 1))
