"""Native libmpv (API v2.x) audio playback engine via ctypes.

Provides high-precision decoding for FLAC (24-bit/96kHz+), WAV, ALAC, MP3, and
OGG with true gapless playlist preloading, ReplayGain control, and optional
exclusive hardware output.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import locale
import logging
import sys
import threading
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from cadence.audio.base import AudioBackendError, AudioEngine
from cadence.audio.equalizer import build_mpv_eq_filter, normalize_eq_bands
from cadence.core.models import AudioOutputStats, PlaybackState

logger = logging.getLogger(__name__)

# mpv_format constants
_MPV_FORMAT_NONE = 0
_MPV_FORMAT_STRING = 1
_MPV_FORMAT_FLAG = 3
_MPV_FORMAT_INT64 = 4
_MPV_FORMAT_DOUBLE = 5

# mpv_event_id constants
_MPV_EVENT_NONE = 0
_MPV_EVENT_SHUTDOWN = 1
_MPV_EVENT_LOG_MESSAGE = 2
_MPV_EVENT_START_FILE = 6
_MPV_EVENT_END_FILE = 7
_MPV_EVENT_FILE_LOADED = 8
_MPV_EVENT_IDLE = 11
_MPV_EVENT_PROPERTY_CHANGE = 22

# mpv_end_file_reason constants
_MPV_END_FILE_REASON_EOF = 0
_MPV_END_FILE_REASON_ERROR = 4


class _MpvEvent(ctypes.Structure):
    _fields_ = [
        ("event_id", ctypes.c_int),
        ("error", ctypes.c_int),
        ("reply_userdata", ctypes.c_uint64),
        ("data", ctypes.c_void_p),
    ]


class _MpvEventProperty(ctypes.Structure):
    _fields_ = [
        ("name", ctypes.c_char_p),
        ("format", ctypes.c_int),
        ("data", ctypes.c_void_p),
    ]


class _MpvEventEndFile(ctypes.Structure):
    _fields_ = [
        ("reason", ctypes.c_int),
        ("error", ctypes.c_int),
        ("playlist_entry_id", ctypes.c_int64),
        ("playlist_insert_id", ctypes.c_int64),
        ("playlist_insert_num_entries", ctypes.c_int),
    ]


class _MpvEventLogMessage(ctypes.Structure):
    _fields_ = [
        ("prefix", ctypes.c_char_p),
        ("level", ctypes.c_char_p),
        ("text", ctypes.c_char_p),
        ("log_level", ctypes.c_int),
    ]


def _load_libmpv() -> ctypes.CDLL:
    if sys.platform == "win32":
        sonames = ["mpv-2.dll", "libmpv-2.dll", "mpv-1.dll"]
    elif sys.platform == "darwin":
        sonames = ["libmpv.2.dylib", "libmpv.dylib", "libmpv.1.dylib"]
    else:
        sonames = ["libmpv.so.2", "libmpv.so.1", "libmpv.so"]

    candidates: list[str] = []
    seen: set[str] = set()

    def _add(candidate: str) -> None:
        if candidate and candidate not in seen:
            seen.add(candidate)
            candidates.append(candidate)

    # Prefer bundled libmpv inside frozen PyInstaller archive when present.
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            base = Path(str(meipass))
            for name in sonames:
                bundled = base / name
                if bundled.exists():
                    _add(str(bundled))

    for name in sonames:
        _add(name)

    found = ctypes.util.find_library("mpv")
    if found:
        _add(found)

    if sys.platform != "win32" and sys.platform != "darwin":
        for abs_path in (
            "/usr/lib64/libmpv.so.2",
            "/usr/lib/x86_64-linux-gnu/libmpv.so.2",
            "/usr/lib/aarch64-linux-gnu/libmpv.so.2",
            "/usr/lib/libmpv.so.2",
        ):
            if Path(abs_path).exists():
                _add(abs_path)

    errors: list[tuple[str, str]] = []
    for name in candidates:
        try:
            return ctypes.CDLL(name)
        except OSError as exc:
            errors.append((name, str(exc)))

    if not errors:
        raise AudioBackendError("Could not load libmpv shared library: no candidates found")

    # Prefer informative loader errors (e.g. symbol/ABI mismatch) over missing-file noise.
    missing_markers = ("no such file or directory", "cannot open shared object file: no such file")
    primary = next(
        ((n, msg) for n, msg in errors if not any(m in msg.lower() for m in missing_markers)),
        errors[0],
    )
    detail = "; ".join(f"{n}: {msg}" for n, msg in errors)
    raise AudioBackendError(
        f"Could not load libmpv ({primary[0]}: {primary[1]}) [tried: {detail}]"
    )


def _bind_libmpv_signatures(lib: ctypes.CDLL) -> None:
    lib.mpv_create.argtypes = []
    lib.mpv_create.restype = ctypes.c_void_p

    lib.mpv_initialize.argtypes = [ctypes.c_void_p]
    lib.mpv_initialize.restype = ctypes.c_int

    lib.mpv_terminate_destroy.argtypes = [ctypes.c_void_p]
    lib.mpv_terminate_destroy.restype = None

    lib.mpv_wakeup.argtypes = [ctypes.c_void_p]
    lib.mpv_wakeup.restype = None

    lib.mpv_error_string.argtypes = [ctypes.c_int]
    lib.mpv_error_string.restype = ctypes.c_char_p

    lib.mpv_set_option_string.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
    lib.mpv_set_option_string.restype = ctypes.c_int

    lib.mpv_set_property_string.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
    lib.mpv_set_property_string.restype = ctypes.c_int

    lib.mpv_get_property_string.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    lib.mpv_get_property_string.restype = ctypes.c_void_p

    lib.mpv_free.argtypes = [ctypes.c_void_p]
    lib.mpv_free.restype = None

    lib.mpv_command.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_char_p)]
    lib.mpv_command.restype = ctypes.c_int

    lib.mpv_observe_property.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint64,
        ctypes.c_char_p,
        ctypes.c_int,
    ]
    lib.mpv_observe_property.restype = ctypes.c_int

    lib.mpv_wait_event.argtypes = [ctypes.c_void_p, ctypes.c_double]
    lib.mpv_wait_event.restype = ctypes.POINTER(_MpvEvent)

    lib.mpv_client_api_version.argtypes = []
    lib.mpv_client_api_version.restype = ctypes.c_ulong

    lib.mpv_request_log_messages.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    lib.mpv_request_log_messages.restype = ctypes.c_int


class MpvAudioEngine(AudioEngine):
    """High-resolution native playback engine powered by ``libmpv``."""

    def __init__(self, audio_output: str | None = None) -> None:
        super().__init__()
        self._lib = _load_libmpv()
        _bind_libmpv_signatures(self._lib)

        # libmpv requires LC_NUMERIC="C" before mpv_create()
        try:
            locale.setlocale(locale.LC_NUMERIC, "C")
        except locale.Error:
            pass

        ctx = self._lib.mpv_create()
        if not ctx:
            raise AudioBackendError("mpv_create() returned NULL.")
        self._ctx: ctypes.c_void_p | None = ctx
        self._lock = threading.RLock()
        self._running = True

        self._audio_output = audio_output
        self._gapless = True
        self._exclusive = False
        self._replaygain = "off"
        self._eq_enabled = False
        self._eq_bands: list[float] = [0.0] * 10
        self._volume = 80
        self._muted = False

        self._duration = 0.0
        self._time_pos = 0.0
        self._last_pos_emit = 0.0
        self._paused = False
        self._state = PlaybackState.STOPPED

        self._playlist_pos = -1
        self._queued_next_path: str | None = None
        self._replacing_file = False
        self._stopping = False
        self._active_file: str | None = None

        self._configure_options()
        rc = self._lib.mpv_initialize(self._ctx)
        if rc < 0:
            self._lib.mpv_terminate_destroy(self._ctx)
            self._ctx = None
            raise AudioBackendError(f"mpv_initialize() failed: {self._err_str(rc)}")

        api_ver = self._lib.mpv_client_api_version()
        self._version_str = f"libmpv {api_ver >> 16}.{api_ver & 0xFFFF}"

        self._lib.mpv_request_log_messages(self._ctx, b"warn")

        # Observe essential playback properties
        self._lib.mpv_observe_property(self._ctx, 1, b"time-pos", _MPV_FORMAT_DOUBLE)
        self._lib.mpv_observe_property(self._ctx, 2, b"duration", _MPV_FORMAT_DOUBLE)
        self._lib.mpv_observe_property(self._ctx, 3, b"pause", _MPV_FORMAT_FLAG)
        self._lib.mpv_observe_property(self._ctx, 4, b"playlist-pos", _MPV_FORMAT_INT64)
        self._lib.mpv_observe_property(self._ctx, 5, b"core-idle", _MPV_FORMAT_FLAG)

        self._event_thread = threading.Thread(
            target=self._event_loop,
            name="cadence-mpv-events",
            daemon=True,
        )
        self._event_thread.start()

    def _configure_options(self) -> None:
        assert self._ctx is not None
        opts: dict[bytes, bytes] = {
            b"vid": b"no",
            b"audio-display": b"no",
            b"gapless-audio": b"yes",
            b"volume-max": b"100",
            b"volume": str(self._volume).encode("ascii"),
            b"keep-open": b"no",
            b"idle": b"yes",
            b"terminal": b"no",
            b"audio-pitch-correction": b"no",
            b"replaygain": b"no",
        }
        if self._audio_output:
            opts[b"ao"] = self._audio_output.encode("utf-8")
        for key, value in opts.items():
            rc = self._lib.mpv_set_option_string(self._ctx, key, value)
            if rc < 0:
                logger.warning(
                    "mpv option %s=%s failed: %s",
                    key.decode("utf-8", errors="replace"),
                    value.decode("utf-8", errors="replace"),
                    self._err_str(rc),
                )

    def _err_str(self, code: int) -> str:
        raw = self._lib.mpv_error_string(code)
        return raw.decode("utf-8", errors="replace") if raw else f"error {code}"

    def _command(self, *args: str) -> int:
        with self._lock:
            if not self._ctx:
                return -1
            c_args = (ctypes.c_char_p * (len(args) + 1))()
            for idx, arg in enumerate(args):
                c_args[idx] = arg.encode("utf-8")
            c_args[len(args)] = None
            return int(self._lib.mpv_command(self._ctx, c_args))

    def _set_prop(self, name: str, value: str) -> int:
        with self._lock:
            if not self._ctx:
                return -1
            return int(
                self._lib.mpv_set_property_string(
                    self._ctx,
                    name.encode("utf-8"),
                    value.encode("utf-8"),
                )
            )

    def _get_prop_str(self, name: str) -> str | None:
        with self._lock:
            if not self._ctx:
                return None
            ptr = self._lib.mpv_get_property_string(self._ctx, name.encode("utf-8"))
            if not ptr:
                return None
            try:
                return ctypes.string_at(ptr).decode("utf-8", errors="replace")
            finally:
                self._lib.mpv_free(ptr)

    def _emit_state(self, new_state: PlaybackState) -> None:
        with self._lock:
            if new_state == self._state:
                return
            self._state = new_state
        cb = self.on_state_change
        if cb is not None:
            cb(new_state)

    @property
    def backend_name(self) -> str:
        return self._version_str

    def play(self, file_path: str) -> None:
        with self._lock:
            self._stopping = False
            self._replacing_file = True
            self._queued_next_path = None
            self._playlist_pos = 0
            self._time_pos = 0.0
            self._duration = 0.0
            self._paused = False
            self._active_file = file_path
        self._emit_state(PlaybackState.LOADING)
        rc = self._command("loadfile", file_path, "replace")
        if rc < 0:
            err = f"Failed to load {file_path}: {self._err_str(rc)}"
            logger.error(err)
            if self.on_error:
                self.on_error(err)
            self._emit_state(PlaybackState.STOPPED)
            return
        self._set_prop("pause", "no")

    def set_next_track(self, file_path: str | None) -> None:
        """Keep mpv's internal playlist trimmed to [current, next?] for true gapless."""
        with self._lock:
            if not self._ctx or self._stopping:
                return
            target = file_path if self._gapless else None
            count_str = self._get_prop_str("playlist-count")
            pos_str = self._get_prop_str("playlist-pos")
            try:
                count = int(count_str) if count_str is not None else 0
                cur_pos = int(pos_str) if pos_str is not None else -1
            except ValueError:
                count = 0
                cur_pos = -1

            # Prune already-played entries before current index (keeps index stable at 0).
            if cur_pos > 0:
                for _ in range(cur_pos):
                    self._command("playlist-remove", "0")
                self._playlist_pos = 0
                count = max(0, count - cur_pos)
                cur_pos = 0

            # Check if the single next slot already holds the desired file.
            if count == 2 and target is not None:
                existing_next = self._get_prop_str("playlist/1/filename")
                if existing_next == target:
                    self._queued_next_path = target
                    return

            # Remove any stale trailing entries after index 0.
            while count > 1:
                self._command("playlist-remove", str(count - 1))
                count -= 1

            self._queued_next_path = target
            if target is not None and count >= 1:
                rc = self._command("loadfile", target, "append")
                if rc < 0:
                    logger.warning("Failed to preload gapless track %s: %s", target, self._err_str(rc))
                    self._queued_next_path = None

    def pause(self) -> None:
        self._set_prop("pause", "yes")

    def resume(self) -> None:
        self._set_prop("pause", "no")

    def toggle_pause(self) -> None:
        self._command("cycle", "pause")

    def stop(self) -> None:
        with self._lock:
            self._stopping = True
            self._queued_next_path = None
            self._playlist_pos = -1
            self._active_file = None
            self._time_pos = 0.0
            self._duration = 0.0
        self._command("stop")
        self._emit_state(PlaybackState.STOPPED)
        if self.on_position:
            self.on_position(0.0, 0.0)

    def seek(self, position_sec: float) -> None:
        clamped = max(0.0, position_sec)
        rc = self._command("seek", f"{clamped:.3f}", "absolute")
        if rc >= 0:
            with self._lock:
                self._time_pos = clamped
                dur = self._duration
            if self.on_position:
                self.on_position(clamped, dur)

    def set_volume(self, volume: int) -> None:
        clamped = max(0, min(100, int(volume)))
        with self._lock:
            self._volume = clamped
        self._set_prop("volume", str(clamped))

    def set_mute(self, muted: bool) -> None:
        with self._lock:
            self._muted = bool(muted)
        self._set_prop("mute", "yes" if muted else "no")

    def set_gapless(self, enabled: bool) -> None:
        with self._lock:
            self._gapless = bool(enabled)
        self._set_prop("gapless-audio", "yes" if enabled else "no")
        if not enabled:
            self.set_next_track(None)

    def set_exclusive_mode(self, enabled: bool) -> None:
        with self._lock:
            self._exclusive = bool(enabled)
        rc = self._set_prop("audio-exclusive", "yes" if enabled else "no")
        if rc < 0:
            logger.debug("audio-exclusive not supported on current output: %s", self._err_str(rc))

    def set_replaygain(self, mode: str) -> None:
        normalized = mode.lower() if mode else "off"
        mpv_mode = {"off": "no", "track": "track", "album": "album"}.get(normalized, "no")
        with self._lock:
            self._replaygain = normalized
        self._set_prop("replaygain", mpv_mode)

    def set_equalizer(self, enabled: bool, bands_db: Sequence[float]) -> None:
        norm = normalize_eq_bands(bands_db)
        af_spec = build_mpv_eq_filter(enabled, norm)
        with self._lock:
            self._eq_enabled = bool(enabled)
            self._eq_bands = norm
        rc = self._set_prop("af", af_spec)
        if rc < 0:
            logger.warning("mpv equalizer filter update failed: %s", self._err_str(rc))

    def get_output_specs(self) -> AudioOutputStats:
        sr_raw = self._get_prop_str("audio-params/samplerate")
        ch_raw = self._get_prop_str("audio-params/channel-count")
        fmt_raw = self._get_prop_str("audio-params/format")
        sr: int | None = None
        ch: int | None = None
        try:
            if sr_raw:
                sr = int(float(sr_raw))
        except ValueError:
            sr = None
        try:
            if ch_raw:
                ch = int(float(ch_raw))
        except ValueError:
            ch = None
        with self._lock:
            return AudioOutputStats(
                backend_name=self._version_str,
                sample_rate=sr,
                sample_format=fmt_raw,
                channels=ch,
                exclusive_mode=self._exclusive,
                gapless_enabled=self._gapless,
            )

    def shutdown(self) -> None:
        with self._lock:
            if not self._running:
                return
            self._running = False
            ctx = self._ctx
        if ctx:
            self._lib.mpv_wakeup(ctx)
        if self._event_thread.is_alive() and threading.current_thread() is not self._event_thread:
            self._event_thread.join(timeout=2.0)
        with self._lock:
            ctx = self._ctx
            self._ctx = None
        if ctx:
            self._lib.mpv_terminate_destroy(ctx)

    # ── Event Loop ───────────────────────────────────────────────────────────

    def _event_loop(self) -> None:
        while True:
            with self._lock:
                if not self._running or not self._ctx:
                    break
                ctx = self._ctx
            ev_ptr = self._lib.mpv_wait_event(ctx, 0.25)
            if not ev_ptr:
                continue
            ev = ev_ptr.contents
            ev_id = ev.event_id
            if ev_id == _MPV_EVENT_NONE:
                continue
            if ev_id == _MPV_EVENT_SHUTDOWN:
                break
            try:
                self._handle_event(ev)
            except Exception:  # noqa: BLE001
                logger.exception("Unhandled error in libmpv event handler")

    def _handle_event(self, ev: _MpvEvent) -> None:
        ev_id = ev.event_id
        if ev_id == _MPV_EVENT_LOG_MESSAGE and ev.data:
            log_ev = ctypes.cast(ev.data, ctypes.POINTER(_MpvEventLogMessage)).contents
            prefix = log_ev.prefix.decode("utf-8", errors="replace") if log_ev.prefix else ""
            level = log_ev.level.decode("utf-8", errors="replace").lower() if log_ev.level else "warn"
            text = log_ev.text.decode("utf-8", errors="replace").strip() if log_ev.text else ""
            if text:
                if level in ("fatal", "error"):
                    logger.error("mpv [%s] %s: %s", prefix, level, text)
                    if self.on_error and (prefix == "ao" or "audio device" in text.lower()):
                        self.on_error(f"Audio output error: {text}")
                else:
                    logger.warning("mpv [%s] %s: %s", prefix, level, text)
            return

        if ev_id == _MPV_EVENT_START_FILE:
            with self._lock:
                self._replacing_file = False
                if not self._stopping:
                    self._emit_state(PlaybackState.PLAYING if not self._paused else PlaybackState.PAUSED)
            return

        if ev_id == _MPV_EVENT_FILE_LOADED:
            with self._lock:
                self._replacing_file = False
                paused = self._paused
                stopping = self._stopping
            if not stopping:
                self._emit_state(PlaybackState.PAUSED if paused else PlaybackState.PLAYING)
            return

        if ev_id == _MPV_EVENT_END_FILE and ev.data:
            end_ev = ctypes.cast(ev.data, ctypes.POINTER(_MpvEventEndFile)).contents
            reason = end_ev.reason
            if reason == _MPV_END_FILE_REASON_ERROR:
                err_msg = self._err_str(end_ev.error)
                logger.warning("mpv playback error: %s", err_msg)
                if self.on_error:
                    self.on_error(f"Playback error: {err_msg}")
                with self._lock:
                    no_next = self._queued_next_path is None
                if no_next:
                    self._emit_state(PlaybackState.STOPPED)
                    if self.on_track_finished:
                        self.on_track_finished()
            elif reason == _MPV_END_FILE_REASON_EOF:
                with self._lock:
                    had_next = self._queued_next_path is not None
                    stopping = self._stopping
                if not stopping and not had_next:
                    if self.on_track_finished:
                        self.on_track_finished()
            return

        if ev_id == _MPV_EVENT_PROPERTY_CHANGE and ev.data:
            prop = ctypes.cast(ev.data, ctypes.POINTER(_MpvEventProperty)).contents
            name = prop.name.decode("utf-8", errors="ignore") if prop.name else ""
            self._handle_property_change(name, prop.format, prop.data)

    def _handle_property_change(self, name: str, fmt: int, data_ptr: Any) -> None:
        if not data_ptr or fmt == _MPV_FORMAT_NONE:
            return

        if name == "time-pos" and fmt == _MPV_FORMAT_DOUBLE:
            pos = float(ctypes.cast(data_ptr, ctypes.POINTER(ctypes.c_double)).contents.value)
            now = time.monotonic()
            with self._lock:
                self._time_pos = pos
                dur = self._duration
                should_emit = (now - self._last_pos_emit) >= 0.08
                if should_emit:
                    self._last_pos_emit = now
            if should_emit and self.on_position:
                self.on_position(pos, dur)
            return

        if name == "duration" and fmt == _MPV_FORMAT_DOUBLE:
            dur = float(ctypes.cast(data_ptr, ctypes.POINTER(ctypes.c_double)).contents.value)
            with self._lock:
                self._duration = dur
                pos = self._time_pos
            if self.on_position:
                self.on_position(pos, dur)
            return

        if name == "pause" and fmt == _MPV_FORMAT_FLAG:
            paused = bool(ctypes.cast(data_ptr, ctypes.POINTER(ctypes.c_int)).contents.value)
            with self._lock:
                self._paused = paused
                state = self._state
                stopping = self._stopping
            if not stopping and state != PlaybackState.STOPPED:
                self._emit_state(PlaybackState.PAUSED if paused else PlaybackState.PLAYING)
            return

        if name == "playlist-pos" and fmt == _MPV_FORMAT_INT64:
            new_pos = int(ctypes.cast(data_ptr, ctypes.POINTER(ctypes.c_int64)).contents.value)
            trigger_advance = False
            with self._lock:
                prev_pos = self._playlist_pos
                replacing = self._replacing_file
                stopping = self._stopping
                had_queued = self._queued_next_path is not None
                # Only treat strictly increasing index as a true gapless transition!
                # Removing entry 0 later shifts 1 -> 0 and must NOT trigger advance.
                if not stopping and not replacing and prev_pos >= 0 and new_pos > prev_pos and had_queued:
                    trigger_advance = True
                    self._queued_next_path = None
                self._playlist_pos = new_pos
            if trigger_advance and self.on_gapless_advance:
                self.on_gapless_advance()
            return
