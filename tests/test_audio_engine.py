"""Real native libmpv integration tests using ao='null' (no audio hardware required)."""

from __future__ import annotations

import tempfile
import threading
import time
import unittest
from pathlib import Path

from cadence.audio.mpv_engine import MpvAudioEngine
from cadence.core.models import PlaybackState
from tests.helpers import (
    create_alac_track,
    create_flac_track,
    create_mp3_track,
    create_ogg_track,
    create_wav_track,
)


class MpvAudioEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)
        self.engine = MpvAudioEngine(audio_output="null")

    def tearDown(self) -> None:
        self.engine.shutdown()
        self._td.cleanup()

    def test_hires_96khz_and_controls(self) -> None:
        flac = create_flac_track(
            self.root / "hires.flac",
            title="HiRes",
            artist="Test",
            album="Ref",
            sample_rate=96000,
            bits=24,
            duration=1.2,
        )
        states: list[PlaybackState] = []
        self.engine.on_state_change = lambda s: states.append(s)
        self.engine.play(str(flac))

        deadline = time.monotonic() + 3.0
        specs = self.engine.get_output_specs()
        while time.monotonic() < deadline and specs.sample_rate is None:
            time.sleep(0.05)
            specs = self.engine.get_output_specs()

        self.assertEqual(specs.sample_rate, 96000)
        self.assertIn(PlaybackState.PLAYING, states)

        self.engine.pause()
        time.sleep(0.15)
        self.assertIn(PlaybackState.PAUSED, states)

        self.engine.resume()
        self.engine.seek(0.4)
        self.engine.set_volume(55)
        self.engine.set_mute(True)
        self.engine.set_mute(False)
        self.engine.stop()
        time.sleep(0.1)
        self.assertEqual(states[-1], PlaybackState.STOPPED)

    def test_gapless_transition_advances_cleanly(self) -> None:
        t1 = create_flac_track(
            self.root / "g1.flac",
            title="One",
            artist="Gap",
            album="Test",
            sample_rate=44100,
            bits=16,
            duration=0.45,
        )
        t2 = create_flac_track(
            self.root / "g2.flac",
            title="Two",
            artist="Gap",
            album="Test",
            sample_rate=44100,
            bits=16,
            duration=0.45,
            freq=554,
        )
        advanced = threading.Event()
        adv_count = [0]

        def on_adv() -> None:
            adv_count[0] += 1
            # Simulate controller pruning finished track 0 and setting next=None
            self.engine.set_next_track(None)
            advanced.set()

        self.engine.on_gapless_advance = on_adv
        self.engine.set_gapless(True)
        self.engine.play(str(t1))
        self.engine.set_next_track(str(t2))

        self.assertTrue(advanced.wait(timeout=4.0), "Gapless transition did not fire")
        time.sleep(0.25)
        # Pruning entry 0 (1 -> 0) must NOT fire a duplicate advance
        self.assertEqual(adv_count[0], 1)

    def test_plays_all_supported_formats_and_handles_corrupt_file(self) -> None:
        files = [
            create_wav_track(self.root / "a.wav", title="W", artist="A", album="B", duration=0.35),
            create_alac_track(self.root / "a.m4a", title="AL", artist="A", album="B", duration=0.35),
            create_mp3_track(self.root / "a.mp3", title="M", artist="A", album="B", duration=0.35),
            create_ogg_track(self.root / "a.ogg", title="O", artist="A", album="B", duration=0.35),
        ]
        errors: list[str] = []
        self.engine.on_error = lambda msg: errors.append(msg)
        for path in files:
            self.engine.play(str(path))
            time.sleep(0.2)
            self.assertEqual(errors, [], f"Unexpected error playing {path.name}: {errors}")

        corrupt = self.root / "corrupt.flac"
        corrupt.write_bytes(b"corrupt audio payload")
        err_ev = threading.Event()
        self.engine.on_error = lambda msg: (errors.append(msg), err_ev.set())
        self.engine.play(str(corrupt))
        self.assertTrue(err_ev.wait(timeout=3.0))
        self.assertTrue(len(errors) >= 1)
