"""Real native libmpv integration tests using ao='null' (no audio hardware required)."""

from __future__ import annotations

import json
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from cadence.audio.base import AudioBackendError
from cadence.audio.factory import NullAudioEngine, create_audio_engine
from cadence.audio.mpv_engine import MpvAudioEngine, _load_libmpv
from cadence.audio.mpv_ipc_engine import MpvIpcAudioEngine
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

        def on_corrupt_err(msg: str) -> None:
            errors.append(msg)
            err_ev.set()

        self.engine.on_error = on_corrupt_err
        self.engine.play(str(corrupt))
        self.assertTrue(err_ev.wait(timeout=3.0))
        self.assertTrue(len(errors) >= 1)


class AudioFallbackAndIpcTests(unittest.TestCase):
    def test_load_libmpv_preserves_symbol_error_over_missing_file(self) -> None:
        def fake_cdll(name: str) -> Any:
            if name == "libmpv.so.2":
                raise OSError("libmpv.so.2: undefined symbol: av_foo_bar")
            raise OSError(f"{name}: cannot open shared object file: No such file or directory")

        with (
            patch("cadence.audio.mpv_engine.ctypes.CDLL", side_effect=fake_cdll),
            patch("cadence.audio.mpv_engine.ctypes.util.find_library", return_value=None),
        ):
            with self.assertRaises(AudioBackendError) as ctx:
                _load_libmpv()

        msg = str(ctx.exception)
        self.assertIn("undefined symbol: av_foo_bar", msg)
        self.assertIn("libmpv.so.2", msg)

    def test_factory_fallback_chain_and_null_reason(self) -> None:
        call_order: list[str] = []

        class FailingMpv:
            def __init__(self, audio_output: str | None = None) -> None:
                call_order.append("mpv")
                raise AudioBackendError("libmpv ABI mismatch")

        class FakeIpc:
            def __init__(self, audio_output: str | None = None) -> None:
                call_order.append("mpv_ipc")

            @property
            def backend_name(self) -> str:
                return "mpv IPC (subprocess)"

        with (
            patch("cadence.audio.mpv_engine.MpvAudioEngine", FailingMpv),
            patch("cadence.audio.mpv_ipc_engine.MpvIpcAudioEngine", FakeIpc),
        ):
            eng = create_audio_engine()

        self.assertEqual(call_order, ["mpv", "mpv_ipc"])
        self.assertEqual(eng.backend_name, "mpv IPC (subprocess)")

        call_order.clear()

        class FailingIpc:
            def __init__(self, audio_output: str | None = None) -> None:
                call_order.append("mpv_ipc")
                raise AudioBackendError("mpv binary missing")

        class FailingGst:
            def __init__(self) -> None:
                call_order.append("gst")
                raise AudioBackendError("gi unavailable")

        with (
            patch("cadence.audio.mpv_engine.MpvAudioEngine", FailingMpv),
            patch("cadence.audio.mpv_ipc_engine.MpvIpcAudioEngine", FailingIpc),
            patch("cadence.audio.gst_engine.GStreamerAudioEngine", FailingGst),
        ):
            null_eng = create_audio_engine()

        self.assertIsInstance(null_eng, NullAudioEngine)
        self.assertEqual(call_order, ["mpv", "mpv_ipc", "gst"])
        captured_errors: list[str] = []
        null_eng.on_error = captured_errors.append
        null_eng.play("/tmp/song.flac")
        self.assertEqual(len(captured_errors), 1)
        self.assertIn("libmpv ABI mismatch", captured_errors[0])
        self.assertIn("mpv binary missing", captured_errors[0])
        self.assertIn("gi unavailable", captured_errors[0])

    def test_mpv_ipc_engine_commands_and_events(self) -> None:
        if sys.platform == "win32":
            self.skipTest("Unix socket IPC test is POSIX-only")
        af_unix = getattr(socket, "AF_UNIX", None)
        if af_unix is None:
            self.skipTest("AF_UNIX unavailable")

        with tempfile.TemporaryDirectory() as td:
            sock_path = Path(td) / "mock_mpv.sock"
            received: list[dict[str, Any]] = []
            props: dict[str, Any] = {
                "playlist-count": 1,
                "playlist-pos": 0,
                "audio-params/samplerate": 96000,
                "audio-params/channel-count": 2,
                "audio-params/format": "s32",
            }
            server = socket.socket(af_unix, socket.SOCK_STREAM)
            server.bind(str(sock_path))
            server.listen(1)
            stop_server = threading.Event()
            connected_ev = threading.Event()
            client_box: list[socket.socket] = []

            def send_event(obj: dict[str, Any]) -> None:
                self.assertTrue(connected_ev.wait(timeout=2.0))
                client_box[0].sendall((json.dumps(obj) + "\n").encode("utf-8"))

            def serve() -> None:
                conn, _ = server.accept()
                client_box.append(conn)
                connected_ev.set()
                conn.settimeout(0.2)
                buf = b""
                try:
                    while not stop_server.is_set():
                        try:
                            data = conn.recv(65536)
                        except socket.timeout:
                            continue
                        except OSError:
                            break
                        if not data:
                            break
                        buf += data
                        while b"\n" in buf:
                            line, buf = buf.split(b"\n", 1)
                            msg = json.loads(line.decode("utf-8"))
                            received.append(msg)
                            cmd = msg.get("command", [])
                            req_id = msg.get("request_id")
                            if req_id is not None:
                                reply: dict[str, Any] = {"request_id": req_id, "error": "success"}
                                if cmd and cmd[0] == "get_property":
                                    reply["data"] = props.get(cmd[1])
                                elif cmd and cmd[0] == "loadfile" and len(cmd) >= 3 and cmd[2] == "append":
                                    props["playlist-count"] = 2
                                    props["playlist/1/filename"] = cmd[1]
                                conn.sendall((json.dumps(reply) + "\n").encode("utf-8"))
                            if cmd == ["quit"]:
                                return
                finally:
                    conn.close()
                    server.close()

            srv_thread = threading.Thread(target=serve, daemon=True)
            srv_thread.start()

            engine = MpvIpcAudioEngine(ipc_socket_path=str(sock_path))
            states: list[PlaybackState] = []
            errors: list[str] = []
            positions: list[tuple[float, float]] = []
            adv_ev = threading.Event()
            eof_ev = threading.Event()
            err_ev = threading.Event()

            engine.on_state_change = states.append

            def on_err(msg: str) -> None:
                errors.append(msg)
                err_ev.set()

            engine.on_error = on_err
            engine.on_position = lambda p, d: positions.append((p, d))
            engine.on_gapless_advance = adv_ev.set
            engine.on_track_finished = eof_ev.set

            try:
                engine.play("/music/a.flac")
                send_event({"event": "file-loaded"})
                send_event({"event": "property-change", "name": "duration", "data": 120.0})
                send_event({"event": "property-change", "name": "time-pos", "data": 5.5})
                engine.set_next_track("/music/b.flac")

                specs = engine.get_output_specs()
                self.assertEqual(specs.sample_rate, 96000)
                self.assertEqual(specs.channels, 2)
                self.assertEqual(specs.sample_format, "s32")

                engine.pause()
                send_event({"event": "property-change", "name": "pause", "data": True})
                engine.resume()
                send_event({"event": "property-change", "name": "pause", "data": False})
                engine.seek(12.0)
                engine.set_volume(65)
                engine.set_mute(True)

                # Simulate gapless playlist advance (0 -> 1)
                send_event({"event": "property-change", "name": "playlist-pos", "data": 0})
                send_event({"event": "property-change", "name": "playlist-pos", "data": 1})
                self.assertTrue(adv_ev.wait(timeout=2.0))

                # Now with no queued next track, EOF fires on_track_finished
                send_event({"event": "end-file", "reason": "eof"})
                self.assertTrue(eof_ev.wait(timeout=2.0))

                # Error end-file surfaces file_error
                send_event({"event": "end-file", "reason": "error", "file_error": "unrecognized file format"})
                self.assertTrue(err_ev.wait(timeout=2.0))
                self.assertIn("unrecognized file format", errors[0])

                self.assertIn(PlaybackState.PLAYING, states)
                self.assertIn(PlaybackState.PAUSED, states)
                self.assertTrue(any(d == 120.0 for _, d in positions))
            finally:
                stop_server.set()
                engine.shutdown()
                srv_thread.join(timeout=2.0)

            cmds = [m.get("command") for m in received]
            self.assertIn(["loadfile", "/music/a.flac", "replace"], cmds)
            self.assertIn(["loadfile", "/music/b.flac", "append"], cmds)
            self.assertIn(["set_property", "volume", 65], cmds)
            self.assertIn(["set_property", "mute", True], cmds)
            self.assertIn(["seek", 12.0, "absolute"], cmds)
            self.assertIn(["quit"], cmds)
