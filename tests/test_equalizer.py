"""Tests for 10-band graphic EQ DSP, presets, persistence, and audio backends."""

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

from cadence.audio.equalizer import (
    EQ_BAND_FREQUENCIES,
    EQ_MAX_DB,
    EQ_MIN_DB,
    EQ_PRESET_CUSTOM,
    EQ_PRESETS,
    build_mpv_eq_filter,
    detect_eq_preset,
    evaluate_eq_response_db,
    is_eq_flat,
    normalize_eq_bands,
    parse_eq_bands,
    serialize_eq_bands,
)
from cadence.audio.factory import NullAudioEngine
from cadence.audio.mpv_engine import MpvAudioEngine
from cadence.audio.mpv_ipc_engine import MpvIpcAudioEngine
from cadence.core.controller import PlaybackController
from cadence.library.database import LibraryDatabase
from tests.helpers import create_flac_track


class EqualizerDspTests(unittest.TestCase):
    def test_required_presets_and_detection(self) -> None:
        expected = {"BassBoost", "Vocals", "V shape", "Flat", "Vinyl"}
        self.assertEqual(set(EQ_PRESETS.keys()), expected)
        for name, bands in EQ_PRESETS.items():
            self.assertEqual(len(bands), 10)
            for gain in bands:
                self.assertGreaterEqual(gain, EQ_MIN_DB)
                self.assertLessEqual(gain, EQ_MAX_DB)
            self.assertEqual(detect_eq_preset(bands), name)

        custom = [3.0, 1.5, 0.0, -1.0, 0.5, 2.0, -0.5, 1.0, 2.5, 0.0]
        self.assertEqual(detect_eq_preset(custom), EQ_PRESET_CUSTOM)

    def test_normalize_parse_serialize_and_filter_builder(self) -> None:
        self.assertEqual(normalize_eq_bands([99.0, -99.0, float("nan")]), [12.0, -12.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
        self.assertEqual(parse_eq_bands("not-json"), [0.0] * 10)
        self.assertEqual(parse_eq_bands("{}"), [0.0] * 10)

        encoded = serialize_eq_bands(EQ_PRESETS["BassBoost"])
        self.assertEqual(parse_eq_bands(encoded), list(EQ_PRESETS["BassBoost"]))

        self.assertTrue(is_eq_flat(EQ_PRESETS["Flat"]))
        self.assertFalse(is_eq_flat(EQ_PRESETS["Vinyl"]))

        self.assertEqual(build_mpv_eq_filter(False, EQ_PRESETS["BassBoost"]), "")
        self.assertEqual(build_mpv_eq_filter(True, EQ_PRESETS["Flat"]), "")

        af = build_mpv_eq_filter(True, EQ_PRESETS["V shape"])
        self.assertTrue(af.startswith("@cadence_eq:lavfi=["))
        self.assertTrue(af.endswith("]"))
        self.assertIn("equalizer=f=31:t=q:w=1.414:g=5.5", af)
        self.assertIn("equalizer=f=1000:t=q:w=1.414:g=-3.0", af)
        self.assertIn("equalizer=f=16000:t=q:w=1.414:g=5.5", af)

    def test_biquad_frequency_response_curve(self) -> None:
        flat_resp = evaluate_eq_response_db(EQ_PRESETS["Flat"], EQ_BAND_FREQUENCIES)
        self.assertEqual(flat_resp, [0.0] * len(EQ_BAND_FREQUENCIES))

        single_boost = [0.0] * 10
        single_boost[5] = 6.0  # 1 kHz
        resp_boost = evaluate_eq_response_db(single_boost, (31.0, 1000.0, 16000.0))
        self.assertAlmostEqual(resp_boost[1], 6.0, delta=0.15)
        self.assertAlmostEqual(resp_boost[0], 0.0, delta=0.15)
        self.assertAlmostEqual(resp_boost[2], 0.0, delta=0.15)

        single_cut = [0.0] * 10
        single_cut[2] = -8.0  # 125 Hz
        resp_cut = evaluate_eq_response_db(single_cut, (125.0, 8000.0))
        self.assertAlmostEqual(resp_cut[0], -8.0, delta=0.15)
        self.assertAlmostEqual(resp_cut[1], 0.0, delta=0.15)


class EqualizerPersistenceAndBackendTests(unittest.TestCase):
    def test_controller_persists_eq_state_in_sqlite(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "lib.db"
            db1 = LibraryDatabase(db_path)
            ctrl1 = PlaybackController(NullAudioEngine(), db1)
            try:
                self.assertTrue(ctrl1.eq_enabled)
                self.assertEqual(ctrl1.eq_preset, "Flat")
                self.assertFalse(ctrl1.eq_is_active)

                ctrl1.apply_eq_preset("Vocals")
                self.assertEqual(ctrl1.eq_preset, "Vocals")
                self.assertEqual(ctrl1.eq_bands, list(EQ_PRESETS["Vocals"]))
                self.assertTrue(ctrl1.eq_is_active)

                ctrl1.set_eq_band(0, 4.5)
                self.assertEqual(ctrl1.eq_preset, EQ_PRESET_CUSTOM)
                self.assertEqual(ctrl1.eq_bands[0], 4.5)

                ctrl1.set_eq_enabled(False)
                self.assertFalse(ctrl1.eq_enabled)
                self.assertFalse(ctrl1.eq_is_active)
            finally:
                ctrl1.shutdown()
                db1.close()

            db2 = LibraryDatabase(db_path)
            ctrl2 = PlaybackController(NullAudioEngine(), db2)
            try:
                self.assertFalse(ctrl2.eq_enabled)
                self.assertEqual(ctrl2.eq_preset, EQ_PRESET_CUSTOM)
                self.assertEqual(ctrl2.eq_bands[0], 4.5)
                self.assertEqual(ctrl2.eq_bands[5], EQ_PRESETS["Vocals"][5])

                ctrl2.reset_eq()
                self.assertEqual(ctrl2.eq_preset, "Flat")
                self.assertEqual(ctrl2.eq_bands, [0.0] * 10)
            finally:
                ctrl2.shutdown()
                db2.close()

    def test_mpv_engine_applies_presets_custom_and_bypass(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            flac = create_flac_track(
                Path(td) / "eq.flac",
                title="EQ Test",
                artist="Test",
                album="Ref",
                sample_rate=96000,
                bits=24,
                duration=1.5,
            )
            engine = MpvAudioEngine(audio_output="null")
            errors: list[str] = []
            engine.on_error = errors.append
            try:
                engine.play(str(flac))
                time.sleep(0.15)
                for name, bands in EQ_PRESETS.items():
                    engine.set_equalizer(True, bands)
                    time.sleep(0.05)
                    af_val = engine._get_prop_str("af") or ""
                    if name == "Flat":
                        self.assertEqual(af_val, "")
                    else:
                        self.assertIn("equalizer=", af_val, f"Preset {name} did not apply af filter")

                engine.set_equalizer(True, [4.0, 2.0, 0.0, -1.5, 0.0, 3.0, 0.0, 0.0, 1.0, 2.0])
                time.sleep(0.05)
                self.assertIn("equalizer=f=31", engine._get_prop_str("af") or "")

                engine.set_equalizer(False, EQ_PRESETS["BassBoost"])
                time.sleep(0.05)
                self.assertEqual(engine._get_prop_str("af") or "", "")
                self.assertEqual(errors, [])
            finally:
                engine.shutdown()

    def test_mpv_ipc_engine_sends_eq_commands(self) -> None:
        if sys.platform == "win32":
            self.skipTest("Unix socket IPC test is POSIX-only")
        af_unix = getattr(socket, "AF_UNIX", None)
        if af_unix is None:
            self.skipTest("AF_UNIX unavailable")

        with tempfile.TemporaryDirectory() as td:
            sock_path = Path(td) / "mock_eq.sock"
            received: list[dict[str, Any]] = []
            server = socket.socket(af_unix, socket.SOCK_STREAM)
            server.bind(str(sock_path))
            server.listen(1)
            stop_server = threading.Event()

            def serve() -> None:
                conn, _ = server.accept()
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
                                conn.sendall(
                                    (json.dumps({"request_id": req_id, "error": "success"}) + "\n").encode("utf-8")
                                )
                            if cmd == ["quit"]:
                                return
                finally:
                    conn.close()
                    server.close()

            srv_thread = threading.Thread(target=serve, daemon=True)
            srv_thread.start()

            engine = MpvIpcAudioEngine(ipc_socket_path=str(sock_path))
            try:
                engine.set_equalizer(True, EQ_PRESETS["BassBoost"])
                engine.set_equalizer(False, EQ_PRESETS["BassBoost"])
                time.sleep(0.1)
            finally:
                stop_server.set()
                engine.shutdown()
                srv_thread.join(timeout=2.0)

            af_cmds: list[list[Any]] = [
                m["command"]
                for m in received
                if isinstance(m.get("command"), list)
                and len(m["command"]) == 3
                and m["command"][0] == "set_property"
                and m["command"][1] == "af"
            ]
            self.assertEqual(len(af_cmds), 2)
            self.assertEqual(af_cmds[0][2], build_mpv_eq_filter(True, EQ_PRESETS["BassBoost"]))
            self.assertEqual(af_cmds[1][2], "")
