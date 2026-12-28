"""Fallback GStreamer playbin3 audio engine with gapless about-to-finish support."""

from __future__ import annotations

import logging
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from cadence.audio.base import AudioBackendError, AudioEngine
from cadence.audio.equalizer import normalize_eq_bands
from cadence.core.models import AudioOutputStats, PlaybackState

logger = logging.getLogger(__name__)


class GStreamerAudioEngine(AudioEngine):
    """Fallback playback engine using GStreamer ``playbin3``."""

    def __init__(self) -> None:
        super().__init__()
        try:
            import gi

            gi.require_version("Gst", "1.0")
            from gi.repository import GLib, Gst
        except Exception as exc:  # noqa: BLE001
            raise AudioBackendError(f"GStreamer is unavailable: {exc}") from exc

        self._Gst = Gst
        self._GLib = GLib
        Gst.init(None)

        self._playbin = Gst.ElementFactory.make("playbin3", "cadence-playbin")
        if self._playbin is None:
            self._playbin = Gst.ElementFactory.make("playbin", "cadence-playbin")
        if self._playbin is None:
            raise AudioBackendError("Could not create GStreamer playbin element.")

        self._playbin.connect("about-to-finish", self._on_about_to_finish)

        self._eq_element: Any = Gst.ElementFactory.make("equalizer-10bands", "cadence-eq")
        if self._eq_element is not None:
            self._playbin.set_property("audio-filter", self._eq_element)

        self._lock = threading.RLock()
        self._next_path: str | None = None
        self._gapless = True
        self._gapless_triggered = False
        self._eq_enabled = False
        self._eq_bands: list[float] = [0.0] * 10
        self._volume = 80
        self._muted = False
        self._stopped = True
        self._running = True

        self._loop = GLib.MainLoop()
        bus = self._playbin.get_bus()
        bus.add_signal_watch()
        bus.connect("message::eos", self._on_eos)
        bus.connect("message::error", self._on_gst_error)

        GLib.timeout_add(150, self._poll_position)
        self._thread = threading.Thread(
            target=self._loop.run,
            name="cadence-gst-loop",
            daemon=True,
        )
        self._thread.start()

    @property
    def backend_name(self) -> str:
        return f"GStreamer {self._Gst.version_string().replace('GStreamer ', '')}"

    def _to_uri(self, file_path: str) -> str:
        return Path(file_path).resolve().as_uri()

    def play(self, file_path: str) -> None:
        with self._lock:
            self._stopped = False
            self._next_path = None
            self._gapless_triggered = False
        self._playbin.set_state(self._Gst.State.READY)
        self._playbin.set_property("uri", self._to_uri(file_path))
        self._playbin.set_state(self._Gst.State.PLAYING)
        if self.on_state_change:
            self.on_state_change(PlaybackState.PLAYING)

    def set_next_track(self, file_path: str | None) -> None:
        with self._lock:
            self._next_path = file_path if self._gapless else None

    def pause(self) -> None:
        self._playbin.set_state(self._Gst.State.PAUSED)
        if self.on_state_change:
            self.on_state_change(PlaybackState.PAUSED)

    def resume(self) -> None:
        self._playbin.set_state(self._Gst.State.PLAYING)
        if self.on_state_change:
            self.on_state_change(PlaybackState.PLAYING)

    def toggle_pause(self) -> None:
        _, state, _ = self._playbin.get_state(0)
        if state == self._Gst.State.PLAYING:
            self.pause()
        else:
            self.resume()

    def stop(self) -> None:
        with self._lock:
            self._stopped = True
            self._next_path = None
        self._playbin.set_state(self._Gst.State.NULL)
        if self.on_state_change:
            self.on_state_change(PlaybackState.STOPPED)
        if self.on_position:
            self.on_position(0.0, 0.0)

    def seek(self, position_sec: float) -> None:
        ns = int(max(0.0, position_sec) * self._Gst.SECOND)
        self._playbin.seek_simple(
            self._Gst.Format.TIME,
            self._Gst.SeekFlags.FLUSH | self._Gst.SeekFlags.KEY_UNIT,
            ns,
        )

    def set_volume(self, volume: int) -> None:
        clamped = max(0, min(100, int(volume)))
        with self._lock:
            self._volume = clamped
        self._playbin.set_property("volume", clamped / 100.0)

    def set_mute(self, muted: bool) -> None:
        with self._lock:
            self._muted = bool(muted)
        self._playbin.set_property("mute", bool(muted))

    def set_gapless(self, enabled: bool) -> None:
        with self._lock:
            self._gapless = bool(enabled)
            if not enabled:
                self._next_path = None

    def set_exclusive_mode(self, enabled: bool) -> None:
        logger.debug("Exclusive mode requested (%s); ignored on GStreamer fallback.", enabled)

    def set_replaygain(self, mode: str) -> None:
        logger.debug("ReplayGain (%s) ignored on GStreamer fallback.", mode)

    def set_equalizer(self, enabled: bool, bands_db: Sequence[float]) -> None:
        norm = normalize_eq_bands(bands_db)
        with self._lock:
            self._eq_enabled = bool(enabled)
            self._eq_bands = norm
            eq_el = self._eq_element
        if eq_el is None:
            logger.debug("GStreamer equalizer-10bands unavailable; ignoring EQ change.")
            return
        for idx, gain in enumerate(norm):
            eq_el.set_property(f"band{idx}", float(gain) if enabled else 0.0)

    def get_output_specs(self) -> AudioOutputStats:
        return AudioOutputStats(
            backend_name=self.backend_name,
            exclusive_mode=False,
            gapless_enabled=self._gapless,
        )

    def shutdown(self) -> None:
        with self._lock:
            if not self._running:
                return
            self._running = False
        self._playbin.set_state(self._Gst.State.NULL)
        self._loop.quit()
        if self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _on_about_to_finish(self, _playbin: Any) -> None:
        with self._lock:
            if not self._gapless or not self._next_path:
                return
            uri = self._to_uri(self._next_path)
            self._next_path = None
            self._gapless_triggered = True
        self._playbin.set_property("uri", uri)
        if self.on_gapless_advance:
            self.on_gapless_advance()

    def _on_eos(self, _bus: Any, _msg: Any) -> None:
        with self._lock:
            if self._stopped:
                return
        if self.on_track_finished:
            self.on_track_finished()

    def _on_gst_error(self, _bus: Any, msg: Any) -> None:
        err, _dbg = msg.parse_error()
        if self.on_error:
            self.on_error(str(err))

    def _poll_position(self) -> bool:
        with self._lock:
            if not self._running:
                return False
            stopped = self._stopped
        if stopped:
            return True
        ok_pos, pos_ns = self._playbin.query_position(self._Gst.Format.TIME)
        ok_dur, dur_ns = self._playbin.query_duration(self._Gst.Format.TIME)
        if ok_pos and self.on_position:
            dur = (dur_ns / self._Gst.SECOND) if ok_dur else 0.0
            self.on_position(pos_ns / self._Gst.SECOND, dur)
        return True
